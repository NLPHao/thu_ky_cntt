"use client";

import React, { useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Lock,
  Mail,
  RefreshCw,
} from "lucide-react";

import {
  UserAccount,
  forgotPasswordApi,
  loginApi,
  resetPasswordApi,
  saveToken,
} from "@/lib/api";

interface LoginViewProps {
  onAuthenticated: (user: UserAccount) => void;
}

type AuthMode = "login" | "forgot_request" | "forgot_verify";

const DEMO_ACCOUNTS = [
  { label: "Quản trị Khoa", email: "quantrikhoa@ntu.edu.vn", password: "ntu123456" },
  { label: "Giảng viên (Test Mail)", email: "haontt6262@gmail.com", password: "ntu123456" },
  { label: "Sinh viên CNTT", email: "an.nv.65cntt@ntu.edu.vn", password: "ntu123456" },
];

export default function LoginView({ onAuthenticated }: LoginViewProps) {
  const [mode, setMode] = useState<AuthMode>("login");

  // Trạng thái form Đăng nhập
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(true);
  const [showDemoPicker, setShowDemoPicker] = useState(false);

  // Trạng thái form Quên mật khẩu (2 bước: Gửi mã qua email -> Nhập mã & mật khẩu mới)
  const [resetEmail, setResetEmail] = useState("");
  const [resetCode, setResetCode] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);

  const [busy, setBusy] = useState(false);
  const [resending, setResending] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const clearAlerts = () => {
    setErrorMsg(null);
    setInfoMsg(null);
    setSuccessMsg(null);
  };

  const openForgotFlow = () => {
    clearAlerts();
    setResetEmail(email.trim());
    setResetCode("");
    setNewPassword("");
    setConfirmNewPassword("");
    setMode("forgot_request");
  };

  const backToLogin = () => {
    clearAlerts();
    setMode("login");
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    clearAlerts();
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

  const handleRequestResetCode = async (e: React.FormEvent) => {
    e.preventDefault();
    clearAlerts();
    const targetEmail = resetEmail.trim();
    if (!targetEmail) {
      setErrorMsg("Vui lòng nhập địa chỉ email trường của bạn.");
      return;
    }
    setBusy(true);
    try {
      const res = await forgotPasswordApi(targetEmail);
      setResetEmail(res.email);
      setSuccessMsg(res.message);
      setMode("forgot_verify");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Không thể gửi mã xác nhận lúc này.");
    } finally {
      setBusy(false);
    }
  };

  const handleResendCode = async () => {
    clearAlerts();
    setResending(true);
    try {
      const res = await forgotPasswordApi(resetEmail.trim());
      setSuccessMsg(res.message);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Không thể gửi lại mã xác nhận.");
    } finally {
      setResending(false);
    }
  };

  const handleConfirmResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    clearAlerts();

    const cleanCode = resetCode.replace(/\s+/g, "");
    if (!/^\d{6}$/.test(cleanCode)) {
      setErrorMsg("Mã xác nhận phải gồm đúng 6 chữ số.");
      return;
    }
    if (newPassword.trim().length < 6) {
      setErrorMsg("Mật khẩu mới phải có ít nhất 6 ký tự.");
      return;
    }
    if (newPassword !== confirmNewPassword) {
      setErrorMsg("Mật khẩu xác nhận không khớp. Vui lòng kiểm tra lại.");
      return;
    }

    setBusy(true);
    try {
      const res = await resetPasswordApi({
        email: resetEmail.trim(),
        code: cleanCode,
        new_password: newPassword,
      });
      setEmail(res.email);
      setPassword("");
      setResetCode("");
      setNewPassword("");
      setConfirmNewPassword("");
      setMode("login");
      setSuccessMsg(res.message);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Không thể đặt lại mật khẩu.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-[100dvh] flex-col justify-between overflow-x-hidden bg-[#FAF8F5] text-[#221B1D]">
      {/* Top bar tối giản */}
      <header className="mx-auto flex w-full max-w-5xl items-center justify-between px-5 py-6 sm:px-8 sm:py-8">
        <div className="flex items-center gap-2.5">
          <img
            src="/logo.png"
            alt="Logo Thư ký ảo Khoa CNTT"
            className="h-10 w-10 object-contain"
          />
          <span className="text-lg font-bold tracking-tight text-[#221B1D]">
            thư ký cntt
          </span>
        </div>

        <div className="flex items-center gap-2 text-[11px] font-semibold tracking-[0.16em] text-[#6B6560] uppercase">
          <span className="h-1.5 w-1.5 rounded-full bg-[#C85A32]" />
          <span>KHOA CNTT • NTU</span>
        </div>
      </header>

      {/* Khối form căn giữa chuẩn Mobile / iPad / Laptop */}
      <main className="mx-auto flex w-full max-w-[440px] flex-1 flex-col justify-center px-5 py-6 sm:px-6">
        {mode === "login" && (
          <>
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

            {successMsg && (
              <div className="mb-4 flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                <span>{successMsg}</span>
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
                  onClick={openForgotFlow}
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
          </>
        )}

        {mode === "forgot_request" && (
          <>
            <div className="mb-7">
              <button
                type="button"
                onClick={backToLogin}
                className="mb-4 inline-flex min-h-[36px] items-center gap-1.5 text-xs font-medium text-[#6B6560] transition hover:text-[#221B1D]"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                Quay lại đăng nhập
              </button>
              <h1 className="text-3xl font-bold tracking-tight text-[#221B1D] sm:text-4xl">
                Quên mật khẩu.
              </h1>
              <p className="mt-2 text-sm text-[#6B6560] sm:text-[15px]">
                Nhập địa chỉ email trường của bạn. Hệ thống sẽ gửi mã xác nhận 6 chữ số về hộp thư để bạn đặt lại mật khẩu mới.
              </p>
            </div>

            {errorMsg && (
              <div className="mb-4 rounded-xl border border-[#E5B4A8] bg-[#FDF1EE] px-4 py-3 text-xs font-medium text-[#9B2C18]">
                {errorMsg}
              </div>
            )}

            <form onSubmit={handleRequestResetCode} className="space-y-5">
              <div>
                <label
                  htmlFor="reset-email"
                  className="mb-2 block text-[13px] font-semibold text-[#221B1D]"
                >
                  Địa chỉ email trường
                </label>
                <div className="relative">
                  <Mail className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8C857F]" />
                  <input
                    id="reset-email"
                    type="email"
                    required
                    autoComplete="email"
                    value={resetEmail}
                    onChange={(e) => setResetEmail(e.target.value)}
                    placeholder="ten.cntt@ntu.edu.vn hoặc ten@ntu.edu.vn"
                    className="h-12 w-full rounded-xl border border-[#DCD6CE] bg-white pl-10 pr-4 text-sm text-[#221B1D] placeholder:text-[#9A938C] transition focus:border-[#221B1D] focus:outline-none focus:ring-2 focus:ring-[#221B1D]/10"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={busy}
                className="flex h-12 w-full items-center justify-center gap-2 rounded-xl bg-[#221B1D] px-5 text-sm font-semibold text-white shadow-xs transition hover:bg-[#352C2F] disabled:opacity-60"
              >
                {busy ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    <span>Đang gửi mã xác nhận...</span>
                  </>
                ) : (
                  <>
                    <span>Gửi mã xác nhận qua email</span>
                    <ArrowRight className="h-4 w-4" />
                  </>
                )}
              </button>
            </form>
          </>
        )}

        {mode === "forgot_verify" && (
          <>
            <div className="mb-6">
              <button
                type="button"
                onClick={backToLogin}
                className="mb-4 inline-flex min-h-[36px] items-center gap-1.5 text-xs font-medium text-[#6B6560] transition hover:text-[#221B1D]"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                Quay lại đăng nhập
              </button>
              <h1 className="text-3xl font-bold tracking-tight text-[#221B1D] sm:text-4xl">
                Đặt lại mật khẩu.
              </h1>
              <p className="mt-2 text-sm text-[#6B6560]">
                Nhập mã xác nhận đã gửi tới{" "}
                <span className="font-semibold text-[#221B1D]">{resetEmail}</span> và tạo mật khẩu mới.
              </p>
            </div>

            {errorMsg && (
              <div className="mb-4 rounded-xl border border-[#E5B4A8] bg-[#FDF1EE] px-4 py-3 text-xs font-medium text-[#9B2C18]">
                {errorMsg}
              </div>
            )}

            {successMsg && (
              <div className="mb-4 flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                <span>{successMsg}</span>
              </div>
            )}

            <form onSubmit={handleConfirmResetPassword} className="space-y-4">
              {/* Mã xác nhận 6 chữ số */}
              <div>
                <label
                  htmlFor="reset-code"
                  className="mb-2 block text-[13px] font-semibold text-[#221B1D]"
                >
                  Mã xác nhận (6 chữ số)
                </label>
                <div className="relative">
                  <KeyRound className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8C857F]" />
                  <input
                    id="reset-code"
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    required
                    value={resetCode}
                    onChange={(e) => setResetCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                    placeholder="Nhập 6 chữ số từ email"
                    className="h-12 w-full rounded-xl border border-[#DCD6CE] bg-white pl-10 pr-4 text-base font-semibold tracking-[0.25em] text-[#221B1D] placeholder:text-sm placeholder:font-normal placeholder:tracking-normal placeholder:text-[#9A938C] transition focus:border-[#221B1D] focus:outline-none focus:ring-2 focus:ring-[#221B1D]/10"
                  />
                </div>
              </div>

              {/* Mật khẩu mới */}
              <div>
                <label
                  htmlFor="reset-new-password"
                  className="mb-2 block text-[13px] font-semibold text-[#221B1D]"
                >
                  Mật khẩu mới
                </label>
                <div className="relative">
                  <Lock className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8C857F]" />
                  <input
                    id="reset-new-password"
                    type={showNewPassword ? "text" : "password"}
                    required
                    minLength={6}
                    autoComplete="new-password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Tối thiểu 6 ký tự"
                    className="h-12 w-full rounded-xl border border-[#DCD6CE] bg-white pl-10 pr-12 text-sm text-[#221B1D] placeholder:text-[#9A938C] transition focus:border-[#221B1D] focus:outline-none focus:ring-2 focus:ring-[#221B1D]/10"
                  />
                  <button
                    type="button"
                    onClick={() => setShowNewPassword((prev) => !prev)}
                    aria-label={showNewPassword ? "Ẩn mật khẩu mới" : "Hiện mật khẩu mới"}
                    className="absolute right-1 top-1/2 flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-lg text-[#7E7771] transition hover:text-[#221B1D]"
                  >
                    {showNewPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>

              {/* Xác nhận mật khẩu mới */}
              <div>
                <label
                  htmlFor="reset-confirm-password"
                  className="mb-2 block text-[13px] font-semibold text-[#221B1D]"
                >
                  Nhập lại mật khẩu mới
                </label>
                <div className="relative">
                  <Lock className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8C857F]" />
                  <input
                    id="reset-confirm-password"
                    type={showConfirmPassword ? "text" : "password"}
                    required
                    minLength={6}
                    autoComplete="new-password"
                    value={confirmNewPassword}
                    onChange={(e) => setConfirmNewPassword(e.target.value)}
                    placeholder="Nhập lại mật khẩu mới để xác nhận"
                    className="h-12 w-full rounded-xl border border-[#DCD6CE] bg-white pl-10 pr-12 text-sm text-[#221B1D] placeholder:text-[#9A938C] transition focus:border-[#221B1D] focus:outline-none focus:ring-2 focus:ring-[#221B1D]/10"
                  />
                  <button
                    type="button"
                    onClick={() => setShowConfirmPassword((prev) => !prev)}
                    aria-label={showConfirmPassword ? "Ẩn xác nhận mật khẩu" : "Hiện xác nhận mật khẩu"}
                    className="absolute right-1 top-1/2 flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-lg text-[#7E7771] transition hover:text-[#221B1D]"
                  >
                    {showConfirmPassword ? (
                      <EyeOff className="h-4 w-4" />
                    ) : (
                      <Eye className="h-4 w-4" />
                    )}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={busy}
                className="flex h-12 w-full items-center justify-center gap-2 rounded-xl bg-[#221B1D] px-5 text-sm font-semibold text-white shadow-xs transition hover:bg-[#352C2F] disabled:opacity-60"
              >
                {busy ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <>
                    <span>Xác nhận đổi mật khẩu</span>
                    <ArrowRight className="h-4 w-4" />
                  </>
                )}
              </button>

              <div className="flex items-center justify-between pt-1 text-xs">
                <button
                  type="button"
                  onClick={() => {
                    clearAlerts();
                    setMode("forgot_request");
                  }}
                  className="min-h-[38px] text-[#6B6560] transition hover:text-[#221B1D]"
                >
                  Đổi email khác
                </button>
                <button
                  type="button"
                  disabled={resending}
                  onClick={handleResendCode}
                  className="inline-flex min-h-[38px] items-center gap-1.5 font-medium text-[#B44327] transition hover:underline disabled:opacity-60"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${resending ? "animate-spin" : ""}`} />
                  {resending ? "Đang gửi lại..." : "Gửi lại mã"}
                </button>
              </div>
            </form>
          </>
        )}
      </main>

      {/* Footer tối giản */}
      <footer className="mx-auto flex w-full max-w-5xl flex-wrap items-center justify-between gap-3 px-5 py-6 text-xs text-[#7E7771] sm:px-8 sm:py-8">
        <span>© Khoa CNTT — Trường Đại học Nha Trang</span>
        <div className="flex items-center gap-5">
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setErrorMsg(null);
              setSuccessMsg(null);
              setInfoMsg(
                "Quy định email truy cập: Giảng viên và Cán bộ Khoa dùng đuôi @ntu.edu.vn; Sinh viên Khoa CNTT dùng đuôi cntt@ntu.edu.vn."
              );
            }}
            className="min-h-[36px] transition hover:text-[#221B1D]"
          >
            Quy định truy cập
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setErrorMsg(null);
              setSuccessMsg(null);
              setInfoMsg(
                "Văn phòng Khoa CNTT: Phòng NDN.701, Tầng 7 Nhà Đa năng (gồm các phòng NDN.701 – NDN.714) — ĐH Nha Trang. Giờ làm việc: 07h30–11h30 và 13h30–17h00 (Thứ 2 – Thứ 6)."
              );
            }}
            className="min-h-[36px] transition hover:text-[#221B1D]"
          >
            Hỗ trợ học vụ
          </button>
        </div>
      </footer>
    </div>
  );
}
