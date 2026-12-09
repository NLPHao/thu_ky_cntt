"use client";

import React, { useEffect, useState } from "react";
import {
  Calendar,
  CalendarPlus,
  CheckCircle2,
  Clock,
  Download,
  ExternalLink,
  Loader2,
  Mail,
  RefreshCw,
  Send,
  XCircle,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import {
  AppointmentItem,
  EmailInboxItem,
  EmailLogItem,
  OfficeHourItem,
  UserAccount,
  createAppointment,
  fetchAppointments,
  fetchEmails,
  fetchOfficeHours,
  getFullUrl,
  reviewAppointment,
  sendEmailApi,
} from "@/lib/api";

interface ScheduleEmailPanelProps {
  activeUser: UserAccount;
  onAppointmentsUpdated?: () => void;
}

export default function ScheduleEmailPanel({
  activeUser,
  onAppointmentsUpdated,
}: ScheduleEmailPanelProps) {
  const [officeHours, setOfficeHours] = useState<OfficeHourItem[]>([]);
  const [appointments, setAppointments] = useState<AppointmentItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [reviewNotes, setReviewNotes] = useState<Record<number, string>>({});
  const [loadingAppts, setLoadingAppts] = useState(false);

  // Booking form state
  const [lecturerName, setLecturerName] = useState("Nguyễn Đình Hưng");
  const [apptDate, setApptDate] = useState("2026-12-18");
  const [apptTime, setApptTime] = useState("15:00");
  const [apptReason, setApptReason] = useState("");
  const [bookingBusy, setBookingBusy] = useState(false);

  // Email state
  const [inbox, setInbox] = useState<EmailInboxItem[]>([]);
  const [emailLogs, setEmailLogs] = useState<EmailLogItem[]>([]);
  const [mailTo, setMailTo] = useState("hungnd@ntu.edu.vn");
  const [mailSubject, setMailSubject] = useState("");
  const [mailBody, setMailBody] = useState("");
  const [sendingMail, setSendingMail] = useState(false);

  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const loadSchedule = async (filter = statusFilter) => {
    setLoadingAppts(true);
    try {
      const [ohRes, apRes] = await Promise.all([
        fetchOfficeHours(),
        fetchAppointments(filter),
      ]);
      setOfficeHours(ohRes.items);
      setAppointments(apRes.items);
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Không tải được dữ liệu lịch hẹn.",
      });
    } finally {
      setLoadingAppts(false);
    }
  };

  const loadEmails = async () => {
    try {
      const res = await fetchEmails();
      setInbox(res.inbox);
      setEmailLogs(res.logs);
    } catch {
      // ignore if backend offline
    }
  };

  useEffect(() => {
    loadSchedule(statusFilter);
    loadEmails();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter]);

  const handleBook = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!apptReason.trim()) return;
    setBookingBusy(true);
    setFeedback(null);
    try {
      const res = await createAppointment({
        student_name: activeUser.full_name,
        student_id: activeUser.student_id,
        student_email: activeUser.email,
        student_user_id: activeUser.id,
        lecturer_name: lecturerName,
        date: apptDate,
        time_slot: apptTime,
        reason: apptReason.trim(),
      });
      setApptReason("");
      setFeedback({
        type: "ok",
        text:
          res.item.status === "Approved"
            ? `Đã đặt lịch #${res.item.id} — Tự động duyệt (Approved) theo lịch Office Hours!`
            : `Đã gửi yêu cầu lịch #${res.item.id} — Đang chờ Giảng viên duyệt (Pending HITL).`,
      });
      await loadSchedule(statusFilter);
      onAppointmentsUpdated?.();
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Đặt lịch thất bại.",
      });
    } finally {
      setBookingBusy(false);
    }
  };

  const handleReview = async (id: number, decision: "Approved" | "Rejected") => {
    setFeedback(null);
    try {
      await reviewAppointment(id, {
        decision,
        lecturer_note: reviewNotes[id] || (decision === "Approved" ? "Đồng ý gặp đúng giờ." : "Thầy bận khung giờ này, vui lòng chọn giờ khác."),
      });
      setFeedback({
        type: "ok",
        text: `Đã cập nhật lịch hẹn #${id} sang trạng thái ${decision === "Approved" ? "Đã duyệt" : "Từ chối"}.`,
      });
      await loadSchedule(statusFilter);
      onAppointmentsUpdated?.();
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Không thể duyệt lịch hẹn.",
      });
    }
  };

  const handleSendMail = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mailTo.trim() || !mailSubject.trim() || !mailBody.trim()) return;
    setSendingMail(true);
    setFeedback(null);
    try {
      const res = await sendEmailApi({
        recipient: mailTo.trim(),
        subject: mailSubject.trim(),
        body: mailBody.trim(),
      });
      setMailSubject("");
      setMailBody("");
      setFeedback({
        type: "ok",
        text:
          res.item.status === "sent"
            ? `Đã gửi email thành công tới ${res.item.recipient}.`
            : `Đã lưu email vào SQL ở chế độ mô phỏng cục bộ (chưa cấu hình Gmail App Password).`,
      });
      await loadEmails();
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Gửi email thất bại.",
      });
    } finally {
      setSendingMail(false);
    }
  };

  const statusBadge = (status: AppointmentItem["status"]) => {
    if (status === "Approved") {
      return (
        <Badge className="border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-50">
          <CheckCircle2 className="mr-1 h-3 w-3" /> Đã duyệt
        </Badge>
      );
    }
    if (status === "Pending") {
      return (
        <Badge className="border-amber-200 bg-amber-50 text-amber-800 hover:bg-amber-50">
          <Clock className="mr-1 h-3 w-3" /> Chờ duyệt (HITL)
        </Badge>
      );
    }
    return (
      <Badge className="border-red-200 bg-red-50 text-red-700 hover:bg-red-50">
        <XCircle className="mr-1 h-3 w-3" /> Từ chối
      </Badge>
    );
  };

  return (
    <div className="space-y-4">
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

      <Tabs defaultValue="appointments" className="w-full">
        <TabsList className="mb-3">
          <TabsTrigger value="appointments" className="gap-1.5">
            <Calendar className="h-4 w-4" />
            Lịch hẹn &amp; Duyệt HITL ({appointments.length})
          </TabsTrigger>
          <TabsTrigger value="emails" className="gap-1.5">
            <Mail className="h-4 w-4" />
            Quản lý Email ({emailLogs.length})
          </TabsTrigger>
        </TabsList>

        {/* TAB CON 1: LỊCH HẸN & HITL */}
        <TabsContent value="appointments" className="space-y-4">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            {/* Cột trái: Office Hours + Form đặt lịch */}
            <div className="space-y-4 lg:col-span-5">
              <Card className="p-4">
                <h3 className="text-sm font-semibold text-slate-900">
                  Khung giờ tiếp sinh viên cố định (Office Hours)
                </h3>
                <p className="mt-0.5 text-xs text-slate-500">
                  Đặt lịch trong khung giờ này được hệ thống tự động duyệt ngay.
                </p>
                <div className="mt-3 space-y-2">
                  {officeHours.map((slot) => (
                    <div
                      key={slot.id}
                      className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 text-xs"
                    >
                      <div className="flex items-center justify-between font-medium text-slate-800">
                        <span>{slot.lecturer_name}</span>
                        <Badge variant="outline" className="text-[11px]">
                          {slot.day_name} • {slot.start_time}–{slot.end_time}
                        </Badge>
                      </div>
                      <p className="mt-1 text-[11px] text-slate-500">
                        {slot.room} • {slot.lecturer_email}
                      </p>
                    </div>
                  ))}
                </div>
              </Card>

              <Card className="p-4">
                <div className="mb-3 flex items-center gap-2">
                  <CalendarPlus className="h-4 w-4 text-[#0B3B68]" />
                  <h3 className="text-sm font-semibold text-slate-900">Đặt lịch hẹn nhanh</h3>
                </div>
                <form onSubmit={handleBook} className="space-y-3">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-700">
                      Giảng viên
                    </label>
                    <Input
                      value={lecturerName}
                      onChange={(e) => setLecturerName(e.target.value)}
                      placeholder="VD: Nguyễn Đình Hưng"
                      className="text-sm"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className="mb-1 block text-xs font-medium text-slate-700">
                        Ngày hẹn
                      </label>
                      <Input
                        type="date"
                        value={apptDate}
                        onChange={(e) => setApptDate(e.target.value)}
                        className="text-sm"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-medium text-slate-700">
                        Giờ hẹn
                      </label>
                      <Input
                        type="time"
                        value={apptTime}
                        onChange={(e) => setApptTime(e.target.value)}
                        className="text-sm"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-700">
                      Lý do cuộc hẹn
                    </label>
                    <Textarea
                      value={apptReason}
                      onChange={(e) => setApptReason(e.target.value)}
                      placeholder="VD: Xin ý kiến về báo cáo Thực tập chuyên ngành K65..."
                      className="min-h-[72px] text-sm"
                    />
                  </div>
                  <Button
                    type="submit"
                    disabled={bookingBusy || !apptReason.trim()}
                    className="w-full bg-[#0B3B68] hover:bg-[#092E52]"
                  >
                    {bookingBusy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}
                    Gửi yêu cầu đặt lịch
                  </Button>
                </form>
              </Card>
            </div>

            {/* Cột phải: Danh sách lịch hẹn + Duyệt HITL cho Giảng viên */}
            <Card className="p-4 lg:col-span-7">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">
                    Danh sách lịch hẹn (SQL Server)
                  </h3>
                  <p className="text-xs text-slate-500">
                    {activeUser.role === "lecturer"
                      ? "Bạn đang ở vai trò Giảng viên — có thể bấm Phê duyệt hoặc Từ chối lịch Pending."
                      : "Chuyển sang vai trò Giảng viên ở góc trên phải để duyệt các lịch đang Pending."}
                  </p>
                </div>
                <div className="flex items-center gap-1.5">
                  {(["ALL", "Pending", "Approved", "Rejected"] as const).map((st) => (
                    <button
                      key={st}
                      type="button"
                      onClick={() => setStatusFilter(st)}
                      className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                        statusFilter === st
                          ? "bg-[#0B3B68] text-white"
                          : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                      }`}
                    >
                      {st === "ALL" ? "Tất cả" : st}
                    </button>
                  ))}
                  <Button
                    size="icon"
                    variant="outline"
                    onClick={() => loadSchedule(statusFilter)}
                    title="Tải lại"
                    className="h-7 w-7"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${loadingAppts ? "animate-spin" : ""}`} />
                  </Button>
                </div>
              </div>

              <div className="space-y-3">
                {appointments.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-xs text-slate-500">
                    Chưa có lịch hẹn nào theo bộ lọc hiện tại.
                  </div>
                ) : (
                  appointments.map((appt) => (
                    <div
                      key={appt.id}
                      className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-2xs"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="text-xs font-semibold text-[#0B3B68]">#{appt.id}</span>
                            <span className="text-sm font-semibold text-slate-900">
                              {appt.student_name}
                            </span>
                            {appt.student_id && (
                              <span className="text-xs text-slate-500">({appt.student_id})</span>
                            )}
                          </div>
                          <p className="mt-1 text-xs text-slate-600">
                            Gặp <strong>{appt.lecturer_name}</strong> •{" "}
                            <strong>
                              {appt.date} lúc {appt.time_slot}
                            </strong>
                          </p>
                          <p className="mt-1 text-xs text-slate-700">Lý do: {appt.reason}</p>
                          {appt.lecturer_note && (
                            <p className="mt-1 text-xs italic text-slate-500">
                              Ghi chú: {appt.lecturer_note}
                            </p>
                          )}
                        </div>
                        {statusBadge(appt.status)}
                      </div>

                      {/* Nút đồng bộ Google Calendar cho lịch Approved */}
                      {appt.status === "Approved" && (
                        <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-2.5">
                          <a
                            href={appt.google_calendar_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1.5 rounded-lg border border-sky-200 bg-sky-50 px-2.5 py-1 text-xs font-medium text-sky-800 hover:bg-sky-100"
                          >
                            <ExternalLink className="h-3.5 w-3.5" />
                            Thêm vào Google Calendar
                          </a>
                          <a
                            href={getFullUrl(appt.ics_url)}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                          >
                            <Download className="h-3.5 w-3.5" />
                            Tải file lịch .ics
                          </a>
                        </div>
                      )}

                      {/* Khu vực Human-in-the-Loop duyệt lịch cho Giảng viên */}
                      {appt.status === "Pending" && activeUser.role === "lecturer" && (
                        <div className="mt-3 space-y-2 border-t border-amber-100 bg-amber-50/50 p-2.5 rounded-lg">
                          <Input
                            value={reviewNotes[appt.id] || ""}
                            onChange={(e) =>
                              setReviewNotes((prev) => ({ ...prev, [appt.id]: e.target.value }))
                            }
                            placeholder="Ghi chú phản hồi của Giảng viên (tùy chọn)..."
                            className="bg-white text-xs"
                          />
                          <div className="flex gap-2">
                            <Button
                              size="sm"
                              onClick={() => handleReview(appt.id, "Approved")}
                              className="bg-emerald-600 text-xs hover:bg-emerald-700"
                            >
                              <CheckCircle2 className="mr-1 h-3.5 w-3.5" />
                              Phê duyệt lịch
                            </Button>
                            <Button
                              size="sm"
                              variant="destructive"
                              onClick={() => handleReview(appt.id, "Rejected")}
                              className="text-xs"
                            >
                              <XCircle className="mr-1 h-3.5 w-3.5" />
                              Từ chối
                            </Button>
                          </div>
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>
            </Card>
          </div>
        </TabsContent>

        {/* TAB CON 2: EMAIL */}
        <TabsContent value="emails">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <Card className="p-4 lg:col-span-5">
              <h3 className="mb-3 text-sm font-semibold text-slate-900">Soạn &amp; Gửi Email</h3>
              <form onSubmit={handleSendMail} className="space-y-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Người nhận</label>
                  <Input
                    type="email"
                    value={mailTo}
                    onChange={(e) => setMailTo(e.target.value)}
                    placeholder="hungnd@ntu.edu.vn"
                    className="text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Tiêu đề</label>
                  <Input
                    value={mailSubject}
                    onChange={(e) => setMailSubject(e.target.value)}
                    placeholder="Báo cáo tiến độ Thực tập chuyên ngành tuần 3"
                    className="text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Nội dung</label>
                  <Textarea
                    value={mailBody}
                    onChange={(e) => setMailBody(e.target.value)}
                    placeholder="Kính gửi thầy/cô..."
                    className="min-h-[120px] text-sm"
                  />
                </div>
                <Button
                  type="submit"
                  disabled={sendingMail || !mailSubject.trim() || !mailBody.trim()}
                  className="w-full bg-[#0B3B68] hover:bg-[#092E52]"
                >
                  {sendingMail ? (
                    <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
                  ) : (
                    <Send className="mr-1.5 h-4 w-4" />
                  )}
                  Gửi Email
                </Button>
              </form>
            </Card>

            <Card className="p-4 lg:col-span-7">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-900">
                  Hộp thư &amp; Nhật ký Email (SQL Server)
                </h3>
                <Button size="sm" variant="outline" onClick={loadEmails} className="h-7 text-xs">
                  <RefreshCw className="mr-1 h-3 w-3" /> Làm mới
                </Button>
              </div>
              <div className="space-y-2.5">
                {inbox.map((item, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900">{item.subject}</span>
                      <Badge variant="outline" className="text-[10px]">
                        {item.source}
                      </Badge>
                    </div>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      Từ: {item.from} {item.to ? `→ ${item.to}` : ""}
                    </p>
                    <p className="mt-1.5 text-slate-700">{item.snippet}</p>
                  </div>
                ))}
              </div>
            </Card>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
