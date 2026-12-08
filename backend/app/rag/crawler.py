"""Module cào thông báo từ website Khoa CNTT (ĐH Nha Trang) bằng Crawl4AI,
tự động lọc rác menu và tải file đính kèm (.pdf, .docx) nạp vào ChromaDB.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

import httpx
from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig

from app.config import settings
from app.rag.ingest import ingest_file

logger = logging.getLogger(__name__)

DEFAULT_SEED_URL = "https://khoacntt.ntu.edu.vn"
WEB_NOTICES_SUBDIR = "web_notices"
WEB_ATTACHMENTS_SUBDIR = "web_attachments"

# Các đuôi file tĩnh không phải trang bài viết HTML
IGNORED_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico",
    ".css", ".js", ".zip", ".rar", ".mp4", ".mp3", ".pdf", ".doc", ".docx",
}
ATTACHMENT_EXTENSIONS = (".pdf", ".docx")
PRIORITY_KEYWORDS = (
    "thong-bao", "tin-tuc", "chi-tiet", "su-kien", "hoc-vu",
    "thuc-tap", "tuyen-dung", "lich-thi", "dao-tao", "hoat-dong",
)


def _slugify_url(url: str) -> str:
    """Tạo tên file .md ngắn gọn, ổn định theo URL để tránh trùng lặp khi cào lại."""
    parsed = urlparse(url)
    raw_slug = re.sub(r"[^a-zA-Z0-9]+", "_", parsed.path.strip("/")).strip("_").lower()
    short_hash = hashlib.md5(url.encode("utf-8")).hexdigest()[:8]
    prefix = raw_slug[:50] if raw_slug else "trang_chu"
    return f"web_{prefix}_{short_hash}.md"


def _normalize_attachment_filename(url: str) -> str:
    """Chuẩn hóa tên file đính kèm (xử lý cả trường hợp web NTU đặt đuôi .pdf.pdf)."""
    parsed = urlparse(url)
    raw_name = Path(unquote(parsed.path)).name
    # Xử lý lỗi đặt tên lặp đuôi như ".pdf.pdf"
    while raw_name.lower().endswith(".pdf.pdf"):
        raw_name = raw_name[:-4]
    while raw_name.lower().endswith(".docx.docx"):
        raw_name = raw_name[:-5]

    ext = Path(raw_name).suffix.lower()
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(raw_name).stem).strip("_")[:60]
    short_hash = hashlib.md5(url.encode("utf-8")).hexdigest()[:6]
    return f"{stem or 'attachment'}_{short_hash}{ext}"


def _extract_markdown(result) -> str:
    """Lấy nội dung markdown sạch từ kết quả Crawl4AI."""
    md = getattr(result, "markdown", None)
    if md is None:
        return ""
    if isinstance(md, str):
        return md.strip()
    fit_md = getattr(md, "fit_markdown", None)
    raw_md = getattr(md, "raw_markdown", None)
    return (fit_md or raw_md or str(md)).strip()


def _clean_ntu_markdown(md_text: str) -> str:
    """
    Loại bỏ khối menu điều hướng lặp lại ở đầu trang cổng thông tin NTU (DotNetNuke)
    để các chunk nạp vào ChromaDB sạch và tập trung vào nội dung bài viết.
    """
    if not md_text:
        return ""

    # Trên trang chi tiết bài viết NTU, nội dung chính thường bắt đầu từ dòng heading "# ..."
    lines = md_text.splitlines()
    for idx, line in enumerate(lines):
        if line.startswith("# ") and idx > 10:
            cleaned = "\n".join(lines[idx:]).strip()
            if len(cleaned) >= 120:
                return cleaned

    return md_text.strip()


def _extract_attachment_urls(page_url: str, result) -> list[str]:
    """Tìm các link file .pdf / .docx đính kèm trong HTML và Markdown của bài viết."""
    raw_sources = [
        getattr(result, "html", "") or "",
        _extract_markdown(result),
    ]
    found: list[str] = []
    seen: set[str] = set()

    # Bắt cả href="..." và src="..." (phòng trường hợp nhúng iframe/embed PDF)
    pattern = re.compile(
        r"""(?:href|src)\s*=\s*["']([^"']+\.(?:pdf|docx)(?:\.pdf|\.docx)?)["']""",
        re.IGNORECASE,
    )
    for text in raw_sources:
        for match in pattern.findall(text):
            full_url = urljoin(page_url, match.strip())
            if full_url not in seen:
                seen.add(full_url)
                found.append(full_url)

    return found


async def _download_and_ingest_attachments(
    page_url: str,
    result,
    attachments_dir: Path,
    ingest: bool = True,
) -> list[dict[str, object]]:
    """Tải các file .pdf / .docx đính kèm trong bài viết và tự động nạp vào ChromaDB."""
    urls = _extract_attachment_urls(page_url, result)
    if not urls:
        return []

    attachments_dir.mkdir(parents=True, exist_ok=True)
    downloaded: list[dict[str, object]] = []

    async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
        for url in urls:
            try:
                resp = await client.get(url)
                if resp.status_code != 200 or not resp.content:
                    logger.warning("Không tải được file đính kèm (%s): HTTP %s", url, resp.status_code)
                    continue

                filename = _normalize_attachment_filename(url)
                if not any(filename.lower().endswith(ext) for ext in ATTACHMENT_EXTENSIONS):
                    continue

                file_path = attachments_dir / filename
                file_path.write_bytes(resp.content)

                chunks = ingest_file(file_path) if ingest else 0
                note = ""
                if ingest and chunks == 0 and filename.lower().endswith(".pdf"):
                    note = "Cảnh báo: không trích xuất được chữ (có thể là PDF scan dạng ảnh)."
                    logger.warning("%s (%s)", note, filename)

                downloaded.append(
                    {
                        "url": url,
                        "file": filename,
                        "size_kb": round(len(resp.content) / 1024, 1),
                        "chunks": chunks,
                        "note": note,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                logger.error("Lỗi khi tải file đính kèm %s: %s", url, exc)

    return downloaded


def _extract_candidate_links(seed_url: str, result, max_links: int) -> list[str]:
    """Lọc ra các đường dẫn nội bộ có khả năng là bài viết thông báo trên web Khoa CNTT."""
    seed_domain = urlparse(seed_url).netloc.lower()
    links_dict = getattr(result, "links", None) or {}
    internal_links = links_dict.get("internal", []) if isinstance(links_dict, dict) else []

    scored: list[tuple[int, str]] = []
    seen: set[str] = {seed_url.rstrip("/")}

    for item in internal_links:
        href = item.get("href", "") if isinstance(item, dict) else str(item)
        text = (item.get("text", "") if isinstance(item, dict) else "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue

        full_url = urljoin(seed_url, href).split("#")[0].rstrip("/")
        parsed = urlparse(full_url)
        if parsed.netloc.lower() != seed_domain:
            continue
        if full_url in seen:
            continue

        path_lower = parsed.path.lower()
        if any(path_lower.endswith(ext) for ext in IGNORED_EXTENSIONS):
            continue
        if not parsed.path or parsed.path == "/":
            continue

        seen.add(full_url)
        score = 0
        if any(kw in path_lower for kw in PRIORITY_KEYWORDS):
            score += 3
        if len(text) >= 20:
            score += 2
        if parsed.path.count("/") >= 2:
            score += 1
        scored.append((score, full_url))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [url for _, url in scored[:max_links]]


def _save_markdown_notice(
    save_dir: Path,
    url: str,
    title: str,
    markdown_body: str,
) -> Path:
    """Lưu bài viết đã cào ra file .md có header metadata rõ ràng."""
    save_dir.mkdir(parents=True, exist_ok=True)
    filename = _slugify_url(url)
    file_path = save_dir / filename
    crawled_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    content = (
        f"# {title or 'Thông báo Khoa CNTT - ĐH Nha Trang'}\n\n"
        f"- **Nguồn URL:** {url}\n"
        f"- **Thời điểm cào:** {crawled_at}\n\n"
        f"---\n\n"
        f"{markdown_body}\n"
    )
    file_path.write_text(content, encoding="utf-8")
    return file_path


def _build_run_config() -> CrawlerRunConfig:
    return CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        word_count_threshold=15,
        excluded_tags=["nav", "header", "footer"],
        exclude_external_links=True,
        remove_overlay_elements=True,
        page_timeout=30000,
    )


async def crawl_urls_async(
    urls: list[str],
    save_dir: Path | None = None,
    ingest: bool = True,
    download_attachments: bool = True,
) -> list[dict[str, object]]:
    """Cào danh sách URL cụ thể bằng Crawl4AI, lưu .md + file đính kèm và nạp ChromaDB."""
    target_dir = save_dir or (settings.resolved_data_raw_dir / WEB_NOTICES_SUBDIR)
    attachments_dir = settings.resolved_data_raw_dir / WEB_ATTACHMENTS_SUBDIR
    browser_cfg = BrowserConfig(headless=True, verbose=False)
    run_cfg = _build_run_config()

    records: list[dict[str, object]] = []
    async with AsyncWebCrawler(config=browser_cfg) as crawler:
        for url in urls:
            try:
                result = await crawler.arun(url=url, config=run_cfg)
                if not result.success:
                    logger.warning("Cào thất bại %s: %s", url, getattr(result, "error_message", ""))
                    continue

                md_text = _clean_ntu_markdown(_extract_markdown(result))
                if len(md_text) < 80:
                    logger.warning("Nội dung quá ngắn (<80 ký tự), bỏ qua: %s", url)
                    continue

                title = ""
                if isinstance(getattr(result, "metadata", None), dict):
                    title = str(result.metadata.get("title") or "").strip()

                saved_path = _save_markdown_notice(target_dir, url, title, md_text)
                chunks = ingest_file(saved_path) if ingest else 0

                attachments: list[dict[str, object]] = []
                if download_attachments:
                    attachments = await _download_and_ingest_attachments(
                        url, result, attachments_dir, ingest=ingest
                    )

                records.append(
                    {
                        "url": url,
                        "title": title,
                        "file": saved_path.name,
                        "chars": len(md_text),
                        "chunks": chunks,
                        "attachments": attachments,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                logger.error("Lỗi khi cào %s: %s", url, exc)

    return records


async def crawl_khoa_cntt_notices_async(
    seed_url: str = DEFAULT_SEED_URL,
    max_articles: int = 5,
    save_dir: Path | None = None,
    ingest: bool = True,
    download_attachments: bool = True,
) -> list[dict[str, object]]:
    """
    Cào trang chủ/mục thông báo Khoa CNTT, tự tìm bài viết mới nhất,
    tự tải các file .pdf/.docx đính kèm và nạp toàn bộ vào ChromaDB.
    """
    target_dir = save_dir or (settings.resolved_data_raw_dir / WEB_NOTICES_SUBDIR)
    attachments_dir = settings.resolved_data_raw_dir / WEB_ATTACHMENTS_SUBDIR
    browser_cfg = BrowserConfig(headless=True, verbose=False)
    run_cfg = _build_run_config()

    records: list[dict[str, object]] = []
    async with AsyncWebCrawler(config=browser_cfg) as crawler:
        logger.info("Đang cào trang gốc: %s", seed_url)
        seed_result = await crawler.arun(url=seed_url, config=run_cfg)
        if not seed_result.success:
            raise RuntimeError(
                f"Không thể truy cập {seed_url}: {getattr(seed_result, 'error_message', 'Unknown error')}"
            )

        seed_md = _clean_ntu_markdown(_extract_markdown(seed_result))
        seed_title = ""
        if isinstance(getattr(seed_result, "metadata", None), dict):
            seed_title = str(seed_result.metadata.get("title") or "").strip()

        if len(seed_md) >= 80:
            saved_path = _save_markdown_notice(target_dir, seed_url, seed_title, seed_md)
            chunks = ingest_file(saved_path) if ingest else 0
            records.append(
                {
                    "url": seed_url,
                    "title": seed_title,
                    "file": saved_path.name,
                    "chars": len(seed_md),
                    "chunks": chunks,
                    "attachments": [],
                }
            )

        article_urls = _extract_candidate_links(seed_url, seed_result, max_links=max_articles)
        logger.info("Tìm thấy %d liên kết thông báo/bài viết để cào thêm.", len(article_urls))

        for url in article_urls:
            try:
                res = await crawler.arun(url=url, config=run_cfg)
                if not res.success:
                    logger.warning("Bỏ qua %s (lỗi tải trang).", url)
                    continue

                md_text = _clean_ntu_markdown(_extract_markdown(res))
                if len(md_text) < 120:
                    logger.info("Bỏ qua %s (nội dung quá ngắn).", url)
                    continue

                title = ""
                if isinstance(getattr(res, "metadata", None), dict):
                    title = str(res.metadata.get("title") or "").strip()

                saved_path = _save_markdown_notice(target_dir, url, title, md_text)
                chunks = ingest_file(saved_path) if ingest else 0

                attachments: list[dict[str, object]] = []
                if download_attachments:
                    attachments = await _download_and_ingest_attachments(
                        url, res, attachments_dir, ingest=ingest
                    )

                records.append(
                    {
                        "url": url,
                        "title": title,
                        "file": saved_path.name,
                        "chars": len(md_text),
                        "chunks": chunks,
                        "attachments": attachments,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                logger.error("Lỗi khi cào bài viết %s: %s", url, exc)

    # Ghi nhận thời điểm cập nhật vào SQLite (kể cả khi chạy từ CLI crawl_ntu.py)
    if records:
        try:
            from app.db import init_db, set_sync_state

            init_db()
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            set_sync_state("last_web_crawl", now_str)
            set_sync_state("last_web_crawl_count", str(len(records)))
        except Exception as exc:  # noqa: BLE001
            logger.debug("Không ghi được sync_state: %s", exc)

    return records


def crawl_khoa_cntt_notices(
    seed_url: str = DEFAULT_SEED_URL,
    max_articles: int = 5,
    ingest: bool = True,
    download_attachments: bool = True,
) -> list[dict[str, object]]:
    """Wrapper đồng bộ tiện gọi từ CLI hoặc FastAPI."""
    return asyncio.run(
        crawl_khoa_cntt_notices_async(
            seed_url=seed_url,
            max_articles=max_articles,
            ingest=ingest,
            download_attachments=download_attachments,
        )
    )
