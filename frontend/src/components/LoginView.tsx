"use client";

import React, { useState } from "react";
import { ArrowRight, Eye, EyeOff, Loader2, Lock, Mail } from "lucide-react";

import { UserAccount, loginApi, saveToken } from "@/lib/api";

interface LoginViewProps {
  onAuthenticated: (user: UserAccount) => void;
}

const DEMO_ACCOUNTS = [
  { label: "Quản trị Khoa", email: "quantrikhoa@ntu.edu.vn", password: "ntu123456" },
  { label: "Giảng viên", email: "khoatv@ntu.edu.vn", password: "ntu123456" },
  { label: "Sinh viên CNTT", email: "an.nv.65cntt@ntu.edu.vn", password: "ntu123456" },
];

export default function LoginView({ onAuthenticated }: LoginViewProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(true);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [showDemoPicker, setShowDemoPicker] = useState(false);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setInfoMsg(null);
    setBusy(true);
    try {
      const res = await loginApi(email.trim(), password);
      saveToken(res.access_token, rememberMe);
      onAuthenticated(res.user);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Đăng nhập không thành công.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-[100dvh] flex-col justify-between overflow-x-hidden bg-[#FAF8F5] text-[#221B1D]">
      {/* Top bar tối giản */}
      <header className="mx-auto flex w-full max-w-5xl items-center justify-between px-5 py-6 sm:px-8 sm:py-8">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#221B1D] shadow-2xs">
            <span className="flex items-center gap-1">
              <span className="h-3.5 w-1 rounded-full bg-[#C85A32]" />
              <span className="h-3.5 w-1 rounded-full bg-[#C85A32]" />
            </span>
          </div>
          <span className="text-lg font-bold tracking-tight text-[#221B1D]">
            thư ký cntt
          </span>
        </div>

        <div className="flex items-center gap-2 text-[11px] font-semibold tracking-[0.16em] text-[#6B6560] uppercase">
          <span className="h-1.5 w-1.5 rounded-full bg-[#C85A32]" />
          <span>KHOA CNTT • NTU</span>
        </div>
      </header>

      {/* Khối form đăng nhập căn giữa chuẩn Mobile / iPad / Laptop */}
      <main className="mx-auto flex w-full max-w-[440px] flex-1 flex-col justify-center px-5 py-6 sm:px-6">
        <div className="mb-8">
          <h1 className="text-3xl font-bold tracking-tight text-[#221B1D] sm:text-4xl">
            Chào mừng trở lại.
          </h1>
          <p className="mt-2 text-sm text-[#6B6560] sm:text-[15px]">
            Đăng nhập bằng tài khoản do Khoa Công nghệ Thông tin cấp.
          </p>
        </div>

        {errorMsg && (
          <div className="mb-4 rounded-xl border border-[#E5B4A8] bg-[#FDF1EE] px-4 py-3 text-xs font-medium text-[#9B2C18]">
            {errorMsg}
          </div>
        )}

        {infoMsg && (
          <div className="mb-4 rounded-xl border border-[#DFD8CE] bg-[#F3EFE9] px-4 py-3 text-xs text-[#4A443F]">
            {infoMsg}
          </div>
        )}

        <form onSubmit={handleLogin} className="space-y-5">
          {/* Email */}
          <div>
            <label
              htmlFor="login-email"
              className="mb-2 block text-[13px] font-semibold text-[#221B1D]"
            >
              Địa chỉ email trường
            </label>
            <div className="relative">
              <Mail className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8C857F]" />
              <input
                id="login-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="ten@ntu.edu.vn hoặc ten.cntt@ntu.edu.vn"
                className="h-12 w-full rounded-xl border border-[#DCD6CE] bg-white pl-10 pr-4 text-sm text-[#221B1D] placeholder:text-[#9A938C] transition focus:border-[#221B1D] focus:outline-none focus:ring-2 focus:ring-[#221B1D]/10"
              />
            </div>
          </div>

          {/* Mật khẩu */}
          <div>
            <label
              htmlFor="login-password"
              className="mb-2 block text-[13px] font-semibold text-[#221B1D]"
            >
              Mật khẩu
            </label>
            <div className="relative">
              <Lock className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8C857F]" />
              <input
                id="login-password"
                type={showPassword ? "text" : "password"}
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Nhập mật khẩu được Khoa cấp"
                className="h-12 w-full rounded-xl border border-[#DCD6CE] bg-white pl-10 pr-12 text-sm text-[#221B1D] placeholder:text-[#9A938C] transition focus:border-[#221B1D] focus:outline-none focus:ring-2 focus:ring-[#221B1D]/10"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                className="absolute right-1 top-1/2 flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-lg text-[#7E7771] transition hover:text-[#221B1D]"
              >
                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          {/* Ghi nhớ đăng nhập & Quên mật khẩu */}
          <div className="flex items-center justify-between gap-2 pt-0.5">
            <label className="inline-flex min-h-[40px] cursor-pointer items-center gap-2.5 text-sm text-[#5E5853] select-none">
              <input
                type="checkbox"
                checked={rememberMe}
                onChange={(e) => setRememberMe(e.target.checked)}
                className="h-4 w-4 rounded border-[#CFC8BE] accent-[#221B1D]"
              />
              <span>Ghi nhớ đăng nhập</span>
            </label>

            <button
              type="button"
              onClick={() =>
                setInfoMsg(
                  "Tài khoản và mật khẩu do Khoa CNTT cấp. Vui lòng liên hệ Văn phòng Khoa CNTT (Phòng B2.04) hoặc email cntt@ntu.edu.vn để được hỗ trợ cấp lại mật khẩu."
                )
              }
              className="min-h-[40px] px-1 text-sm font-medium text-[#B44327] transition hover:underline"
            >
              Quên mật khẩu?
            </button>
          </div>

          {/* Nút Đăng nhập chính */}
          <button
            type="submit"
            disabled={busy}
            className="flex h-12 w-full items-center justify-center gap-2 rounded-xl bg-[#221B1D] px-5 text-sm font-semibold text-white shadow-xs transition hover:bg-[#352C2F] disabled:opacity-60"
          >
            {busy ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <>
                <span>Đăng nhập</span>
                <ArrowRight className="h-4 w-4" />
              </>
            )}
          </button>
        </form>

        {/* Ghi chú kín đáo & tùy chọn điền nhanh kiểm thử */}
        <div className="mt-6 text-center">
          <button
            type="button"
            onClick={() => setShowDemoPicker((v) => !v)}
            className="min-h-[40px] px-2 text-xs text-[#8A837C] transition hover:text-[#221B1D]"
          >
            {showDemoPicker ? "Ẩn tài khoản kiểm thử" : "Chọn nhanh tài khoản kiểm thử"}
          </button>

          {showDemoPicker && (
            <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.email}
                  type="button"
                  onClick={() => {
                    setEmail(acc.email);
                    setPassword(acc.password);
                    setErrorMsg(null);
                  }}
                  className="min-h-[42px] rounded-xl border border-[#E2DDD5] bg-white px-3 py-2 text-xs font-medium text-[#221B1D] transition hover:border-[#221B1D]"
                >
                  {acc.label}
                </button>
              ))}
            </div>
          )}
        </div>
      </main>

      {/* Footer tối giản */}
      <footer className="mx-auto flex w-full max-w-5xl flex-wrap items-center justify-between gap-3 px-5 py-6 text-xs text-[#7E7771] sm:px-8 sm:py-8">
        <span>© Khoa CNTT — Trường Đại học Nha Trang</span>
        <div className="flex items-center gap-5">
          <button
            type="button"
            onClick={() =>
              setInfoMsg(
                "Quy định email truy cập: Giảng viên và Cán bộ Khoa dùng đuôi @ntu.edu.vn; Sinh viên Khoa CNTT dùng đuôi cntt@ntu.edu.vn."
              )
            }
            className="min-h-[36px] transition hover:text-[#221B1D]"
          >
            Quy định truy cập
          </button>
          <button
            type="button"
            onClick={() =>
              setInfoMsg(
                "Văn phòng Khoa CNTT: Phòng B2.04, Tòa nhà Đa năng — ĐH Nha Trang. Giờ làm việc: 07h30–11h30 và 13h30–17h00 (Thứ 2 – Thứ 6)."
              )
            }
            className="min-h-[36px] transition hover:text-[#221B1D]"
          >
            Hỗ trợ học vụ
          </button>
        </div>
      </footer>
    </div>
  );
}
