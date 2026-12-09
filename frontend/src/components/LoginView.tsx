"use client";

import React, { useState } from "react";
import { GraduationCap, KeyRound, Loader2, Lock, Mail, ShieldCheck, UserCheck, UserPlus } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { UserAccount, loginApi, registerStudentApi, saveToken } from "@/lib/api";

interface LoginViewProps {
  onAuthenticated: (user: UserAccount) => void;
}

const DEMO_ACCOUNTS = [
  {
    label: "Quản trị Khoa (3 Tab)",
    email: "quantrikhoa@ntu.edu.vn",
    password: "ntu123456",
  },
  {
    label: "Giảng viên (Tab 1 & 2)",
    email: "khoatv@ntu.edu.vn",
    password: "ntu123456",
  },
  {
    label: "Sinh viên CNTT (Trò chuyện & Lịch hẹn)",
    email: "an.nv.65cntt@ntu.edu.vn",
    password: "ntu123456",
  },
];

export default function LoginView({ onAuthenticated }: LoginViewProps) {
  const [loginEmail, setLoginEmail] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [regName, setRegName] = useState("");
  const [regStudentId, setRegStudentId] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setBusy(true);
    try {
      const res = await loginApi(loginEmail.trim(), loginPassword);
      saveToken(res.access_token);
      onAuthenticated(res.user);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Đăng nhập không thành công.");
    } finally {
      setBusy(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setBusy(true);
    try {
      const res = await registerStudentApi({
        full_name: regName.trim(),
        student_id: regStudentId.trim(),
        email: regEmail.trim(),
        password: regPassword,
      });
      saveToken(res.access_token);
      onAuthenticated(res.user);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Đăng ký tài khoản không thành công.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-[#F3F7FB] via-white to-[#EAF1F8] p-4">
      <div className="w-full max-w-md space-y-5">
        {/* Biểu trưng Khoa CNTT ĐH Nha Trang */}
        <div className="text-center">
          <div className="mx-auto mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-[#0B3B68] text-white shadow-sm">
            <GraduationCap className="h-8 w-8" />
          </div>
          <h1 className="text-xl font-bold text-[#0B3B68]">
            Thư ký ảo Khoa Công nghệ Thông tin
          </h1>
          <p className="mt-1 text-xs text-slate-500">
            Trường Đại học Nha Trang • Cổng hỗ trợ học vụ nội bộ
          </p>
        </div>

        <Card className="p-5 shadow-sm">
          <Tabs defaultValue="login" className="w-full" onValueChange={() => setErrorMsg(null)}>
            <TabsList className="mb-4 grid w-full grid-cols-2">
              <TabsTrigger value="login" className="gap-1.5 text-xs">
                <Lock className="h-3.5 w-3.5" /> Đăng nhập
              </TabsTrigger>
              <TabsTrigger value="register" className="gap-1.5 text-xs">
                <UserPlus className="h-3.5 w-3.5" /> Đăng ký Sinh viên
              </TabsTrigger>
            </TabsList>

            {errorMsg && (
              <div className="mb-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                {errorMsg}
              </div>
            )}

            <TabsContent value="login">
              <form onSubmit={handleLogin} className="space-y-3.5">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">
                    Email Trường Đại học Nha Trang
                  </label>
                  <div className="relative">
                    <Mail className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                    <Input
                      type="email"
                      required
                      value={loginEmail}
                      onChange={(e) => setLoginEmail(e.target.value)}
                      placeholder="ten@ntu.edu.vn hoặc ten.65cntt@ntu.edu.vn"
                      className="pl-9 text-sm"
                    />
                  </div>
                </div>

                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Mật khẩu</label>
                  <div className="relative">
                    <KeyRound className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                    <Input
                      type="password"
                      required
                      value={loginPassword}
                      onChange={(e) => setLoginPassword(e.target.value)}
                      placeholder="Nhập mật khẩu"
                      className="pl-9 text-sm"
                    />
                  </div>
                </div>

                <Button
                  type="submit"
                  disabled={busy}
                  className="w-full bg-[#0B3B68] hover:bg-[#092E52]"
                >
                  {busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}
                  Đăng nhập hệ thống
                </Button>
              </form>

              {/* Quy định đuôi email */}
              <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3 text-[11px] leading-relaxed text-slate-600">
                <p className="font-semibold text-slate-700">Quy định tài khoản truy cập:</p>
                <p>• Giảng viên &amp; Cán bộ Khoa: email đuôi <strong>@ntu.edu.vn</strong></p>
                <p>• Sinh viên Khoa CNTT: email đuôi <strong>cntt@ntu.edu.vn</strong></p>
              </div>

              {/* Nút điền nhanh phục vụ kiểm thử 3 vai trò */}
              <div className="mt-3 space-y-1.5">
                <p className="text-[11px] font-medium text-slate-500">Điền nhanh tài khoản mẫu:</p>
                <div className="grid grid-cols-1 gap-1.5">
                  {DEMO_ACCOUNTS.map((acc) => (
                    <button
                      key={acc.email}
                      type="button"
                      onClick={() => {
                        setLoginEmail(acc.email);
                        setLoginPassword(acc.password);
                        setErrorMsg(null);
                      }}
                      className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-left text-xs transition hover:border-[#0B3B68]/40 hover:bg-[#0B3B68]/5"
                    >
                      <span className="inline-flex items-center gap-1.5 font-medium text-slate-800">
                        {acc.email.includes("cntt@") ? (
                          <UserCheck className="h-3.5 w-3.5 text-sky-700" />
                        ) : (
                          <ShieldCheck className="h-3.5 w-3.5 text-[#0B3B68]" />
                        )}
                        {acc.label}
                      </span>
                      <span className="text-[11px] text-slate-500">{acc.email}</span>
                    </button>
                  ))}
                </div>
              </div>
            </TabsContent>

            <TabsContent value="register">
              <form onSubmit={handleRegister} className="space-y-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Họ và tên</label>
                  <Input
                    required
                    value={regName}
                    onChange={(e) => setRegName(e.target.value)}
                    placeholder="Nguyễn Văn An"
                    className="text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">
                    Mã số sinh viên
                  </label>
                  <Input
                    value={regStudentId}
                    onChange={(e) => setRegStudentId(e.target.value)}
                    placeholder="6513xxxx"
                    className="text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">
                    Email sinh viên Khoa CNTT (bắt buộc đuôi cntt@ntu.edu.vn)
                  </label>
                  <Input
                    type="email"
                    required
                    value={regEmail}
                    onChange={(e) => setRegEmail(e.target.value)}
                    placeholder="ten.65cntt@ntu.edu.vn"
                    className="text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">
                    Mật khẩu (tối thiểu 6 ký tự)
                  </label>
                  <Input
                    type="password"
                    required
                    minLength={6}
                    value={regPassword}
                    onChange={(e) => setRegPassword(e.target.value)}
                    placeholder="Nhập mật khẩu"
                    className="text-sm"
                  />
                </div>
                <Button
                  type="submit"
                  disabled={busy}
                  className="w-full bg-[#0B3B68] hover:bg-[#092E52]"
                >
                  {busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}
                  Tạo tài khoản Sinh viên CNTT
                </Button>
              </form>
            </TabsContent>
          </Tabs>
        </Card>
      </div>
    </div>
  );
}
