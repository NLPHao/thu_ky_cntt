"use client";

import React, { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  CalendarClock,
  Download,
  FileText,
  Globe,
  Loader2,
  Mail,
  Search,
  Send,
  User,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  ChatMessageItem,
  UserAccount,
  getAuthorizedDownloadUrl,
  sendChat,
} from "@/lib/api";

interface ChatPanelProps {
  activeUser: UserAccount;
  threadId: string;
  messages: ChatMessageItem[];
  onMessagesChange: React.Dispatch<React.SetStateAction<ChatMessageItem[]>>;
  onEnsureThreadId: () => string;
  onActivityChange?: () => void;
}

const ACTION_LABELS: Record<string, { label: string; icon: React.ReactNode }> = {
  rag_search: { label: "Đã tra cứu tài liệu Khoa", icon: <Search className="h-3 w-3" /> },
  web_search: { label: "Đã tìm tin trên cổng NTU", icon: <Globe className="h-3 w-3" /> },
  check_lecturer_schedule: {
    label: "Đã kiểm tra lịch giảng viên",
    icon: <CalendarClock className="h-3 w-3" />,
  },
  book_appointment: { label: "Đã ghi nhận lịch hẹn", icon: <CalendarClock className="h-3 w-3" /> },
  read_recent_emails: { label: "Đã kiểm tra hộp thư", icon: <Mail className="h-3 w-3" /> },
  send_email: { label: "Đã xử lý gửi thư", icon: <Mail className="h-3 w-3" /> },
};

const STUDENT_PROMPTS = [
  "Thủ tục xin giấy giới thiệu thực tập nộp ở đâu và mất bao lâu?",
  "Tôi đang định cư ở nước ngoài, tôi có đủ điều kiện dự tuyển giảng viên ĐH Nha Trang 2026 không?",
  "Kiểm tra giúp mình lịch tiếp sinh viên cố định của thầy Trần Văn Khoa.",
  "Đặt lịch hẹn gặp thầy Trần Văn Khoa vào 15:00 ngày 2026-12-18 để hỏi về đề tài thực tập.",
];

const STAFF_PROMPTS = [
  "Kiểm tra danh sách lịch hẹn hiện có của giảng viên Trần Văn Khoa.",
  "Tóm tắt thông tin chương trình thực tập TMA Solutions Bình Định đợt tháng 01/2027.",
  "Đọc và tóm tắt các thư mới nhất trong hộp thư.",
  "Cho tôi xem các tiêu chí tuyển dụng giảng viên CNTT năm 2026 (mã số 30 và 31).",
];

export default function ChatPanel({
  activeUser,
  threadId,
  messages,
  onMessagesChange,
  onEnsureThreadId,
  onActivityChange,
}: ChatPanelProps) {
  const [input, setInput] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isSending]);

  useEffect(() => {
    setErrorMsg(null);
  }, [threadId]);

  const handleSend = async (customPrompt?: string) => {
    const text = (customPrompt ?? input).trim();
    if (!text || isSending) return;

    setErrorMsg(null);
    if (!customPrompt) setInput("");

    const optimisticUser: ChatMessageItem = {
      sender: "user",
      content: text,
      created_at: new Date().toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" }),
    };
    onMessagesChange((prev) => [...prev, optimisticUser]);
    setIsSending(true);

    const activeThread = threadId || onEnsureThreadId();

    try {
      const resp = await sendChat({
        message: text,
        thread_id: activeThread,
      });

      const assistantMsg: ChatMessageItem = {
        sender: "assistant",
        content: resp.reply,
        tools_used: resp.tools_used,
        attachments: resp.attachments,
        created_at: new Date().toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" }),
      };
      onMessagesChange((prev) => [...prev, assistantMsg]);
      onActivityChange?.();
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Hệ thống tạm thời chưa phản hồi, vui lòng thử lại."
      );
    } finally {
      setIsSending(false);
    }
  };

  const suggestions = activeUser.role === "student" ? STUDENT_PROMPTS : STAFF_PROMPTS;

  return (
    <div className="flex h-full min-h-0 w-full flex-col overflow-hidden bg-white lg:rounded-2xl lg:border lg:border-[#E6E0D8] lg:shadow-2xs">
      {/* Khu vực tin nhắn cuộn độc lập bên trong 100dvh */}
      <div className="flex-1 space-y-4 overflow-y-auto overflow-x-hidden px-3 py-4 sm:px-5 sm:py-5">
        {messages.length === 0 ? (
          <div className="mx-auto flex max-w-2xl flex-col items-center justify-center py-6 text-center sm:py-10">
            <div className="mb-3 flex h-16 w-16 items-center justify-center rounded-2xl bg-[#F3F8FE] p-2 ring-1 ring-sky-100">
              <img
                src="/logo.png"
                alt="Thư ký ảo Khoa CNTT"
                className="h-full w-full object-contain"
              />
            </div>
            <h2 className="text-lg font-bold tracking-tight text-[#221B1D] sm:text-xl">
              Xin chào {activeUser.full_name}!
            </h2>
            <p className="mt-1.5 max-w-lg text-xs leading-relaxed text-[#6B6560] sm:text-sm">
              Tôi hỗ trợ tra cứu thông báo, quy chế, biểu mẫu của Khoa CNTT kèm tải tệp tài liệu gốc, kiểm tra lịch tiếp sinh viên, đặt lịch hẹn giảng viên và hỗ trợ thông tin hộp thư.
            </p>

            <div className="mt-6 grid w-full grid-cols-1 gap-2.5 sm:grid-cols-2">
              {suggestions.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => handleSend(q)}
                  className="min-h-[48px] rounded-xl border border-[#E6E0D8] bg-[#FAF8F5] p-3.5 text-left text-xs leading-relaxed text-[#352F2C] transition hover:border-[#221B1D]/40 hover:bg-[#F3EFE9]"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg, idx) => {
            const isUser = msg.sender === "user";
            return (
              <div
                key={msg.id ?? idx}
                className={`flex gap-2.5 sm:gap-3 ${isUser ? "justify-end" : "justify-start"}`}
              >
                {!isUser && (
                  <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#F3F8FE] p-1 ring-1 ring-sky-100">
                    <img
                      src="/logo.png"
                      alt="Thư ký ảo"
                      className="h-full w-full object-contain"
                    />
                  </div>
                )}

                {/* Bong bóng chat giới hạn max-w-[85%] sm:max-w-[75%] theo đúng quy chuẩn Responsive */}
                <div
                  className={`max-w-[85%] space-y-2 sm:max-w-[75%] ${
                    isUser ? "items-end" : "items-start"
                  }`}
                >
                  {!isUser && msg.tools_used && msg.tools_used.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      {msg.tools_used.map((toolName) => {
                        const meta = ACTION_LABELS[toolName] || {
                          label: "Đã xử lý yêu cầu",
                          icon: <Search className="h-3 w-3" />,
                        };
                        return (
                          <Badge
                            key={toolName}
                            variant="secondary"
                            className="gap-1 border border-[#E6DCD2] bg-[#FAF5EF] text-[11px] font-medium text-[#7A3A22]"
                          >
                            {meta.icon}
                            {meta.label}
                          </Badge>
                        );
                      })}
                    </div>
                  )}

                  <div
                    className={`break-words rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed sm:px-4 sm:py-3 ${
                      isUser
                        ? "bg-[#221B1D] text-white"
                        : "border border-[#E6E0D8] bg-[#FAF8F5] text-[#221B1D]"
                    }`}
                  >
                    {isUser ? (
                      <p className="whitespace-pre-wrap">{msg.content}</p>
                    ) : (
                      <div className="prose prose-sm max-w-none overflow-x-auto prose-p:my-1.5 prose-ul:my-1.5 prose-li:my-0.5 prose-table:my-2 prose-th:border prose-th:border-[#DCD6CE] prose-th:bg-[#F1ECE5] prose-th:px-2 prose-th:py-1 prose-td:border prose-td:border-[#E6E0D8] prose-td:px-2 prose-td:py-1">
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
                      </div>
                    )}
                  </div>

                  {/* Thẻ tệp đính kèm gốc dễ chạm trên Mobile/iPad */}
                  {!isUser && msg.attachments && msg.attachments.length > 0 && (
                    <div className="flex flex-wrap gap-2 pt-0.5">
                      {msg.attachments.map((att) => (
                        <a
                          key={att.filename}
                          href={getAuthorizedDownloadUrl(att.download_url)}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex min-h-[40px] max-w-full items-center gap-2 rounded-xl border border-[#DCD6CE] bg-white px-3 py-1.5 text-xs font-medium text-[#221B1D] transition hover:border-[#221B1D]"
                        >
                          <FileText className="h-3.5 w-3.5 shrink-0 text-[#C85A32]" />
                          <span className="truncate">{att.filename}</span>
                          <span className="shrink-0 text-[11px] text-[#7E7771]">
                            ({/^\d/.test(att.size_kb) ? `${att.size_kb} KB` : att.size_kb})
                          </span>
                          <Download className="h-3.5 w-3.5 shrink-0" />
                        </a>
                      ))}
                    </div>
                  )}
                </div>

                {isUser && (
                  <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#EAE4DC] text-[#352F2C]">
                    <User className="h-4 w-4" />
                  </div>
                )}
              </div>
            );
          })
        )}

        {isSending && (
          <div className="flex items-start gap-2.5 sm:gap-3">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#F3F8FE] p-1 ring-1 ring-sky-100">
              <img
                src="/logo.png"
                alt="Thư ký ảo"
                className="h-full w-full object-contain"
              />
            </div>
            <div className="flex items-center gap-2.5 rounded-2xl border border-[#E6DCD2] bg-[#FAF5EF] px-4 py-2.5 text-xs text-[#6B3723]">
              <Loader2 className="h-4 w-4 animate-spin text-[#C85A32]" />
              <span>Thư ký ảo đang tra cứu và xử lý yêu cầu...</span>
            </div>
          </div>
        )}

        {errorMsg && (
          <div className="rounded-xl border border-[#E5B4A8] bg-[#FDF1EE] px-4 py-2.5 text-xs text-[#9B2C18]">
            {errorMsg}
          </div>
        )}
        <div ref={endRef} />
      </div>

      {/* Ô nhập tin nhắn cố định đáy, tối ưu vùng chạm >= 44px cho Mobile/iPad */}
      <div className="shrink-0 border-t border-[#E6E0D8] bg-[#FAF8F5] p-2.5 sm:p-3.5">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSend();
          }}
          className="mx-auto flex max-w-4xl items-end gap-2"
        >
          <Textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
            placeholder="Nhập câu hỏi hoặc yêu cầu của bạn..."
            className="min-h-[44px] max-h-[120px] resize-none rounded-xl border-[#DCD6CE] bg-white py-2.5 text-sm focus-visible:border-[#221B1D]"
            disabled={isSending}
          />
          <Button
            type="submit"
            disabled={isSending || !input.trim()}
            className="h-11 min-w-[44px] shrink-0 rounded-xl bg-[#221B1D] px-4 text-white hover:bg-[#352C2F] sm:h-12 sm:px-5"
          >
            {isSending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
            <span className="ml-1.5 hidden sm:inline">Gửi</span>
          </Button>
        </form>
      </div>
    </div>
  );
}
