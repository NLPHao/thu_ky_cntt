"use client";

import React, { useEffect, useState } from "react";
import {
  Bot,
  CalendarClock,
  Cpu,
  Database,
  FileUp,
  GraduationCap,
  MessageSquare,
  ShieldCheck,
  UserCheck,
} from "lucide-react";

import ChatPanel from "@/components/ChatPanel";
import KnowledgePanel from "@/components/KnowledgePanel";
import ScheduleEmailPanel from "@/components/ScheduleEmailPanel";
import { Badge } from "@/components/ui/badge";
import {
  HealthStatus,
  UserAccount,
  fetchAppointments,
  fetchHealth,
  fetchUsers,
} from "@/lib/api";

type ActiveTab = "chat" | "schedule" | "knowledge";

const FALLBACK_USERS: UserAccount[] = [
  {
    id: 1,
    username: "sv_k65",
    full_name: "Nguyễn Lê Phi Hào",
    email: "hao.nlp.65cntt@ntu.edu.vn",
    role: "student",
    student_id: "65130812",
    department: "Khoa Công nghệ Thông tin (K65)",
    created_at: "",
  },
  {
    id: 2,
    username: "gv_hungnd",
    full_name: "Nguyễn Đình Hưng",
    email: "hungnd@ntu.edu.vn",
    role: "lecturer",
    student_id: "",
    department: "Khoa Công nghệ Thông tin",
    created_at: "",
  },
];

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("chat");
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [backendOnline, setBackendOnline] = useState<boolean>(true);
  const [users, setUsers] = useState<UserAccount[]>(FALLBACK_USERS);
  const [activeUser, setActiveUser] = useState<UserAccount>(FALLBACK_USERS[0]);
  const [pendingCount, setPendingCount] = useState<number>(0);

  const refreshSystemStatus = async () => {
    try {
      const [h, u, pending] = await Promise.all([
        fetchHealth(),
        fetchUsers(),
        fetchAppointments("Pending"),
      ]);
      setHealth(h);
      setBackendOnline(true);
      setPendingCount(pending.items.length);

      if (u.items.length > 0) {
        // Lấy 1 tài khoản Sinh viên mẫu & 1 tài khoản Giảng viên (thầy Nguyễn Đình Hưng) để chuyển đổi nhanh
        const student = u.items.find((x) => x.role === "student") || u.items[0];
        const lecturer =
          u.items.find((x) => x.username === "gv_hungnd") ||
          u.items.find((x) => x.role === "lecturer") ||
          u.items[0];
        const quickList = student.id === lecturer.id ? [student] : [student, lecturer];
        setUsers(quickList);
        setActiveUser((prev) => quickList.find((x) => x.role === prev.role) || student);
      }
    } catch {
      setBackendOnline(false);
    }
  };

  useEffect(() => {
    refreshSystemStatus();
  }, []);

  return (
    <div className="flex min-h-screen flex-col">
      {/* Thanh Header học thuật ĐH Nha Trang */}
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
                  {backendOnline ? "Local AI Sẵn sàng" : "Chưa bật Backend :8000"}
                </Badge>
              </div>
              <p className="text-xs text-slate-500">
                Trường Đại học Nha Trang •{" "}
                <span className="inline-flex items-center gap-1">
                  <Cpu className="h-3 w-3" /> {health?.ollama_model || "qwen2.5:3b"}
                </span>{" "}
                •{" "}
                <span className="inline-flex items-center gap-1">
                  <Database className="h-3 w-3" /> {health?.database.dialect?.toUpperCase() || "SQL"}
                </span>
              </p>
            </div>
          </div>

          {/* Bộ chuyển đổi nhanh 2 tài khoản mẫu: Sinh viên <-> Giảng viên */}
          <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 p-1">
            {users.map((u) => {
              const isSelected = activeUser.id === u.id;
              return (
                <button
                  key={u.id}
                  type="button"
                  onClick={() => setActiveUser(u)}
                  className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                    isSelected
                      ? "bg-[#0B3B68] text-white shadow-xs"
                      : "text-slate-600 hover:bg-slate-200/70"
                  }`}
                >
                  {u.role === "lecturer" ? (
                    <ShieldCheck className="h-3.5 w-3.5" />
                  ) : (
                    <UserCheck className="h-3.5 w-3.5" />
                  )}
                  <span>
                    {u.role === "lecturer" ? "Giảng viên" : "Sinh viên"}: {u.full_name.split(" ").slice(-2).join(" ")}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Thanh điều hướng 3 màn hình chính */}
        <div className="border-t border-slate-100 bg-slate-50/70">
          <div className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-4 py-1.5">
            <button
              type="button"
              onClick={() => setActiveTab("chat")}
              className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                activeTab === "chat"
                  ? "bg-white text-[#0B3B68] shadow-2xs ring-1 ring-slate-200"
                  : "text-slate-600 hover:bg-white/60 hover:text-slate-900"
              }`}
            >
              <MessageSquare className="h-4 w-4" />
              1. Trò chuyện Thư ký ảo
            </button>

            <button
              type="button"
              onClick={() => setActiveTab("schedule")}
              className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                activeTab === "schedule"
                  ? "bg-white text-[#0B3B68] shadow-2xs ring-1 ring-slate-200"
                  : "text-slate-600 hover:bg-white/60 hover:text-slate-900"
              }`}
            >
              <CalendarClock className="h-4 w-4" />
              2. Lịch hẹn (HITL) &amp; Email
              {pendingCount > 0 && (
                <span className="ml-0.5 rounded-full bg-amber-500 px-1.5 py-0.5 text-[10px] font-bold text-white">
                  {pendingCount}
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={() => setActiveTab("knowledge")}
              className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                activeTab === "knowledge"
                  ? "bg-white text-[#0B3B68] shadow-2xs ring-1 ring-slate-200"
                  : "text-slate-600 hover:bg-white/60 hover:text-slate-900"
              }`}
            >
              <FileUp className="h-4 w-4" />
              3. Kho tài liệu RAG &amp; Cập nhật Web
            </button>
          </div>
        </div>
      </header>

      {/* Cảnh báo thân thiện nếu chưa bật Backend FastAPI */}
      {!backendOnline && (
        <div className="mx-auto mt-3 w-full max-w-7xl px-4">
          <div className="flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
            <Bot className="h-4 w-4 shrink-0" />
            <span>
              Chưa kết nối được tới máy chủ FastAPI (<code>http://127.0.0.1:8000</code>). Hãy khởi chạy{" "}
              <code>.\venv\Scripts\uvicorn.exe app.main:app --reload --port 8000</code> trong thư mục{" "}
              <code>backend</code> rồi tải lại trang.
            </span>
          </div>
        </div>
      )}

      {/* Nội dung chính theo Tab đang chọn */}
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-4">
        {activeTab === "chat" && (
          <ChatPanel activeUser={activeUser} onActivityChange={refreshSystemStatus} />
        )}
        {activeTab === "schedule" && (
          <ScheduleEmailPanel
            activeUser={activeUser}
            onAppointmentsUpdated={refreshSystemStatus}
          />
        )}
        {activeTab === "knowledge" && (
          <KnowledgePanel
            activeUser={activeUser}
            health={health}
            onKnowledgeChanged={refreshSystemStatus}
          />
        )}
      </main>
    </div>
  );
}
