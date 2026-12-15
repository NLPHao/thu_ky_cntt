"use client";

import React, { useEffect, useState } from "react";
import {
  CalendarClock,
  ChevronRight,
  FileUp,
  KeyRound,
  Loader2,
  LogOut,
  Menu,
  MessageSquare,
  MessageSquarePlus,
  Pin,
  PinOff,
  ShieldCheck,
  Trash2,
  UserCheck,
} from "lucide-react";

import ChangePasswordModal from "@/components/ChangePasswordModal";
import ChatPanel from "@/components/ChatPanel";
import KnowledgePanel from "@/components/KnowledgePanel";
import LoginView from "@/components/LoginView";
import ScheduleEmailPanel from "@/components/ScheduleEmailPanel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import {
  ChatMessageItem,
  ChatSessionItem,
  HealthStatus,
  UserAccount,
  clearToken,
  deleteChatSession,
  fetchAppointments,
  fetchChatMessages,
  fetchChatSessions,
  fetchHealth,
  fetchMe,
  getSavedToken,
  togglePinChatSession,
} from "@/lib/api";

type ActiveTab = "chat" | "schedule" | "knowledge";

const ROLE_DISPLAY: Record<string, string> = {
  admin: "Quản trị Khoa",
  lecturer: "Giảng viên",
  student: "Sinh viên CNTT",
};

function makeThreadId(username: string): string {
  return `chat_${username}_${Date.now()}`;
}

export default function HomePage() {
  const [authChecking, setAuthChecking] = useState(true);
  const [currentUser, setCurrentUser] = useState<UserAccount | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>("chat");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [changePwOpen, setChangePwOpen] = useState(false);

  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [backendOnline, setBackendOnline] = useState<boolean>(true);
  const [pendingCount, setPendingCount] = useState<number>(0);

  // Quản lý danh sách hội thoại dùng chung giữa Desktop Sidebar và Mobile/iPad Sheet Drawer
  const [sessions, setSessions] = useState<ChatSessionItem[]>([]);
  const [currentThreadId, setCurrentThreadId] = useState<string>("");
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);

  const canAccessSchedule = Boolean(currentUser);
  const canAccessKnowledge = currentUser?.role === "admin";

  const loadSessions = async () => {
    try {
      const res = await fetchChatSessions();
      setSessions(res.items);
    } catch {
      // handled gracefully
    }
  };

  const refreshSystemStatus = async (user: UserAccount | null = currentUser) => {
    try {
      const h = await fetchHealth();
      setHealth(h);
      setBackendOnline(true);

      if (user) {
        await loadSessions();
        if (user.role === "lecturer" || user.role === "admin") {
          const pending = await fetchAppointments("Pending");
          setPendingCount(pending.items.length);
        } else {
          setPendingCount(0);
        }
      }
    } catch {
      setBackendOnline(false);
    }
  };

  useEffect(() => {
    const restoreSession = async () => {
      const token = getSavedToken();
      if (!token) {
        setAuthChecking(false);
        return;
      }
      try {
        const res = await fetchMe();
        setCurrentUser(res.user);
        setCurrentThreadId(makeThreadId(res.user.username));
        setActiveTab("chat");
        await refreshSystemStatus(res.user);
      } catch {
        clearToken();
        setCurrentUser(null);
      } finally {
        setAuthChecking(false);
      }
    };
    restoreSession();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleAuthenticated = async (user: UserAccount) => {
    setCurrentUser(user);
    setCurrentThreadId(makeThreadId(user.username));
    setMessages([]);
    setActiveTab("chat");
    await refreshSystemStatus(user);
  };

  const handleLogout = () => {
    clearToken();
    setCurrentUser(null);
    setSessions([]);
    setMessages([]);
    setActiveTab("chat");
    setPendingCount(0);
    setMobileMenuOpen(false);
  };

  const handleNewChat = () => {
    if (!currentUser) return;
    setCurrentThreadId(makeThreadId(currentUser.username));
    setMessages([]);
    setActiveTab("chat");
    setMobileMenuOpen(false);
  };

  const handleSelectSession = async (threadId: string) => {
    setCurrentThreadId(threadId);
    setActiveTab("chat");
    setMobileMenuOpen(false);
    try {
      const res = await fetchChatMessages(threadId);
      setMessages(res.items);
    } catch {
      // ignore
    }
  };

  const handleTogglePinSession = async (e: React.MouseEvent, session: ChatSessionItem) => {
    e.stopPropagation();
    try {
      await togglePinChatSession(session.thread_id, !session.is_pinned);
      await loadSessions();
    } catch {
      // ignore
    }
  };

  const handleDeleteSession = async (e: React.MouseEvent, threadId: string) => {
    e.stopPropagation();
    try {
      await deleteChatSession(threadId);
      if (threadId === currentThreadId && currentUser) {
        setCurrentThreadId(makeThreadId(currentUser.username));
        setMessages([]);
      }
      await loadSessions();
    } catch {
      // ignore
    }
  };

  const ensureThreadId = (): string => {
    if (currentThreadId) return currentThreadId;
    const tid = makeThreadId(currentUser?.username || "user");
    setCurrentThreadId(tid);
    return tid;
  };

  if (authChecking) {
    return (
      <div className="flex min-h-[100dvh] items-center justify-center bg-[#FAF8F5]">
        <div className="flex items-center gap-2.5 text-sm text-[#5E5853]">
          <Loader2 className="h-5 w-5 animate-spin text-[#C85A32]" />
          <span>Đang kiểm tra phiên đăng nhập...</span>
        </div>
      </div>
    );
  }

  if (!currentUser) {
    return <LoginView onAuthenticated={handleAuthenticated} />;
  }

  const safeTab: ActiveTab =
    activeTab === "knowledge" && !canAccessKnowledge
      ? "chat"
      : activeTab === "schedule" && !canAccessSchedule
      ? "chat"
      : activeTab;

  const pageTitle =
    safeTab === "chat"
      ? "Trò chuyện Thư ký ảo"
      : safeTab === "schedule"
      ? currentUser.role === "admin"
        ? "Lịch hẹn & Hộp thư Khoa"
        : currentUser.role === "lecturer"
        ? "Quản lý lịch hẹn"
        : "Lịch hẹn của tôi"
      : "Kho tài liệu & Tin tức Khoa";

  const sidebarContent = (
    <div className="flex h-full flex-col bg-[#FAF8F5] text-[#221B1D]">
      {/* Logo thương hiệu Khoa CNTT */}
      <div className="flex items-center justify-between border-b border-[#E6E0D8] px-4 py-4">
        <div className="flex items-center gap-2.5">
          <img
            src="/logo.png"
            alt="Logo Thư ký ảo Khoa CNTT"
            className="h-10 w-10 shrink-0 object-contain"
          />
          <div className="leading-tight">
            <p className="text-sm font-bold tracking-tight text-[#221B1D]">Thư ký ảo CNTT</p>
            <p className="text-[11px] text-[#7E7771]">Đại học Nha Trang</p>
          </div>
        </div>
      </div>

      {/* Điều hướng các màn hình theo quyền RBAC (chiều cao nút >= 44px) */}
      <nav className="space-y-1 p-3">
        <button
          type="button"
          onClick={() => {
            setActiveTab("chat");
            setMobileMenuOpen(false);
          }}
          className={`flex min-h-[44px] w-full items-center gap-2.5 rounded-xl px-3.5 py-2.5 text-left text-xs font-semibold transition ${
            safeTab === "chat"
              ? "bg-[#221B1D] text-white shadow-2xs"
              : "text-[#4A443F] hover:bg-[#EFEAE2]"
          }`}
        >
          <MessageSquare className="h-4 w-4 shrink-0" />
          <span>1. Trò chuyện Thư ký ảo</span>
        </button>

        {canAccessSchedule && (
          <button
            type="button"
            onClick={() => {
              setActiveTab("schedule");
              setMobileMenuOpen(false);
            }}
            className={`flex min-h-[44px] w-full items-center justify-between gap-2 rounded-xl px-3.5 py-2.5 text-left text-xs font-semibold transition ${
              safeTab === "schedule"
                ? "bg-[#221B1D] text-white shadow-2xs"
                : "text-[#4A443F] hover:bg-[#EFEAE2]"
            }`}
          >
            <span className="flex items-center gap-2.5">
              <CalendarClock className="h-4 w-4 shrink-0" />
              <span>
                {currentUser.role === "admin"
                  ? "2. Lịch hẹn & Hộp thư"
                  : currentUser.role === "lecturer"
                  ? "2. Quản lý lịch hẹn"
                  : "2. Lịch hẹn của tôi"}
              </span>
            </span>
            {currentUser.role !== "student" && pendingCount > 0 && (
              <span className="rounded-full bg-[#C85A32] px-2 py-0.5 text-[10px] font-bold text-white">
                {pendingCount}
              </span>
            )}
          </button>
        )}

        {canAccessKnowledge && (
          <button
            type="button"
            onClick={() => {
              setActiveTab("knowledge");
              setMobileMenuOpen(false);
            }}
            className={`flex min-h-[44px] w-full items-center gap-2.5 rounded-xl px-3.5 py-2.5 text-left text-xs font-semibold transition ${
              safeTab === "knowledge"
                ? "bg-[#221B1D] text-white shadow-2xs"
                : "text-[#4A443F] hover:bg-[#EFEAE2]"
            }`}
          >
            <FileUp className="h-4 w-4 shrink-0" />
            <span>3. Kho tài liệu &amp; Tin Khoa</span>
          </button>
        )}
      </nav>

      {/* Lịch sử hội thoại trong Sidebar (tiện truy cập trên cả Mobile Sheet lẫn Desktop) */}
      <div className="flex min-h-0 flex-1 flex-col border-t border-[#E6E0D8] px-3 pt-3">
        <div className="mb-2 flex items-center justify-between">
          <span className="text-[11px] font-semibold tracking-wide text-[#7E7771] uppercase">
            Lịch sử hội thoại
          </span>
          <button
            type="button"
            onClick={handleNewChat}
            className="inline-flex min-h-[36px] items-center gap-1 rounded-lg bg-white px-2.5 py-1 text-[11px] font-semibold text-[#221B1D] ring-1 ring-[#DCD6CE] transition hover:bg-[#F3EFE9]"
          >
            <MessageSquarePlus className="h-3.5 w-3.5 text-[#C85A32]" />
            Mới
          </button>
        </div>

        <div className="flex-1 space-y-1 overflow-y-auto pr-0.5 pb-2">
          {sessions.length === 0 ? (
            <p className="rounded-xl border border-dashed border-[#DCD6CE] p-3 text-center text-[11px] text-[#8A837C]">
              Chưa có cuộc trò chuyện nào.
            </p>
          ) : (
            (() => {
              const pinnedList = sessions.filter((s) => s.is_pinned);
              const recentList = sessions.filter((s) => !s.is_pinned);

              const renderSessionRow = (s: ChatSessionItem) => {
                const isSelected = safeTab === "chat" && s.thread_id === currentThreadId;
                return (
                  <div
                    key={s.thread_id}
                    onClick={() => handleSelectSession(s.thread_id)}
                    className={`group flex min-h-[44px] cursor-pointer items-center justify-between gap-1.5 rounded-xl px-3 py-2 text-left transition ${
                      isSelected
                        ? "bg-white text-[#221B1D] ring-1 ring-[#DCD6CE]"
                        : "text-[#5E5853] hover:bg-[#EFEAE2]/80"
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        {s.is_pinned && (
                          <Pin className="h-3 w-3 shrink-0 fill-[#C85A32] text-[#C85A32]" />
                        )}
                        <p className="truncate text-xs font-medium">{s.title}</p>
                      </div>
                      <p className="text-[10px] text-[#8A837C]">
                        {s.message_count} tin nhắn • {s.updated_at.slice(5, 16)}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-0.5">
                      <button
                        type="button"
                        onClick={(e) => handleTogglePinSession(e, s)}
                        title={s.is_pinned ? "Bỏ ghim hội thoại" : "Ghim hội thoại lên đầu"}
                        className={`flex h-8 w-8 items-center justify-center rounded-lg transition ${
                          s.is_pinned
                            ? "text-[#C85A32] hover:bg-[#FAF5EF]"
                            : "text-[#9A938C] hover:bg-[#EFEAE2] hover:text-[#221B1D] lg:opacity-0 lg:group-hover:opacity-100"
                        }`}
                      >
                        {s.is_pinned ? (
                          <PinOff className="h-3.5 w-3.5" />
                        ) : (
                          <Pin className="h-3.5 w-3.5" />
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={(e) => handleDeleteSession(e, s.thread_id)}
                        title="Xóa hội thoại"
                        className="flex h-8 w-8 items-center justify-center rounded-lg text-[#9A938C] transition hover:bg-red-50 hover:text-red-600 lg:opacity-0 lg:group-hover:opacity-100"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                );
              };

              return (
                <>
                  {pinnedList.length > 0 && (
                    <div className="mb-2 space-y-1">
                      <p className="px-1.5 pt-0.5 text-[10px] font-semibold tracking-wider text-[#C85A32] uppercase">
                        Đã ghim ({pinnedList.length})
                      </p>
                      {pinnedList.map(renderSessionRow)}
                    </div>
                  )}
                  {recentList.length > 0 && (
                    <div className="space-y-1">
                      {pinnedList.length > 0 && (
                        <p className="px-1.5 pt-1 text-[10px] font-semibold tracking-wider text-[#8A837C] uppercase">
                          Gần đây
                        </p>
                      )}
                      {recentList.map(renderSessionRow)}
                    </div>
                  )}
                </>
              );
            })()
          )}
        </div>
      </div>

      {/* Tài khoản, Đổi mật khẩu & Đăng xuất ở đáy Sidebar */}
      <div className="shrink-0 border-t border-[#E6E0D8] p-3">
        <div className="mb-2.5 overflow-hidden rounded-xl bg-white ring-1 ring-[#E6E0D8]">
          <div className="flex items-center gap-2.5 p-2.5">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[#FAF5EF] text-[#C85A32]">
              {currentUser.role === "student" ? (
                <UserCheck className="h-4 w-4" />
              ) : (
                <ShieldCheck className="h-4 w-4" />
              )}
            </div>
            <div className="min-w-0 flex-1 leading-tight">
              <p className="truncate text-xs font-semibold text-[#221B1D]">{currentUser.full_name}</p>
              <p className="truncate text-[11px] text-[#7E7771]">
                {ROLE_DISPLAY[currentUser.role] || currentUser.role}
              </p>
              <p className="truncate text-[10px] text-[#9A938C]">{currentUser.email}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              setMobileMenuOpen(false);
              setChangePwOpen(true);
            }}
            className="flex min-h-[38px] w-full items-center justify-between border-t border-[#EFEAE2] bg-[#FAF8F5]/80 px-3 py-2 text-[11px] font-medium text-[#5E5853] transition hover:bg-[#F3EFE9] hover:text-[#221B1D]"
          >
            <span className="flex items-center gap-2">
              <KeyRound className="h-3.5 w-3.5 text-[#C85A32]" />
              Đổi mật khẩu
            </span>
            <ChevronRight className="h-3.5 w-3.5 text-[#9A938C]" />
          </button>
        </div>

        <Button
          variant="outline"
          onClick={handleLogout}
          className="h-11 w-full justify-center gap-2 rounded-xl border-[#DCD6CE] bg-white text-xs font-medium text-[#5E5853] hover:border-red-200 hover:bg-red-50 hover:text-red-700"
        >
          <LogOut className="h-4 w-4" />
          Đăng xuất
        </Button>
      </div>
    </div>
  );

  return (
    <div className="flex h-[100dvh] w-full overflow-hidden bg-[#FAF8F5]">
      {/* Sidebar cố định bên trái trên Laptop / Desktop (>= 1024px) */}
      <aside className="hidden h-full w-72 shrink-0 border-r border-[#E6E0D8] lg:flex lg:flex-col">
        {sidebarContent}
      </aside>

      {/* Ngăn kéo trượt Sheet (shadcn/ui) trên Mobile & iPad (< 1024px) */}
      <Sheet open={mobileMenuOpen} onOpenChange={setMobileMenuOpen}>
        <SheetContent side="left" className="w-[300px] max-w-[85vw] p-0">
          <SheetTitle className="sr-only">Menu điều hướng Thư ký ảo Khoa CNTT</SheetTitle>
          {sidebarContent}
        </SheetContent>
      </Sheet>

      {/* Khu vực nội dung chính (100dvh, không tràn ngang) */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Thanh Top Bar thích ứng (Hamburger trên Mobile/iPad, tiêu đề gọn trên Desktop) */}
        <header className="flex h-14 shrink-0 items-center justify-between gap-2 border-b border-[#E6E0D8] bg-[#FAF8F5]/95 px-3 backdrop-blur sm:px-5">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Mở menu điều hướng"
              className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-[#DCD6CE] bg-white text-[#221B1D] transition hover:bg-[#F3EFE9] lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>

            <div className="min-w-0">
              <h1 className="truncate text-sm font-bold text-[#221B1D] sm:text-base">
                {pageTitle}
              </h1>
              <p className="hidden truncate text-[11px] text-[#7E7771] sm:block">
                Khoa Công nghệ Thông tin — Trường Đại học Nha Trang
              </p>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {safeTab === "chat" && (
              <button
                type="button"
                onClick={handleNewChat}
                className="inline-flex h-10 items-center gap-1.5 rounded-xl border border-[#DCD6CE] bg-white px-3 text-xs font-medium text-[#221B1D] transition hover:bg-[#F3EFE9] lg:hidden"
              >
                <MessageSquarePlus className="h-4 w-4 text-[#C85A32]" />
                <span className="hidden sm:inline">Mới</span>
              </button>
            )}
            <Badge
              variant="outline"
              className={
                backendOnline
                  ? "border-emerald-200 bg-emerald-50 text-[11px] text-emerald-700"
                  : "border-red-200 bg-red-50 text-[11px] text-red-700"
              }
            >
              <span
                className={`mr-1.5 inline-block h-1.5 w-1.5 rounded-full ${
                  backendOnline ? "bg-emerald-500" : "bg-red-500"
                }`}
              />
              <span className="hidden sm:inline">
                {backendOnline ? "Đang hoạt động" : "Tạm ngắt kết nối"}
              </span>
              <span className="sm:hidden">{backendOnline ? "Trực tuyến" : "Ngắt"}</span>
            </Badge>
          </div>
        </header>

        {!backendOnline && (
          <div className="shrink-0 px-3 pt-2.5 sm:px-5">
            <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
              Hệ thống máy chủ hiện tạm gián đoạn kết nối. Vui lòng thử tải lại trang sau ít phút.
            </div>
          </div>
        )}

        {/* Khung nội dung chính */}
        <main
          className={`min-h-0 flex-1 overflow-x-hidden ${
            safeTab === "chat"
              ? "flex flex-col lg:p-4"
              : "overflow-y-auto p-3 sm:p-5"
          }`}
        >
          {safeTab === "chat" && (
            <ChatPanel
              activeUser={currentUser}
              threadId={currentThreadId}
              messages={messages}
              onMessagesChange={setMessages}
              onEnsureThreadId={ensureThreadId}
              onActivityChange={() => refreshSystemStatus()}
            />
          )}
          {safeTab === "schedule" && canAccessSchedule && (
            <ScheduleEmailPanel
              activeUser={currentUser}
              onAppointmentsUpdated={() => refreshSystemStatus()}
            />
          )}
          {safeTab === "knowledge" && canAccessKnowledge && (
            <KnowledgePanel
              activeUser={currentUser}
              health={health}
              onKnowledgeChanged={() => refreshSystemStatus()}
            />
          )}
        </main>
      </div>

      {/* Hộp thoại Đổi mật khẩu */}
      <ChangePasswordModal
        open={changePwOpen}
        user={currentUser}
        onClose={() => setChangePwOpen(false)}
      />
    </div>
  );
}
