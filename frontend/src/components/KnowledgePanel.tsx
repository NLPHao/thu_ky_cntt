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
    <div className="space-y-4">
      {/* 3 thẻ thống kê thân thiện (không dùng thuật ngữ công nghệ) */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Card className="p-3.5">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>Tổng số tài liệu</span>
            <BookOpen className="h-4 w-4 text-[#0B3B68]" />
          </div>
          <p className="mt-1.5 text-2xl font-bold text-slate-900">{docs.length}</p>
          <p className="text-[11px] text-slate-500">Đang phục vụ tra cứu học vụ</p>
        </Card>

        <Card className="p-3.5">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>Mục nội dung đã lập chỉ mục</span>
            <Layers className="h-4 w-4 text-emerald-600" />
          </div>
          <p className="mt-1.5 text-2xl font-bold text-slate-900">
            {health?.rag_stats.total_chunks ?? totalChunks}
          </p>
          <p className="text-[11px] text-slate-500">Sẵn sàng trả lời nhanh cho sinh viên</p>
        </Card>

        <Card className="p-3.5">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>Cập nhật tin Khoa gần nhất</span>
            <Globe className="h-4 w-4 text-indigo-600" />
          </div>
          <p className="mt-1.5 text-sm font-semibold text-slate-900">
            {health?.last_web_crawl || "Chưa ghi nhận"}
          </p>
          <p className="text-[11px] text-slate-500">
            Tự động đồng bộ mỗi {health?.auto_crawl_interval_hours ?? 12} giờ khi có mạng
          </p>
        </Card>
      </div>

      {feedback && (
        <div
          className={`rounded-xl border px-4 py-2.5 text-xs font-medium ${
            feedback.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-red-200 bg-red-50 text-red-700"
          }`}
        >
          {feedback.text}
        </div>
      )}

      {/* Khu vực hành động Quản trị Khoa */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="flex flex-col justify-between gap-3 p-4">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              Tải lên văn bản, biểu mẫu mới (.pdf, .docx, .txt, .md)
            </h3>
            <p className="mt-1 text-xs text-slate-500">
              Hệ thống hỗ trợ đọc bảng biểu Word và <strong>tự động nhận diện chữ tiếng Việt</strong> đối với các công văn PDF bản chụp đóng dấu đỏ.
            </p>
          </div>
          <div className="flex items-center gap-2">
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
              className="bg-[#0B3B68] hover:bg-[#092E52]"
            >
              {uploading ? (
                <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
              ) : (
                <Upload className="mr-1.5 h-4 w-4" />
              )}
              {uploading ? "Đang xử lý & lưu tài liệu..." : "Chọn tệp để tải lên"}
            </Button>
            <span className="text-xs text-slate-500">Người thực hiện: {activeUser.full_name}</span>
          </div>
        </Card>

        <Card className="flex flex-col justify-between gap-3 p-4">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              Cập nhật thông báo từ Cổng thông tin Khoa CNTT
            </h3>
            <p className="mt-1 text-xs text-slate-500">
              Tự động thu thập các thông báo mới nhất và tệp công văn đính kèm từ trang chủ Khoa Công nghệ Thông tin ĐH Nha Trang.
            </p>
          </div>
          <div>
            <Button
              variant="outline"
              onClick={handleCrawl}
              disabled={crawling}
              className="border-[#0B3B68]/30 text-[#0B3B68] hover:bg-[#0B3B68]/5"
            >
              {crawling ? (
                <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
              ) : (
                <Globe className="mr-1.5 h-4 w-4" />
              )}
              {crawling ? "Đang cập nhật thông báo..." : "Cập nhật thông báo Khoa ngay"}
            </Button>
          </div>
        </Card>
      </div>

      {/* Bảng danh sách tài liệu */}
      <Card className="overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
          <h3 className="text-sm font-semibold text-slate-900">
            Danh sách tài liệu của Khoa ({docs.length} tệp)
          </h3>
          <Button size="sm" variant="outline" onClick={loadDocs} className="h-7 text-xs">
            <RefreshCw className={`mr-1 h-3 w-3 ${loading ? "animate-spin" : ""}`} />
            Làm mới
          </Button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
              <tr>
                <th className="px-4 py-2.5 font-semibold">Tên tệp tin</th>
                <th className="px-3 py-2.5 font-semibold">Nguồn</th>
                <th className="px-3 py-2.5 font-semibold">Người cập nhật</th>
                <th className="px-3 py-2.5 font-semibold text-right">Dung lượng</th>
                <th className="px-3 py-2.5 font-semibold text-right">Mục nội dung</th>
                <th className="px-3 py-2.5 font-semibold">Thời gian</th>
                <th className="px-4 py-2.5 font-semibold text-right">Thao tác</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {docs.map((doc) => (
                <tr key={doc.id} className="hover:bg-slate-50/70">
                  <td className="max-w-[280px] px-4 py-2.5 font-medium text-slate-800">
                    <div className="flex items-center gap-1.5">
                      <FileText className="h-3.5 w-3.5 shrink-0 text-[#0B3B68]" />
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
                  <td className="px-3 py-2.5 text-slate-600">
                    {SOURCE_LABELS[doc.source_type] || doc.source_type}
                  </td>
                  <td className="px-3 py-2.5 text-slate-600">{doc.uploaded_by}</td>
                  <td className="px-3 py-2.5 text-right text-slate-600">{doc.size_kb} KB</td>
                  <td className="px-3 py-2.5 text-right font-semibold text-slate-800">
                    {doc.chunk_count}
                  </td>
                  <td className="px-3 py-2.5 text-slate-500">{doc.updated_at.slice(0, 16)}</td>
                  <td className="px-4 py-2.5 text-right">
                    <div className="inline-flex items-center gap-1">
                      {doc.download_url && (
                        <a
                          href={getAuthorizedDownloadUrl(doc.download_url)}
                          target="_blank"
                          rel="noreferrer"
                          title="Tải tệp gốc"
                          className="rounded-md p-1.5 text-slate-500 hover:bg-sky-50 hover:text-[#0B3B68]"
                        >
                          <Download className="h-3.5 w-3.5" />
                        </a>
                      )}
                      <button
                        type="button"
                        onClick={() => handleDelete(doc)}
                        title="Xóa tài liệu"
                        className="rounded-md p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {docs.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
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
