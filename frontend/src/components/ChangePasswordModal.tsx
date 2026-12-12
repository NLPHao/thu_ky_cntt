"use client";

import React, { useState } from "react";
import { CheckCircle2, Eye, EyeOff, KeyRound, Loader2, Lock, X } from "lucide-react";

import { UserAccount, changePasswordApi } from "@/lib/api";

interface ChangePasswordModalProps {
  open: boolean;
  user: UserAccount;
  onClose: () => void;
}

export default function ChangePasswordModal({ open, user, onClose }: ChangePasswordModalProps) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);

  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  if (!open) return null;

  const resetFormAndClose = () => {
    setCurrentPassword("");
    setNewPassword("");
    setConfirmPassword("");
    setShowCurrent(false);
    setShowNew(false);
    setShowConfirm(false);
    setErrorMsg(null);
    setSuccessMsg(null);
    onClose();
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSuccessMsg(null);

    if (newPassword.trim().length < 6) {
      setErrorMsg("Mật khẩu mới phải có ít nhất 6 ký tự.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setErrorMsg("Mật khẩu nhập lại không khớp. Vui lòng kiểm tra lại.");
      return;
    }
    if (currentPassword === newPassword) {
      setErrorMsg("Mật khẩu mới phải khác mật khẩu hiện tại.");
      return;
    }

    setBusy(true);
    try {
      const res = await changePasswordApi({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setSuccessMsg(res.message || "Đổi mật khẩu thành công.");
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Đổi mật khẩu không thành công.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#221B1D]/45 p-4 backdrop-blur-[2px]"
      onClick={resetFormAndClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="change-password-title"
        onClick={(e) => e.stopPropagation()}
        className="max-h-[90dvh] w-full max-w-md overflow-y-auto rounded-2xl border border-[#E6E0D8] bg-[#FAF8F5] p-5 text-[#221B1D] shadow-xl sm:p-6"
      >
        <div className="mb-4 flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#FAF0EA] text-[#C85A32]">
              <KeyRound className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <h2 id="change-password-title" className="text-base font-bold text-[#221B1D]">
                Đổi mật khẩu
              </h2>
              <p className="truncate text-xs text-[#6B6560]">{user.email}</p>
            </div>
          </div>

          <button
            type="button"
            onClick={resetFormAndClose}
            aria-label="Đóng"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-[#7E7771] transition hover:bg-[#EFEAE2] hover:text-[#221B1D]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {errorMsg && (
          <div className="mb-4 rounded-xl border border-[#E5B4A8] bg-[#FDF1EE] px-3.5 py-2.5 text-xs font-medium text-[#9B2C18]">
            {errorMsg}
          </div>
        )}

        {successMsg && (
          <div className="mb-4 flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800">
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
            <span>{successMsg}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label
              htmlFor="cp-current"
              className="mb-1.5 block text-xs font-semibold text-[#221B1D]"
            >
              Mật khẩu hiện tại
            </label>
            <div className="relative">
              <Lock className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8C857F]" />
              <input
                id="cp-current"
                type={showCurrent ? "text" : "password"}
                required
                autoComplete="current-password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                placeholder="Nhập mật khẩu đang sử dụng"
                className="h-11 w-full rounded-xl border border-[#DCD6CE] bg-white pl-10 pr-11 text-sm text-[#221B1D] placeholder:text-[#9A938C] transition focus:border-[#221B1D] focus:outline-none focus:ring-2 focus:ring-[#221B1D]/10"
              />
              <button
                type="button"
                onClick={() => setShowCurrent((v) => !v)}
                aria-label={showCurrent ? "Ẩn mật khẩu hiện tại" : "Hiện mật khẩu hiện tại"}
                className="absolute right-1 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-lg text-[#7E7771] transition hover:text-[#221B1D]"
              >
                {showCurrent ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          <div>
            <label htmlFor="cp-new" className="mb-1.5 block text-xs font-semibold text-[#221B1D]">
              Mật khẩu mới
            </label>
            <div className="relative">
              <Lock className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8C857F]" />
              <input
                id="cp-new"
                type={showNew ? "text" : "password"}
                required
                minLength={6}
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Tối thiểu 6 ký tự"
                className="h-11 w-full rounded-xl border border-[#DCD6CE] bg-white pl-10 pr-11 text-sm text-[#221B1D] placeholder:text-[#9A938C] transition focus:border-[#221B1D] focus:outline-none focus:ring-2 focus:ring-[#221B1D]/10"
              />
              <button
                type="button"
                onClick={() => setShowNew((v) => !v)}
                aria-label={showNew ? "Ẩn mật khẩu mới" : "Hiện mật khẩu mới"}
                className="absolute right-1 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-lg text-[#7E7771] transition hover:text-[#221B1D]"
              >
                {showNew ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          <div>
            <label
              htmlFor="cp-confirm"
              className="mb-1.5 block text-xs font-semibold text-[#221B1D]"
            >
              Nhập lại mật khẩu mới
            </label>
            <div className="relative">
              <Lock className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8C857F]" />
              <input
                id="cp-confirm"
                type={showConfirm ? "text" : "password"}
                required
                minLength={6}
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Nhập lại mật khẩu mới để xác nhận"
                className="h-11 w-full rounded-xl border border-[#DCD6CE] bg-white pl-10 pr-11 text-sm text-[#221B1D] placeholder:text-[#9A938C] transition focus:border-[#221B1D] focus:outline-none focus:ring-2 focus:ring-[#221B1D]/10"
              />
              <button
                type="button"
                onClick={() => setShowConfirm((v) => !v)}
                aria-label={showConfirm ? "Ẩn xác nhận mật khẩu" : "Hiện xác nhận mật khẩu"}
                className="absolute right-1 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-lg text-[#7E7771] transition hover:text-[#221B1D]"
              >
                {showConfirm ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          <div className="flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end">
            <button
              type="button"
              onClick={resetFormAndClose}
              className="h-11 rounded-xl border border-[#DCD6CE] bg-white px-4 text-xs font-semibold text-[#5E5853] transition hover:bg-[#F3EFE9] sm:min-w-[96px]"
            >
              Đóng
            </button>
            <button
              type="submit"
              disabled={busy}
              className="flex h-11 items-center justify-center gap-2 rounded-xl bg-[#221B1D] px-5 text-xs font-semibold text-white transition hover:bg-[#352C2F] disabled:opacity-60"
            >
              {busy && <Loader2 className="h-4 w-4 animate-spin" />}
              Lưu mật khẩu mới
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
