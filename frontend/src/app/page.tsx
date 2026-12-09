"use client";

import React, { useEffect, useState } from "react";
import {
  CalendarClock,
  FileUp,
  GraduationCap,
  Loader2,
  LogOut,
  MessageSquare,
  ShieldCheck,
  UserCheck,
} from "lucide-react";

import ChatPanel from "@/components/ChatPanel";
import KnowledgePanel from "@/components/KnowledgePanel";
import LoginView from "@/components/LoginView";
import ScheduleEmailPanel from "@/components/ScheduleEmailPanel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  HealthStatus,
  UserAccount,
  clearToken,
  fetchAppointments,
  fetchHealth,
  fetchMe,
  getSavedToken,
} from "@/lib/api";

type ActiveTab = "chat" | "schedule" | "knowledge";

const ROLE_DISPLAY: Record<string, string> = {
  admin: "Quản trị Khoa",
  lecturer: "Giảng viên",
  student: "Sinh viên CNTT",
};

export default function HomePage() {
  const [authChecking, setAuthChecking] = useState(true);
  const [currentUser, setCurrentUser] = useState<UserAccount | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>("chat");
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [backendOnline, setBackendOnline] = useState<boolean>(true);
  const [pendingCount, setPendingCount] = useState<number>(0);

  const canAccessSchedule = Boolean(currentUser);
  const canAccessKnowledge = currentUser?.role === "admin";

  const refreshSystemStatus = async (user: UserAccount | null = currentUser) => {
    try {
      const h = await fetchHealth();
      setHealth(h);
      setBackendOnline(true);

      if (user && (user.role === "lecturer" || user.role === "admin")) {
        const pending = await fetchAppointments("Pending");
        setPendingCount(pending.items.length);
      } else {
        setPendingCount(0);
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
    setActiveTab("chat");
    await refreshSystemStatus(user);
  };

  const handleLogout = () => {
    clearToken();
    setCurrentUser(null);
    setActiveTab("chat");
    setPendingCount(0);
  };

  if (authChecking) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F5F7FB]">
        <div className="flex items-center gap-2.5 text-sm text-slate-600">
          <Loader2 className="h-5 w-5 animate-spin text-[#0B3B68]" />
          <span>Đang kiểm tra phiên đăng nhập...</span>
        </div>
      </div>
    );
  }

  if (!currentUser) {
    return <LoginView onAuthenticated={handleAuthenticated} />;
  }

  // Đảm bảo không bao giờ render tab vượt quá quyền hạn của vai trò hiện tại
  const safeTab: ActiveTab =
    activeTab === "knowledge" && !canAccessKnowledge
      ? "chat"
      : activeTab === "schedule" && !canAccessSchedule
      ? "chat"
      : activeTab;

  return (
    <div className="flex min-h-screen flex-col">
      {/* Thanh Header trang nhã của Khoa CNTT - ĐH Nha Trang */}
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#0B3B68] text-white shadow-xs">
              <GraduationCap className="h-6 w-6" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base font-bold tracking-tight text-[#0B3B68]">
                  Thư ký ảo Khoa CNTT
                </h1>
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
                  {backendOnline ? "Đang hoạt động" : "Tạm ngắt kết nối"}
                </Badge>
              </div>
              <p className="text-xs text-slate-500">
                Trường Đại học Nha Trang • Cổng hỗ trợ học vụ Khoa Công nghệ Thông tin
              </p>
            </div>
          </div>

          {/* Thông tin tài khoản đã xác thực & nút Đăng xuất */}
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs">
              {currentUser.role === "student" ? (
                <UserCheck className="h-4 w-4 text-sky-700" />
              ) : (
                <ShieldCheck className="h-4 w-4 text-[#0B3B68]" />
              )}
              <div className="leading-tight">
                <p className="font-semibold text-slate-800">{currentUser.full_name}</p>
                <p className="text-[11px] text-slate-500">
                  {ROLE_DISPLAY[currentUser.role] || currentUser.role} • {currentUser.email}
                </p>
              </div>
            </div>
            <Button
              size="sm"
              variant="outline"
              onClick={handleLogout}
              className="gap-1.5 text-xs text-slate-600 hover:border-red-200 hover:bg-red-50 hover:text-red-700"
            >
              <LogOut className="h-3.5 w-3.5" />
              Đăng xuất
            </Button>
          </div>
        </div>

        {/* Thanh điều hướng phân quyền chặt theo 3 vai trò */}
        <div className="border-t border-slate-100 bg-slate-50/70">
          <div className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-4 py-1.5">
            <button
              type="button"
              onClick={() => setActiveTab("chat")}
              className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                safeTab === "chat"
                  ? "bg-white text-[#0B3B68] shadow-2xs ring-1 ring-slate-200"
                  : "text-slate-600 hover:bg-white/60 hover:text-slate-900"
              }`}
            >
              <MessageSquare className="h-4 w-4" />
              1. Trò chuyện Thư ký ảo
            </button>

            {canAccessSchedule && (
              <button
                type="button"
                onClick={() => setActiveTab("schedule")}
                className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                  safeTab === "schedule"
                    ? "bg-white text-[#0B3B68] shadow-2xs ring-1 ring-slate-200"
                    : "text-slate-600 hover:bg-white/60 hover:text-slate-900"
                }`}
              >
                <CalendarClock className="h-4 w-4" />
                {currentUser.role === "student" ? "2. Lịch hẹn của tôi" : "2. Lịch hẹn & Hộp thư"}
                {currentUser.role !== "student" && pendingCount > 0 && (
                  <span className="ml-0.5 rounded-full bg-amber-500 px-1.5 py-0.5 text-[10px] font-bold text-white">
                    {pendingCount}
                  </span>
                )}
              </button>
            )}

            {canAccessKnowledge && (
              <button
                type="button"
                onClick={() => setActiveTab("knowledge")}
                className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                  safeTab === "knowledge"
                    ? "bg-white text-[#0B3B68] shadow-2xs ring-1 ring-slate-200"
                    : "text-slate-600 hover:bg-white/60 hover:text-slate-900"
                }`}
              >
                <FileUp className="h-4 w-4" />
                3. Kho tài liệu &amp; Tin tức Khoa
              </button>
            )}
          </div>
        </div>
      </header>

      {!backendOnline && (
        <div className="mx-auto mt-3 w-full max-w-7xl px-4">
          <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
            Hệ thống máy chủ hiện tạm gián đoạn kết nối. Vui lòng thử tải lại trang sau ít phút.
          </div>
        </div>
      )}

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-4">
        {safeTab === "chat" && (
          <ChatPanel activeUser={currentUser} onActivityChange={() => refreshSystemStatus()} />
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
  );
}
