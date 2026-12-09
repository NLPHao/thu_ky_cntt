"use client";

import React, { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  Bot,
  CalendarClock,
  Download,
  FileText,
  Globe,
  Loader2,
  Mail,
  MessageSquarePlus,
  Search,
  Send,
  Trash2,
  User,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import {
  ChatMessageItem,
  ChatSessionItem,
  UserAccount,
  deleteChatSession,
  fetchChatMessages,
  fetchChatSessions,
  getAuthorizedDownloadUrl,
  sendChat,
} from "@/lib/api";

interface ChatPanelProps {
  activeUser: UserAccount;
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

function createThreadId(username: string): string {
  return `chat_${username}_${Date.now()}`;
}

export default function ChatPanel({ activeUser, onActivityChange }: ChatPanelProps) {
  const [sessions, setSessions] = useState<ChatSessionItem[]>([]);
  const [currentThreadId, setCurrentThreadId] = useState<string>("");
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [input, setInput] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  const loadSessions = async () => {
    try {
      const data = await fetchChatSessions();
      setSessions(data.items);
    } catch {
      // handled on action
    }
  };

  useEffect(() => {
    setCurrentThreadId(createThreadId(activeUser.username));
    setMessages([]);
    setErrorMsg(null);
    loadSessions();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeUser.id]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isSending]);

  const handleSelectSession = async (threadId: string) => {
    setCurrentThreadId(threadId);
    setErrorMsg(null);
    try {
      const data = await fetchChatMessages(threadId);
      setMessages(data.items);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Không tải được lịch sử hội thoại.");
    }
  };

  const handleNewChat = () => {
    setCurrentThreadId(createThreadId(activeUser.username));
    setMessages([]);
    setErrorMsg(null);
  };

  const handleDeleteSession = async (e: React.MouseEvent, threadId: string) => {
    e.stopPropagation();
    try {
      await deleteChatSession(threadId);
      if (threadId === currentThreadId) {
        handleNewChat();
      }
      await loadSessions();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Không thể xóa hội thoại.");
    }
  };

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
    setMessages((prev) => [...prev, optimisticUser]);
    setIsSending(true);

    const activeThread = currentThreadId || createThreadId(activeUser.username);
    if (!currentThreadId) setCurrentThreadId(activeThread);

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
      setMessages((prev) => [...prev, assistantMsg]);
      await loadSessions();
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
  const roleLabel =
    activeUser.role === "admin"
      ? "Quản trị Khoa"
      : activeUser.role === "lecturer"
      ? "Giảng viên"
      : "Sinh viên Khoa CNTT";

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
      {/* Sidebar lịch sử hội thoại */}
      <Card className="flex flex-col gap-3 p-3.5 lg:col-span-3 lg:h-[75vh]">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-800">Lịch sử hội thoại</h2>
            <p className="text-xs text-slate-500">Các cuộc trò chuyện của bạn</p>
          </div>
          <Button size="sm" onClick={handleNewChat} className="bg-[#0B3B68] hover:bg-[#092E52]">
            <MessageSquarePlus className="mr-1.5 h-3.5 w-3.5" />
            Mới
          </Button>
        </div>

        <div className="flex-1 space-y-1.5 overflow-y-auto pr-1">
          {sessions.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
              Chưa có cuộc trò chuyện nào được lưu.
            </div>
          ) : (
            sessions.map((s) => {
              const active = s.thread_id === currentThreadId;
              return (
                <div
                  key={s.thread_id}
                  onClick={() => handleSelectSession(s.thread_id)}
                  className={`group flex cursor-pointer items-start justify-between gap-2 rounded-lg border p-2.5 text-left transition ${
                    active
                      ? "border-[#0B3B68]/40 bg-[#0B3B68]/8 text-[#0B3B68]"
                      : "border-transparent bg-slate-50/70 text-slate-700 hover:border-slate-200 hover:bg-slate-100/80"
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-medium">{s.title}</p>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      {s.message_count} tin nhắn • {s.updated_at.slice(5, 16)}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => handleDeleteSession(e, s.thread_id)}
                    title="Xóa hội thoại"
                    className="rounded p-1 text-slate-400 opacity-0 transition hover:bg-red-50 hover:text-red-600 group-hover:opacity-100"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              );
            })
          )}
        </div>
      </Card>

      {/* Khung trò chuyện chính */}
      <Card className="flex flex-col overflow-hidden lg:col-span-9 lg:h-[75vh]">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50/70 px-4 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#0B3B68] text-white">
              <Bot className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Thư ký ảo Khoa Công nghệ Thông tin — ĐH Nha Trang
              </h2>
              <p className="text-xs text-slate-500">
                Tài khoản:{" "}
                <span className="font-medium text-slate-700">
                  {activeUser.full_name} ({roleLabel})
                </span>
              </p>
            </div>
          </div>
          <Badge variant="outline" className="border-sky-200 bg-sky-50 text-sky-800">
            Hỗ trợ học vụ trực tuyến
          </Badge>
        </div>

        {/* Nội dung tin nhắn */}
        <div className="flex-1 space-y-4 overflow-y-auto bg-white p-4">
          {messages.length === 0 ? (
            <div className="mx-auto flex max-w-2xl flex-col items-center justify-center py-6 text-center">
              <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-[#0B3B68]/10 text-[#0B3B68]">
                <Bot className="h-6 w-6" />
              </div>
              <h3 className="text-base font-semibold text-slate-900">
                Xin chào {activeUser.full_name}! Tôi có thể hỗ trợ gì hôm nay?
              </h3>
              <p className="mt-1 max-w-lg text-sm text-slate-500">
                Tôi hỗ trợ tra cứu thông báo, quy chế, biểu mẫu của Khoa CNTT kèm tải tệp tài liệu gốc, kiểm tra lịch tiếp sinh viên, đặt lịch hẹn giảng viên và hỗ trợ thông tin hộp thư.
              </p>

              <div className="mt-5 grid w-full grid-cols-1 gap-2 sm:grid-cols-2">
                {suggestions.map((q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => handleSend(q)}
                    className="rounded-xl border border-slate-200 bg-slate-50/80 p-3 text-left text-xs text-slate-700 transition hover:border-[#0B3B68]/40 hover:bg-[#0B3B68]/5"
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
                  className={`flex gap-3 ${isUser ? "justify-end" : "justify-start"}`}
                >
                  {!isUser && (
                    <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#0B3B68] text-white">
                      <Bot className="h-4 w-4" />
                    </div>
                  )}

                  <div className={`max-w-[85%] space-y-2 ${isUser ? "items-end" : "items-start"}`}>
                    {/* Nhãn trạng thái tác vụ thân thiện (không chứa tên công nghệ) */}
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
                              className="gap-1 border border-sky-200 bg-sky-50 text-[11px] font-medium text-sky-800"
                            >
                              {meta.icon}
                              {meta.label}
                            </Badge>
                          );
                        })}
                      </div>
                    )}

                    {/* Bong bóng nội dung */}
                    <div
                      className={`rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                        isUser
                          ? "bg-[#0B3B68] text-white"
                          : "border border-slate-200 bg-slate-50/70 text-slate-800"
                      }`}
                    >
                      {isUser ? (
                        <p className="whitespace-pre-wrap">{msg.content}</p>
                      ) : (
                        <div className="prose prose-sm max-w-none prose-p:my-1.5 prose-ul:my-1.5 prose-li:my-0.5 prose-table:my-2 prose-th:border prose-th:border-slate-300 prose-th:bg-slate-100 prose-th:px-2 prose-th:py-1 prose-td:border prose-td:border-slate-200 prose-td:px-2 prose-td:py-1">
                          <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
                        </div>
                      )}
                    </div>

                    {/* Thẻ tệp đính kèm gốc bấm tải trực tiếp */}
                    {!isUser && msg.attachments && msg.attachments.length > 0 && (
                      <div className="flex flex-wrap gap-2 pt-0.5">
                        {msg.attachments.map((att) => (
                          <a
                            key={att.filename}
                            href={getAuthorizedDownloadUrl(att.download_url)}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-2 rounded-xl border border-[#0B3B68]/25 bg-[#0B3B68]/5 px-3 py-1.5 text-xs font-medium text-[#0B3B68] transition hover:bg-[#0B3B68]/10"
                          >
                            <FileText className="h-3.5 w-3.5 shrink-0" />
                            <span className="max-w-[220px] truncate">{att.filename}</span>
                            <span className="text-[11px] text-slate-500">({att.size_kb} KB)</span>
                            <Download className="h-3.5 w-3.5 shrink-0" />
                          </a>
                        ))}
                      </div>
                    )}
                  </div>

                  {isUser && (
                    <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-200 text-slate-700">
                      <User className="h-4 w-4" />
                    </div>
                  )}
                </div>
              );
            })
          )}

          {isSending && (
            <div className="flex items-start gap-3">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#0B3B68] text-white">
                <Bot className="h-4 w-4" />
              </div>
              <div className="flex items-center gap-2.5 rounded-2xl border border-sky-200 bg-sky-50/80 px-4 py-2.5 text-xs text-sky-900">
                <Loader2 className="h-4 w-4 animate-spin text-[#0B3B68]" />
                <span>Thư ký ảo đang tra cứu và xử lý yêu cầu của bạn...</span>
              </div>
            </div>
          )}

          {errorMsg && (
            <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-700">
              {errorMsg}
            </div>
          )}
          <div ref={endRef} />
        </div>

        {/* Ô nhập tin nhắn */}
        <div className="border-t border-slate-200 bg-slate-50/60 p-3">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSend();
            }}
            className="flex items-end gap-2"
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
              placeholder="Nhập câu hỏi về Khoa CNTT, yêu cầu đặt lịch hẹn giảng viên hoặc thông tin hộp thư... (Enter để gửi)"
              className="min-h-[48px] max-h-[120px] resize-none bg-white text-sm"
              disabled={isSending}
            />
            <Button
              type="submit"
              disabled={isSending || !input.trim()}
              className="h-12 bg-[#0B3B68] px-5 hover:bg-[#092E52]"
            >
              {isSending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
              <span className="ml-1.5 hidden sm:inline">Gửi</span>
            </Button>
          </form>
        </div>
      </Card>
    </div>
  );
}
