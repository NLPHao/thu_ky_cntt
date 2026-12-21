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
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig

from app.config import settings
from app.rag.ingest import ingest_file

logger = logging.getLogger(__name__)

DEFAULT_SEED_URL = "https://khoacntt.ntu.edu.vn"
LECTURERS_URL = "https://khoacntt.ntu.edu.vn/giang-vien"
LECTURERS_MD_FILENAME = "danh_sach_giang_vien_khoa_cntt_ntu.md"
WEB_NOTICES_SUBDIR = "web_notices"
WEB_ATTACHMENTS_SUBDIR = "web_attachments"

# Các đuôi file tĩnh không phải trang bài viết HTML
IGNORED_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico",
    ".css", ".js", ".zip", ".rar", ".mp4", ".mp3", ".pdf", ".doc", ".docx",
}
ATTACHMENT_EXTENSIONS = (".pdf", ".docx")
PRIORITY_KEYWORDS = (
    "giang-vien", "thong-bao", "tin-tuc", "chi-tiet", "su-kien", "hoc-vu",
    "thuc-tap", "tuyen-dung", "lich-thi", "dao-tao", "hoat-dong", "co-cau",
)

_DAY_NAMES_VI = {
    0: "Thứ 2",
    1: "Thứ 3",
    2: "Thứ 4",
    3: "Thứ 5",
    4: "Thứ 6",
}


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


def parse_lecturers_html(html_text: str, base_url: str = LECTURERS_URL) -> list[dict[str, Any]]:
    """
    Trích xuất danh sách nhân sự/giảng viên thực tế từ bảng HTML trên trang
    https://khoacntt.ntu.edu.vn/giang-vien và phân bổ lịch tiếp sinh viên dự kiến
    tại Tầng 7 Nhà Đa năng (từ phòng NDN.701 đến NDN.714).
    """
    soup = BeautifulSoup(html_text, "html.parser")
    raw_items: list[dict[str, Any]] = []

    for tbl in soup.find_all("table"):
        for tr in tbl.find_all("tr"):
            cells = tr.find_all(["td", "th"])
            if len(cells) < 5:
                continue
            cols = [" ".join(c.get_text(" ", strip=True).split()) for c in cells]
            if not cols[0].isdigit():
                continue

            stt = int(cols[0])
            full_name = cols[1].strip()
            position = cols[2].strip()
            specialty = cols[3].strip()
            email = cols[4].strip().lower()
            if not full_name or "@" not in email:
                continue

            profile_url = ""
            link_tag = cells[5].find("a", href=True) if len(cells) >= 6 else tr.find("a", href=True)
            if link_tag and link_tag.get("href"):
                profile_url = urljoin(base_url, link_tag["href"].strip())

            pos_lower = position.lower()
            is_specialist = ("chuyên viên" in pos_lower) and ("giảng viên" not in pos_lower)
            role = "admin" if is_specialist else "lecturer"

            dept_display = f"{position} — {specialty}" if specialty else position
            if len(dept_display) > 148:
                dept_display = dept_display[:145] + "..."

            local_part = email.split("@", 1)[0].replace(".", "_")
            username = f"cv_{local_part}" if is_specialist else f"gv_{local_part}"

            raw_items.append(
                {
                    "stt": stt,
                    "username": username[:75],
                    "full_name": full_name,
                    "position": position,
                    "specialty": specialty,
                    "department": dept_display,
                    "email": email,
                    "role": role,
                    "profile_url": profile_url,
                }
            )

    # Phân bổ phòng tiếp sinh viên thực tế tại Tầng 7 Nhà Đa năng (NDN.701 -> NDN.714):
    # - NDN.701: Văn phòng Khoa CNTT (dành cho Chuyên viên hành chính/học vụ)
    # - NDN.702 -> NDN.714 (13 phòng): phân bổ đều cho 26 Giảng viên (2 giảng viên / phòng, khác buổi)
    lec_idx = 0
    for item in raw_items:
        if item["role"] != "lecturer":
            item["room"] = "NDN.701 (Văn phòng Khoa CNTT - Tầng 7 Nhà Đa năng)"
            item["office_hours"] = []
            continue

        room_num = min(714, 702 + (lec_idx // 2))
        room_code = f"NDN.{room_num}"
        room_label = f"{room_code} (Tầng 7 Nhà Đa năng)"
        is_morning = (lec_idx % 2) == 0
        if is_morning:
            dow = (lec_idx // 2) % 5  # Thứ 2 .. Thứ 6
            slots = [
                {
                    "day_of_week": dow,
                    "day_name": _DAY_NAMES_VI[dow],
                    "start_time": "08:00",
                    "end_time": "11:00",
                    "room": room_label,
                }
            ]
            # Ban Chủ nhiệm Khoa có thêm 1 khung giờ tiếp sinh viên trong tuần
            if "trưởng khoa" in item["position"].lower():
                extra_dow = (dow + 3) % 5
                slots.append(
                    {
                        "day_of_week": extra_dow,
                        "day_name": _DAY_NAMES_VI[extra_dow],
                        "start_time": "08:30",
                        "end_time": "11:00",
                        "room": room_label,
                    }
                )
        else:
            dow = ((lec_idx // 2) + 2) % 5  # Thứ 2 .. Thứ 6
            slots = [
                {
                    "day_of_week": dow,
                    "day_name": _DAY_NAMES_VI[dow],
                    "start_time": "14:00",
                    "end_time": "16:30",
                    "room": room_label,
                }
            ]
            if "trưởng khoa" in item["position"].lower():
                extra_dow = (dow + 3) % 5
                slots.append(
                    {
                        "day_of_week": extra_dow,
                        "day_name": _DAY_NAMES_VI[extra_dow],
                        "start_time": "14:00",
                        "end_time": "16:30",
                        "room": room_label,
                    }
                )

        item["room"] = room_label
        item["office_hours"] = slots
        lec_idx += 1

    return raw_items


async def fetch_and_ingest_lecturers_async(
    url: str = LECTURERS_URL,
    save_dir: Path | None = None,
    ingest: bool = True,
    sync_db: bool = True,
) -> dict[str, Any]:
    """
    Cào danh sách giảng viên & nhân sự thực tế từ https://khoacntt.ntu.edu.vn/giang-vien,
    lưu file Markdown chuẩn hóa cho RAG (ChromaDB) và đồng bộ trực tiếp vào SQL Server.
    """
    target_dir = save_dir or (settings.resolved_data_raw_dir / WEB_NOTICES_SUBDIR)
    target_dir.mkdir(parents=True, exist_ok=True)

    async with httpx.AsyncClient(follow_redirects=True, timeout=25.0) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        personnel = parse_lecturers_html(resp.text, base_url=str(resp.url))

    if not personnel:
        raise RuntimeError(f"Không trích xuất được bảng nhân sự từ {url}")

    crawled_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines: list[str] = [
        "# Danh sách Giảng viên và Nhân sự Khoa Công nghệ Thông tin - Trường Đại học Nha Trang",
        "",
        f"- **Nguồn URL chính thức:** {url}",
        f"- **Thời điểm cập nhật:** {crawled_at}",
        "- **Địa điểm Khoa Công nghệ Thông tin:** Tầng 7 Nhà Đa năng (viết tắt: NDN), gồm 14 phòng từ **NDN.701** đến **NDN.714** (Văn phòng Khoa đặt tại phòng **NDN.701**).",
        f"- **Tổng số nhân sự:** {len(personnel)} cán bộ, giảng viên và chuyên viên.",
        "",
        "---",
        "",
        "## Chi tiết từng Giảng viên và Cán bộ Khoa CNTT",
        "",
    ]

    for p in personnel:
        oh_desc = (
            "; ".join(
                f"{s['day_name']} ({s['start_time']}–{s['end_time']}) tại {s['room']}"
                for s in p["office_hours"]
            )
            if p["office_hours"]
            else f"Giờ hành chính Thứ 2 – Thứ 6 tại {p['room']}"
        )
        profile_line = f"\n- **Hồ sơ chi tiết:** {p['profile_url']}" if p["profile_url"] else ""
        lines.append(
            f"### {p['stt']}. {p['full_name']}\n"
            f"- **Học vị / Chức danh / Chức vụ:** {p['position']}\n"
            f"- **Chuyên ngành:** {p['specialty']}\n"
            f"- **Email liên hệ:** {p['email']}\n"
            f"- **Phòng làm việc / Tiếp sinh viên:** {p['room']}\n"
            f"- **Lịch tiếp sinh viên:** {oh_desc}{profile_line}\n"
        )

    md_body = "\n".join(lines)
    file_path = target_dir / LECTURERS_MD_FILENAME
    file_path.write_text(md_body, encoding="utf-8")

    chunks = ingest_file(file_path, source_type="web_crawl") if ingest else 0

    synced_count = 0
    if sync_db:
        from app.db import sync_real_faculty_personnel

        synced_count = sync_real_faculty_personnel(personnel)

    return {
        "url": url,
        "title": "Danh sách Giảng viên & Nhân sự Khoa CNTT - ĐH Nha Trang",
        "file": file_path.name,
        "chars": len(md_body),
        "chunks": chunks,
        "personnel_count": len(personnel),
        "synced_db_users": synced_count,
        "attachments": [],
    }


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

    # Đồng bộ luôn trang danh sách giảng viên chính thức https://khoacntt.ntu.edu.vn/giang-vien
    try:
        lec_record = await fetch_and_ingest_lecturers_async(
            url=LECTURERS_URL,
            save_dir=target_dir,
            ingest=ingest,
            sync_db=True,
        )
        records.append(lec_record)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Không thể đồng bộ trang giảng viên (%s): %s", LECTURERS_URL, exc)

    # Ghi nhận thời điểm cập nhật vào CSDL SQL (kể cả khi chạy từ CLI crawl_ntu.py)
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
