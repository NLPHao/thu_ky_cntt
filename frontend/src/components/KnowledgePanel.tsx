"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  BookOpen,
  Download,
  FileText,
  Globe,
  Layers,
  Loader2,
  RefreshCw,
  ScanText,
  Trash2,
  Upload,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  HealthStatus,
  RagDocumentItem,
  UserAccount,
  deleteRagDocument,
  fetchRagDocuments,
  getAuthorizedDownloadUrl,
  triggerWebCrawl,
  uploadRagFile,
} from "@/lib/api";

interface KnowledgePanelProps {
  activeUser: UserAccount;
  health: HealthStatus | null;
  onKnowledgeChanged?: () => void;
}

const SOURCE_LABELS: Record<string, string> = {
  upload: "Quản trị tải lên",
  web_crawl: "Tin từ cổng Khoa CNTT",
  web_attachment: "Văn bản đính kèm web",
  local_file: "Tài liệu nội bộ",
};

export default function KnowledgePanel({
  activeUser,
  health,
  onKnowledgeChanged,
}: KnowledgePanelProps) {
  const [docs, setDocs] = useState<RagDocumentItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [crawling, setCrawling] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const loadDocs = async () => {
    setLoading(true);
    try {
      const res = await fetchRagDocuments();
      setDocs(res.items);
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Không tải được danh sách tài liệu.",
      });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDocs();
  }, []);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setFeedback(null);
    try {
      const res = await uploadRagFile(file);
      setFeedback({
        type: "ok",
        text: `Đã tiếp nhận và lập chỉ mục tệp '${res.filename}' (${res.size_kb} KB, ${res.chunks} mục nội dung).`,
      });
      await loadDocs();
      onKnowledgeChanged?.();
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Lỗi khi tải lên tài liệu.",
      });
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleCrawl = async () => {
    setCrawling(true);
    setFeedback(null);
    try {
      const res = await triggerWebCrawl(5);
      setFeedback({
        type: "ok",
        text: `Đã cập nhật ${res.crawled_pages} trang thông báo mới từ cổng thông tin Khoa CNTT lúc ${res.updated_at}.`,
      });
      await loadDocs();
      onKnowledgeChanged?.();
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Chưa thể cập nhật tin từ cổng thông tin Khoa.",
      });
    } finally {
      setCrawling(false);
    }
  };

  const handleDelete = async (doc: RagDocumentItem) => {
    setFeedback(null);
    try {
      const res = await deleteRagDocument(doc.id);
      setFeedback({
        type: "ok",
        text: `Đã gỡ tài liệu '${res.filename}' khỏi kho dữ liệu của Khoa.`,
      });
      await loadDocs();
      onKnowledgeChanged?.();
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Xóa tài liệu không thành công.",
      });
    }
  };

  const totalChunks = docs.reduce((sum, d) => sum + d.chunk_count, 0);

  return (
    <div className="space-y-4 overflow-x-hidden pb-6">
      {/* Lưới thống kê chuẩn Mobile 1 / iPad 2 / Laptop 3 cột */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
        <Card className="border-[#E6E0D8] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#6B6560]">
            <span>Tổng số tài liệu</span>
            <BookOpen className="h-4 w-4 text-[#C85A32]" />
          </div>
          <p className="mt-1.5 text-2xl font-bold text-[#221B1D]">{docs.length}</p>
          <p className="text-[11px] text-[#7E7771]">Đang phục vụ tra cứu học vụ</p>
        </Card>

        <Card className="border-[#E6E0D8] bg-white p-4">
          <div className="flex items-center justify-between text-xs text-[#6B6560]">
            <span>Mục nội dung đã lập chỉ mục</span>
            <Layers className="h-4 w-4 text-emerald-600" />
          </div>
          <p className="mt-1.5 text-2xl font-bold text-[#221B1D]">
            {health?.rag_stats.total_chunks ?? totalChunks}
          </p>
          <p className="text-[11px] text-[#7E7771]">Sẵn sàng trả lời nhanh cho sinh viên</p>
        </Card>

        <Card className="border-[#E6E0D8] bg-white p-4 md:col-span-2 lg:col-span-1">
          <div className="flex items-center justify-between text-xs text-[#6B6560]">
            <span>Cập nhật tin Khoa gần nhất</span>
            <Globe className="h-4 w-4 text-[#221B1D]" />
          </div>
          <p className="mt-1.5 text-sm font-semibold text-[#221B1D]">
            {health?.last_web_crawl || "Chưa ghi nhận"}
          </p>
          <p className="text-[11px] text-[#7E7771]">
            Tự động đồng bộ mỗi {health?.auto_crawl_interval_hours ?? 12} giờ khi có mạng
          </p>
        </Card>
      </div>

      {feedback && (
        <div
          className={`rounded-xl border px-4 py-3 text-xs font-medium ${
            feedback.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-[#E5B4A8] bg-[#FDF1EE] text-[#9B2C18]"
          }`}
        >
          {feedback.text}
        </div>
      )}

      {/* Khu vực hành động Upload & Cập nhật tin */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Card className="flex flex-col justify-between gap-3 border-[#E6E0D8] bg-white p-4">
          <div>
            <h3 className="text-sm font-semibold text-[#221B1D]">
              Tải lên văn bản, biểu mẫu mới (.pdf, .docx, .txt, .md)
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-[#6B6560]">
              Hỗ trợ đọc bảng biểu Word và <strong>tự động nhận diện chữ tiếng Việt</strong> đối với các công văn PDF bản chụp đóng dấu đỏ.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.txt,.md"
              onChange={handleUpload}
              className="hidden"
            />
            <Button
              onClick={() => fileInputRef.current?.click()}
              disabled={uploading}
              className="h-11 rounded-xl bg-[#221B1D] px-4 text-white hover:bg-[#352C2F]"
            >
              {uploading ? (
                <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
              ) : (
                <Upload className="mr-1.5 h-4 w-4" />
              )}
              {uploading ? "Đang xử lý & lưu..." : "Chọn tệp để tải lên"}
            </Button>
            <span className="text-xs text-[#7E7771]">Thực hiện: {activeUser.full_name}</span>
          </div>
        </Card>

        <Card className="flex flex-col justify-between gap-3 border-[#E6E0D8] bg-white p-4">
          <div>
            <h3 className="text-sm font-semibold text-[#221B1D]">
              Cập nhật thông báo từ Cổng thông tin Khoa CNTT
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-[#6B6560]">
              Tự động thu thập các thông báo mới nhất và tệp công văn đính kèm từ trang chủ Khoa Công nghệ Thông tin ĐH Nha Trang.
            </p>
          </div>
          <div>
            <Button
              variant="outline"
              onClick={handleCrawl}
              disabled={crawling}
              className="h-11 rounded-xl border-[#DCD6CE] px-4 text-[#221B1D] hover:bg-[#FAF8F5]"
            >
              {crawling ? (
                <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
              ) : (
                <Globe className="mr-1.5 h-4 w-4 text-[#C85A32]" />
              )}
              {crawling ? "Đang cập nhật thông báo..." : "Cập nhật thông báo Khoa ngay"}
            </Button>
          </div>
        </Card>
      </div>

      {/* Danh sách tài liệu: Dạng BẢNG trên iPad/Laptop (md+) và tự chuyển sang THẺ XẾP DỌC trên Mobile (< md) */}
      <Card className="overflow-hidden border-[#E6E0D8] bg-white">
        <div className="flex items-center justify-between gap-2 border-b border-[#E6E0D8] px-4 py-3">
          <h3 className="text-sm font-semibold text-[#221B1D]">
            Danh sách tài liệu của Khoa ({docs.length} tệp)
          </h3>
          <Button
            variant="outline"
            onClick={loadDocs}
            className="h-10 rounded-lg border-[#DCD6CE] px-3 text-xs"
          >
            <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Làm mới
          </Button>
        </div>

        {/* Giao diện THẺ XẾP DỌC trên Mobile (< 768px) */}
        <div className="grid grid-cols-1 gap-3 p-3 md:hidden">
          {docs.map((doc) => (
            <div
              key={doc.id}
              className="rounded-xl border border-[#E6E0D8] bg-[#FAF8F5] p-3.5 text-xs"
            >
              <div className="flex items-start gap-2">
                <FileText className="mt-0.5 h-4 w-4 shrink-0 text-[#C85A32]" />
                <div className="min-w-0 flex-1">
                  <p className="break-all font-semibold text-[#221B1D]">{doc.filename}</p>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5">
                    <Badge variant="outline" className="border-[#DCD6CE] bg-white text-[10px]">
                      {SOURCE_LABELS[doc.source_type] || doc.source_type}
                    </Badge>
                    {doc.used_ocr && (
                      <Badge className="border-purple-200 bg-purple-50 text-[10px] text-purple-700 hover:bg-purple-50">
                        <ScanText className="mr-0.5 h-2.5 w-2.5" /> Bản chụp
                      </Badge>
                    )}
                  </div>
                </div>
              </div>

              <div className="mt-2.5 grid grid-cols-2 gap-1 text-[11px] text-[#6B6560]">
                <span>Dung lượng: {doc.size_kb} KB</span>
                <span>Mục nội dung: {doc.chunk_count}</span>
                <span>Người cập nhật: {doc.uploaded_by}</span>
                <span>{doc.updated_at.slice(0, 16)}</span>
              </div>

              <div className="mt-3 flex gap-2 border-t border-[#E6E0D8] pt-2.5">
                {doc.download_url && (
                  <a
                    href={getAuthorizedDownloadUrl(doc.download_url)}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex h-10 flex-1 items-center justify-center gap-1.5 rounded-lg border border-[#DCD6CE] bg-white text-xs font-medium text-[#221B1D]"
                  >
                    <Download className="h-3.5 w-3.5" /> Tải tệp gốc
                  </a>
                )}
                <Button
                  variant="outline"
                  onClick={() => handleDelete(doc)}
                  className="h-10 border-red-200 bg-white px-3 text-xs text-red-600 hover:bg-red-50"
                >
                  <Trash2 className="mr-1 h-3.5 w-3.5" /> Xóa
                </Button>
              </div>
            </div>
          ))}
          {docs.length === 0 && (
            <div className="py-8 text-center text-xs text-[#7E7771]">
              Chưa có tài liệu nào trong kho lưu trữ.
            </div>
          )}
        </div>

        {/* Giao diện BẢNG trên iPad & Laptop (>= 768px) */}
        <div className="hidden overflow-x-auto md:block">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[#E6E0D8] bg-[#FAF8F5] text-[#5E5853]">
              <tr>
                <th className="px-4 py-3 font-semibold">Tên tệp tin</th>
                <th className="px-3 py-3 font-semibold">Nguồn</th>
                <th className="px-3 py-3 font-semibold">Người cập nhật</th>
                <th className="px-3 py-3 font-semibold text-right">Dung lượng</th>
                <th className="px-3 py-3 font-semibold text-right">Mục nội dung</th>
                <th className="px-3 py-3 font-semibold">Thời gian</th>
                <th className="px-4 py-3 font-semibold text-right">Thao tác</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#EFEAE2]">
              {docs.map((doc) => (
                <tr key={doc.id} className="hover:bg-[#FAF8F5]/80">
                  <td className="max-w-[260px] px-4 py-3 font-medium text-[#221B1D]">
                    <div className="flex items-center gap-1.5">
                      <FileText className="h-3.5 w-3.5 shrink-0 text-[#C85A32]" />
                      <span className="truncate" title={doc.filename}>
                        {doc.filename}
                      </span>
                      {doc.used_ocr && (
                        <Badge className="ml-1 border-purple-200 bg-purple-50 px-1.5 py-0 text-[10px] text-purple-700 hover:bg-purple-50">
                          <ScanText className="mr-0.5 h-2.5 w-2.5" /> Bản chụp
                        </Badge>
                      )}
                    </div>
                  </td>
                  <td className="px-3 py-3 text-[#5E5853]">
                    {SOURCE_LABELS[doc.source_type] || doc.source_type}
                  </td>
                  <td className="px-3 py-3 text-[#5E5853]">{doc.uploaded_by}</td>
                  <td className="px-3 py-3 text-right text-[#5E5853]">{doc.size_kb} KB</td>
                  <td className="px-3 py-3 text-right font-semibold text-[#221B1D]">
                    {doc.chunk_count}
                  </td>
                  <td className="px-3 py-3 text-[#7E7771]">{doc.updated_at.slice(0, 16)}</td>
                  <td className="px-4 py-3 text-right">
                    <div className="inline-flex items-center gap-1">
                      {doc.download_url && (
                        <a
                          href={getAuthorizedDownloadUrl(doc.download_url)}
                          target="_blank"
                          rel="noreferrer"
                          title="Tải tệp gốc"
                          className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[#5E5853] hover:bg-[#FAF8F5] hover:text-[#221B1D]"
                        >
                          <Download className="h-4 w-4" />
                        </a>
                      )}
                      <button
                        type="button"
                        onClick={() => handleDelete(doc)}
                        title="Xóa tài liệu"
                        className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[#8C857F] hover:bg-red-50 hover:text-red-600"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {docs.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-[#7E7771]">
                    Chưa có tài liệu nào trong kho lưu trữ.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
