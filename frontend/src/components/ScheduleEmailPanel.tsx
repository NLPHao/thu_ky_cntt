"use client";

import React, { useEffect, useState } from "react";
import {
  Bell,
  Calendar,
  CalendarPlus,
  CheckCircle2,
  ChevronDown,
  Clock,
  Download,
  ExternalLink,
  Loader2,
  Mail,
  RefreshCw,
  Send,
  Sparkles,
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
  LecturerItem,
  OfficeHourItem,
  SuggestedSlotItem,
  TeachingSlotItem,
  UserAccount,
  createAppointment,
  fetchAppointments,
  fetchEmails,
  fetchLecturerAvailability,
  fetchLecturers,
  fetchOfficeHours,
  getAuthorizedDownloadUrl,
  polishAppointmentReasonApi,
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
  const isStudent = activeUser.role === "student";
  const canAccessEmail = activeUser.role === "admin";

  const [lecturers, setLecturers] = useState<LecturerItem[]>([]);
  const [officeHours, setOfficeHours] = useState<OfficeHourItem[]>([]);
  const [appointments, setAppointments] = useState<AppointmentItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [reviewNotes, setReviewNotes] = useState<Record<number, string>>({});
  const [loadingAppts, setLoadingAppts] = useState(false);

  const [studentName, setStudentName] = useState(
    isStudent ? activeUser.full_name : "Nguyễn Văn An"
  );
  const [lecturerName, setLecturerName] = useState(
    activeUser.role === "lecturer" ? activeUser.full_name : "Bùi Chí Thành"
  );
  const [ohSearch, setOhSearch] = useState("");
  const [apptDate, setApptDate] = useState("2026-12-24");
  const [apptTime, setApptTime] = useState("15:00");
  const [apptReason, setApptReason] = useState("");
  const [bookingBusy, setBookingBusy] = useState(false);
  const [polishingReason, setPolishingReason] = useState(false);
  const [teachingSlots, setTeachingSlots] = useState<TeachingSlotItem[]>([]);
  const [suggestedSlots, setSuggestedSlots] = useState<SuggestedSlotItem[]>([]);

  const [inbox, setInbox] = useState<EmailInboxItem[]>([]);
  const [emailLogs, setEmailLogs] = useState<EmailLogItem[]>([]);
  const [mailTo, setMailTo] = useState("thanhbc@ntu.edu.vn");
  const [mailSubject, setMailSubject] = useState("");
  const [mailBody, setMailBody] = useState("");
  const [sendingMail, setSendingMail] = useState(false);

  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const loadSchedule = async (filter = statusFilter) => {
    setLoadingAppts(true);
    try {
      const [lecRes, ohRes, apRes] = await Promise.all([
        fetchLecturers(),
        fetchOfficeHours(),
        fetchAppointments(filter),
      ]);
      setLecturers(lecRes.items);
      setOfficeHours(ohRes.items);
      setAppointments(apRes.items);
      if (lecRes.items.length > 0 && !lecRes.items.some((l) => l.full_name === lecturerName)) {
        setLecturerName(
          activeUser.role === "lecturer" ? activeUser.full_name : lecRes.items[0].full_name
        );
      }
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
      // ignore
    }
  };

  useEffect(() => {
    setStudentName(isStudent ? activeUser.full_name : "Nguyễn Văn An");
    loadSchedule(statusFilter);
    if (canAccessEmail) {
      loadEmails();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter, activeUser.id]);

  useEffect(() => {
    if (!lecturerName) return;
    fetchLecturerAvailability(lecturerName)
      .then((res) => {
        setTeachingSlots(res.teaching_schedule);
        setSuggestedSlots(res.suggested_slots);
      })
      .catch(() => {
        setTeachingSlots([]);
        setSuggestedSlots([]);
      });
  }, [lecturerName, appointments.length]);

  const handlePolishReason = async () => {
    if (!apptReason.trim()) return;
    setPolishingReason(true);
    setFeedback(null);
    try {
      const res = await polishAppointmentReasonApi({
        reason: apptReason.trim(),
        lecturer_name: lecturerName,
      });
      setApptReason(res.polished);
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Không thể viết lại lời nhắn lúc này.",
      });
    } finally {
      setPolishingReason(false);
    }
  };

  const handleBook = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!apptReason.trim()) return;
    setBookingBusy(true);
    setFeedback(null);
    try {
      const res = await createAppointment({
        student_name: studentName.trim() || "Sinh viên Khoa CNTT",
        lecturer_name: lecturerName,
        date: apptDate,
        time_slot: apptTime,
        reason: apptReason.trim(),
        auto_polish: true,
      });
      setApptReason("");
      setFeedback({
        type: "ok",
        text: `Đã gửi yêu cầu lịch hẹn #${res.item.id} (Trạng thái: Chờ phê duyệt) và gửi thông báo kèm email tới giảng viên ${res.item.lecturer_name}. Lời nhắn đã gửi: "${res.item.reason}"`,
      });
      await loadSchedule(statusFilter);
      onAppointmentsUpdated?.();
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Không thể tạo lịch hẹn.",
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
        lecturer_note:
          reviewNotes[id] ||
          (decision === "Approved"
            ? "Đồng ý tiếp sinh viên đúng giờ hẹn."
            : "Giảng viên bận khung giờ này, vui lòng đăng ký lại thời gian khác."),
      });
      setFeedback({
        type: "ok",
        text:
          decision === "Approved"
            ? `Đã phê duyệt và chính thức xác nhận lên lịch hẹn #${id} (đã gửi thông báo cho sinh viên).`
            : `Đã từ chối yêu cầu lịch hẹn #${id} (đã gửi thông báo phản hồi cho sinh viên).`,
      });
      await loadSchedule(statusFilter);
      onAppointmentsUpdated?.();
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Không thể phê duyệt lịch hẹn.",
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
            ? `Đã gửi thư thành công tới ${res.item.recipient}.`
            : `Đã lưu bản thư vào nhật ký hộp thư nội bộ của hệ thống.`,
      });
      await loadEmails();
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Gửi thư không thành công.",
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
          <Clock className="mr-1 h-3 w-3" /> Chờ duyệt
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
    <div className="space-y-4 overflow-x-hidden pb-6">
      {feedback && (
        <div
          className={`whitespace-pre-line rounded-xl border px-4 py-3 text-xs font-medium ${
            feedback.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-[#E5B4A8] bg-[#FDF1EE] text-[#9B2C18]"
          }`}
        >
          {feedback.text}
        </div>
      )}

      <Tabs defaultValue="appointments" className="w-full">
        <TabsList className="mb-4 h-11 w-full justify-start sm:w-auto">
          <TabsTrigger value="appointments" className="min-h-[40px] flex-1 gap-1.5 px-4 sm:flex-initial">
            <Calendar className="h-4 w-4" />
            {isStudent ? `Lịch hẹn của bạn (${appointments.length})` : `Quản lý Lịch hẹn (${appointments.length})`}
          </TabsTrigger>
          {canAccessEmail && (
            <TabsTrigger value="emails" className="min-h-[40px] flex-1 gap-1.5 px-4 sm:flex-initial">
              <Mail className="h-4 w-4" />
              Hộp thư Khoa ({emailLogs.length})
            </TabsTrigger>
          )}
        </TabsList>

        <TabsContent value="appointments" className="space-y-4">
          {/* Thông báo nổi bật cho Giảng viên / Quản trị Khoa khi có yêu cầu lịch hẹn mới chờ duyệt */}
          {!isStudent && appointments.some((a) => a.status === "Pending") && (
            <div className="flex flex-col gap-2.5 rounded-xl border border-amber-200 bg-amber-50/90 px-4 py-3 text-xs text-amber-950 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-center gap-2.5">
                <Bell className="h-4 w-4 shrink-0 text-[#C85A32]" />
                <span>
                  <strong>Thông báo lịch hẹn mới:</strong> Hiện có{" "}
                  <strong>{appointments.filter((a) => a.status === "Pending").length}</strong> yêu cầu đặt
                  lịch từ sinh viên đang chờ phê duyệt để chính thức lên lịch.
                </span>
              </div>
              {statusFilter !== "Pending" && (
                <button
                  type="button"
                  onClick={() => setStatusFilter("Pending")}
                  className="min-h-[36px] shrink-0 rounded-lg bg-[#221B1D] px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-[#352C2F]"
                >
                  Xem yêu cầu chờ duyệt
                </button>
              )}
            </div>
          )}

          {/* Lịch tiếp sinh viên cố định tại Tầng 7 Nhà Đa năng (NDN.701 - NDN.714) */}
          <Card className="border-[#E6E0D8] bg-white p-4">
            <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h3 className="text-sm font-semibold text-[#221B1D]">
                  Lịch tiếp sinh viên dự kiến — Tầng 7 Nhà Đa năng (NDN.701 – NDN.714)
                </h3>
                <p className="mt-0.5 text-xs text-[#6B6560]">
                  Văn phòng Khoa tại phòng NDN.701. Mọi yêu cầu đặt lịch đều gửi thông báo tới giảng viên và chỉ lên lịch chính thức khi giảng viên phê duyệt.
                </p>
              </div>
              <Input
                value={ohSearch}
                onChange={(e) => setOhSearch(e.target.value)}
                placeholder="Tìm tên giảng viên, phòng NDN.7xx, thứ..."
                className="h-10 w-full rounded-xl border-[#DCD6CE] text-xs sm:w-64"
              />
            </div>

            {(() => {
              // Gom các khung giờ theo từng giảng viên (1 giảng viên = 1 thẻ trực quan duy nhất)
              const groupedMap = new Map<
                string,
                {
                  key: string;
                  lecturer_name: string;
                  lecturer_email: string;
                  room: string;
                  slots: OfficeHourItem[];
                }
              >();

              for (const slot of officeHours) {
                const key = (slot.lecturer_email || slot.lecturer_name).toLowerCase();
                const existing = groupedMap.get(key);
                if (existing) {
                  existing.slots.push(slot);
                  if (slot.room && !existing.room.includes(slot.room)) {
                    existing.room = `${existing.room}, ${slot.room}`;
                  }
                } else {
                  groupedMap.set(key, {
                    key,
                    lecturer_name: slot.lecturer_name,
                    lecturer_email: slot.lecturer_email,
                    room: slot.room,
                    slots: [slot],
                  });
                }
              }

              const groupedLecturers = Array.from(groupedMap.values()).map((g) => ({
                ...g,
                slots: [...g.slots].sort(
                  (a, b) =>
                    a.day_of_week - b.day_of_week || a.start_time.localeCompare(b.start_time)
                ),
              }));

              const q = ohSearch.trim().toLowerCase();
              const filteredGroups = q
                ? groupedLecturers.filter(
                    (g) =>
                      g.lecturer_name.toLowerCase().includes(q) ||
                      g.room.toLowerCase().includes(q) ||
                      g.lecturer_email.toLowerCase().includes(q) ||
                      g.slots.some(
                        (s) =>
                          s.day_name.toLowerCase().includes(q) ||
                          s.start_time.toLowerCase().includes(q)
                      )
                  )
                : groupedLecturers;

              return (
                <div className="mt-3 max-h-[300px] overflow-y-auto pr-1">
                  {filteredGroups.length === 0 ? (
                    <p className="rounded-xl border border-dashed border-[#DCD6CE] p-4 text-center text-xs text-[#8A837C]">
                      Không tìm thấy giảng viên hoặc khung giờ tiếp sinh viên phù hợp.
                    </p>
                  ) : (
                    <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2 xl:grid-cols-3">
                      {filteredGroups.map((group) => {
                        const isSelected =
                          group.lecturer_name.toLowerCase() === lecturerName.toLowerCase();
                        return (
                          <div
                            key={group.key}
                            role="button"
                            tabIndex={0}
                            onClick={() => {
                              setLecturerName(group.lecturer_name);
                              if (group.slots[0]) {
                                setApptTime(group.slots[0].start_time);
                              }
                            }}
                            onKeyDown={(e) => {
                              if (e.key === "Enter" || e.key === " ") {
                                e.preventDefault();
                                setLecturerName(group.lecturer_name);
                              }
                            }}
                            className={`flex cursor-pointer items-start justify-between gap-3 rounded-xl border p-3.5 text-left transition ${
                              isSelected
                                ? "border-[#C85A32] bg-[#FDF6F2] ring-1 ring-[#C85A32]/30"
                                : "border-[#E6E0D8] bg-[#FAF8F5] hover:border-[#C5BEB4]"
                            }`}
                          >
                            {/* Bên trái: Tên giảng viên -> Nơi làm việc -> Email */}
                            <div className="min-w-0 flex-1 space-y-1">
                              <p className="truncate text-[13px] font-semibold leading-snug text-[#221B1D]">
                                {group.lecturer_name}
                              </p>
                              <p className="truncate text-[11px] leading-snug text-[#5E5853]">
                                {group.room}
                              </p>
                              <p
                                className="truncate text-[11px] leading-snug text-[#7E7771]"
                                title={group.lecturer_email}
                              >
                                {group.lecturer_email}
                              </p>
                            </div>

                            {/* Bên phải: Danh sách khung giờ tiếp sinh viên gợi ý */}
                            <div className="flex shrink-0 flex-col items-end gap-1.5">
                              {group.slots.map((slot) => (
                                <button
                                  key={slot.id}
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setLecturerName(group.lecturer_name);
                                    setApptTime(slot.start_time);
                                  }}
                                  title={`Chọn khung giờ ${slot.day_name} (${slot.start_time}–${slot.end_time})`}
                                  className="whitespace-nowrap rounded-full border border-[#DCD6CE] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#221B1D] transition hover:border-[#C85A32] hover:text-[#C85A32]"
                                >
                                  {slot.day_name} • {slot.start_time}–{slot.end_time}
                                </button>
                              ))}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })()}
          </Card>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            {/* Form đặt lịch — nút và input cao >= 44px chuẩn cảm ứng */}
            <Card className="border-[#E6E0D8] bg-white p-4 lg:col-span-5">
              <div className="mb-3 flex items-center gap-2">
                <CalendarPlus className="h-4 w-4 text-[#C85A32]" />
                <h3 className="text-sm font-semibold text-[#221B1D]">
                  {isStudent ? "Đăng ký lịch hẹn gặp giảng viên" : "Ghi nhận lịch hẹn mới"}
                </h3>
              </div>
              <form onSubmit={handleBook} className="space-y-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-[#352F2C]">
                    Họ tên sinh viên
                  </label>
                  <Input
                    value={isStudent ? activeUser.full_name : studentName}
                    onChange={(e) => setStudentName(e.target.value)}
                    disabled={isStudent}
                    placeholder="Nguyễn Văn An"
                    className="h-11 rounded-xl border-[#DCD6CE] text-sm"
                  />
                </div>
                <div>
                  <label
                    htmlFor="lecturer-select"
                    className="mb-1 block text-xs font-medium text-[#352F2C]"
                  >
                    Giảng viên tiếp nhận
                  </label>
                  <div className="relative">
                    <select
                      id="lecturer-select"
                      value={lecturerName}
                      onChange={(e) => setLecturerName(e.target.value)}
                      className="h-11 w-full appearance-none rounded-xl border border-[#DCD6CE] bg-white pl-3.5 pr-10 text-sm text-[#221B1D] transition focus:border-[#221B1D] focus:outline-none focus:ring-2 focus:ring-[#221B1D]/10"
                    >
                      {lecturers.length > 0 ? (
                        lecturers.map((lec) => (
                          <option key={lec.id} value={lec.full_name}>
                            {lec.full_name} — {lec.department}
                          </option>
                        ))
                      ) : (
                        <option value={lecturerName}>{lecturerName}</option>
                      )}
                    </select>
                    <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#7E7771]" />
                  </div>
                  {(() => {
                    const matchedSlots = officeHours.filter(
                      (s) => s.lecturer_name.toLowerCase() === lecturerName.toLowerCase()
                    );
                    return (
                      <div className="mt-2 space-y-1.5 rounded-xl border border-[#ECE6DE] bg-[#FAF8F5] p-2.5 text-[11px] text-[#5E5853]">
                        {matchedSlots.length > 0 && (
                          <p>
                            <span className="font-semibold text-[#221B1D]">Giờ tiếp SV gợi ý:</span>{" "}
                            {matchedSlots
                              .map((s) => `${s.day_name} (${s.start_time}–${s.end_time})`)
                              .join(", ")}
                          </p>
                        )}
                        {teachingSlots.length > 0 && (
                          <p>
                            <span className="font-semibold text-[#9B2C18]">Giờ giảng dạy (bận):</span>{" "}
                            {teachingSlots
                              .map((t) => `${t.day_name} (${t.start_time}–${t.end_time})`)
                              .join(", ")}
                          </p>
                        )}
                        {suggestedSlots.length > 0 && (
                          <div className="pt-0.5">
                            <p className="mb-1 font-semibold text-[#221B1D]">
                              Gợi ý khung giờ trống gần nhất (chạm để điền):
                            </p>
                            <div className="flex flex-wrap gap-1.5">
                              {suggestedSlots.slice(0, 3).map((sg) => (
                                <button
                                  key={`${sg.date}_${sg.time_slot}`}
                                  type="button"
                                  onClick={() => {
                                    setApptDate(sg.date);
                                    setApptTime(sg.time_slot);
                                  }}
                                  className="rounded-lg border border-[#DCD6CE] bg-white px-2 py-1 text-[11px] font-medium text-[#221B1D] transition hover:border-[#C85A32] hover:text-[#C85A32]"
                                >
                                  {sg.day_name} ({sg.date}) • {sg.time_slot}
                                </button>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </div>
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#352F2C]">Ngày hẹn</label>
                    <Input
                      type="date"
                      value={apptDate}
                      onChange={(e) => setApptDate(e.target.value)}
                      className="h-11 rounded-xl border-[#DCD6CE] text-sm"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#352F2C]">Giờ hẹn</label>
                    <Input
                      type="time"
                      value={apptTime}
                      onChange={(e) => setApptTime(e.target.value)}
                      className="h-11 rounded-xl border-[#DCD6CE] text-sm"
                    />
                  </div>
                </div>
                <div>
                  <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
                    <label className="block text-xs font-medium text-[#352F2C]">
                      Nội dung trao đổi
                    </label>
                    <button
                      type="button"
                      disabled={polishingReason || !apptReason.trim()}
                      onClick={handlePolishReason}
                      className="inline-flex min-h-[28px] items-center gap-1 rounded-lg bg-[#FAF5EF] px-2.5 py-1 text-[11px] font-semibold text-[#B44327] ring-1 ring-[#E6D6C8] transition hover:bg-[#F3E9DD] disabled:opacity-50"
                    >
                      {polishingReason ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <Sparkles className="h-3 w-3" />
                      )}
                      Viết lời nhắn lịch sự
                    </button>
                  </div>
                  <Textarea
                    value={apptReason}
                    onChange={(e) => setApptReason(e.target.value)}
                    placeholder="VD: trao đổi về đề tài A (hệ thống sẽ tự viết lại lịch sự khi gửi giảng viên)..."
                    className="min-h-[84px] rounded-xl border-[#DCD6CE] text-sm"
                  />
                </div>
                <Button
                  type="submit"
                  disabled={bookingBusy || !apptReason.trim()}
                  className="h-11 w-full rounded-xl bg-[#221B1D] text-white hover:bg-[#352C2F]"
                >
                  {bookingBusy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}
                  {isStudent ? "Gửi yêu cầu đặt lịch" : "Lưu lịch hẹn"}
                </Button>
              </form>
            </Card>

            {/* Danh sách lịch hẹn dạng thẻ xếp gọn thích ứng đa thiết bị */}
            <Card className="border-[#E6E0D8] bg-white p-4 lg:col-span-7">
              <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <h3 className="text-sm font-semibold text-[#221B1D]">
                    {activeUser.role === "admin"
                      ? "Toàn bộ lịch hẹn của Khoa"
                      : isStudent
                      ? "Danh sách lịch hẹn của bạn"
                      : `Lịch hẹn của giảng viên ${activeUser.full_name}`}
                  </h3>
                  <p className="text-xs text-[#6B6560]">
                    {isStudent
                      ? "Theo dõi trạng thái phê duyệt và lưu lịch đã duyệt vào Google Calendar."
                      : "Xem chi tiết và phê duyệt hoặc từ chối các yêu cầu đang chờ duyệt."}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  {(
                    [
                      { key: "ALL", label: "Tất cả" },
                      { key: "Pending", label: "Chờ duyệt" },
                      { key: "Approved", label: "Đã duyệt" },
                      { key: "Rejected", label: "Từ chối" },
                    ] as const
                  ).map((st) => (
                    <button
                      key={st.key}
                      type="button"
                      onClick={() => setStatusFilter(st.key)}
                      className={`min-h-[40px] rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                        statusFilter === st.key
                          ? "bg-[#221B1D] text-white"
                          : "bg-[#F3EFE9] text-[#5E5853] hover:bg-[#E7E1D8]"
                      }`}
                    >
                      {st.label}
                    </button>
                  ))}
                  <Button
                    size="icon"
                    variant="outline"
                    onClick={() => loadSchedule(statusFilter)}
                    title="Tải lại"
                    className="h-10 w-10 rounded-lg border-[#DCD6CE]"
                  >
                    <RefreshCw className={`h-4 w-4 ${loadingAppts ? "animate-spin" : ""}`} />
                  </Button>
                </div>
              </div>

              <div className="space-y-3">
                {appointments.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-[#DCD6CE] p-8 text-center text-xs text-[#7E7771]">
                    Hiện chưa có lịch hẹn nào theo bộ lọc này.
                  </div>
                ) : (
                  appointments.map((appt) => (
                    <div
                      key={appt.id}
                      className="rounded-xl border border-[#E6E0D8] bg-[#FAF8F5]/60 p-3.5"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-xs font-semibold text-[#C85A32]">#{appt.id}</span>
                            <span className="text-sm font-semibold text-[#221B1D]">
                              {appt.student_name}
                            </span>
                            {appt.student_id && (
                              <span className="text-xs text-[#7E7771]">({appt.student_id})</span>
                            )}
                          </div>
                          <p className="mt-1 text-xs text-[#4A443F]">
                            Giảng viên: <strong>{appt.lecturer_name}</strong> •{" "}
                            <strong>
                              {appt.date} lúc {appt.time_slot}
                            </strong>
                          </p>
                          <p className="mt-1 break-words text-xs text-[#221B1D]">
                            Lý do: {appt.reason}
                          </p>
                          {appt.lecturer_note && (
                            <p className="mt-1 text-xs italic text-[#6B6560]">
                              Ghi chú: {appt.lecturer_note}
                            </p>
                          )}
                        </div>
                        {statusBadge(appt.status)}
                      </div>

                      {appt.status === "Approved" && (
                        <div className="mt-3 flex flex-wrap gap-2 border-t border-[#E6E0D8] pt-3">
                          <a
                            href={appt.google_calendar_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-[#DCD6CE] bg-white px-3 py-1.5 text-xs font-medium text-[#221B1D] hover:border-[#221B1D]"
                          >
                            <ExternalLink className="h-3.5 w-3.5 text-[#C85A32]" />
                            Lưu vào Google Calendar
                          </a>
                          <a
                            href={getAuthorizedDownloadUrl(appt.ics_url)}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-[#DCD6CE] bg-white px-3 py-1.5 text-xs font-medium text-[#4A443F] hover:border-[#221B1D]"
                          >
                            <Download className="h-3.5 w-3.5" />
                            Tải tệp lịch (.ics)
                          </a>
                        </div>
                      )}

                      {!isStudent && appt.status === "Pending" && (
                        <div className="mt-3 space-y-2.5 rounded-xl border border-amber-200 bg-amber-50/60 p-3">
                          <Input
                            value={reviewNotes[appt.id] || ""}
                            onChange={(e) =>
                              setReviewNotes((prev) => ({ ...prev, [appt.id]: e.target.value }))
                            }
                            placeholder="Nhập ghi chú phản hồi (tùy chọn)..."
                            className="h-10 rounded-lg bg-white text-xs"
                          />
                          <div className="flex flex-wrap gap-2">
                            <Button
                              onClick={() => handleReview(appt.id, "Approved")}
                              className="h-10 flex-1 bg-emerald-600 text-xs hover:bg-emerald-700 sm:flex-initial"
                            >
                              <CheckCircle2 className="mr-1.5 h-4 w-4" />
                              Phê duyệt
                            </Button>
                            <Button
                              variant="destructive"
                              onClick={() => handleReview(appt.id, "Rejected")}
                              className="h-10 flex-1 text-xs sm:flex-initial"
                            >
                              <XCircle className="mr-1.5 h-4 w-4" />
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

        {canAccessEmail && (
          <TabsContent value="emails">
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
              <Card className="border-[#E6E0D8] bg-white p-4 lg:col-span-5">
                <h3 className="mb-3 text-sm font-semibold text-[#221B1D]">Soạn &amp; Gửi thư</h3>
                <form onSubmit={handleSendMail} className="space-y-3">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#352F2C]">Người nhận</label>
                    <Input
                      type="email"
                      value={mailTo}
                      onChange={(e) => setMailTo(e.target.value)}
                      placeholder="thanhbc@ntu.edu.vn"
                      className="h-11 rounded-xl border-[#DCD6CE] text-sm"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#352F2C]">Tiêu đề</label>
                    <Input
                      value={mailSubject}
                      onChange={(e) => setMailSubject(e.target.value)}
                      placeholder="Thông báo lịch họp chuyên môn"
                      className="h-11 rounded-xl border-[#DCD6CE] text-sm"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[#352F2C]">Nội dung</label>
                    <Textarea
                      value={mailBody}
                      onChange={(e) => setMailBody(e.target.value)}
                      placeholder="Kính gửi thầy/cô..."
                      className="min-h-[120px] rounded-xl border-[#DCD6CE] text-sm"
                    />
                  </div>
                  <Button
                    type="submit"
                    disabled={sendingMail || !mailSubject.trim() || !mailBody.trim()}
                    className="h-11 w-full rounded-xl bg-[#221B1D] text-white hover:bg-[#352C2F]"
                  >
                    {sendingMail ? (
                      <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
                    ) : (
                      <Send className="mr-1.5 h-4 w-4" />
                    )}
                    Gửi thư
                  </Button>
                </form>
              </Card>

              <Card className="border-[#E6E0D8] bg-white p-4 lg:col-span-7">
                <div className="mb-3 flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-[#221B1D]">
                    Hộp thư &amp; Nhật ký gửi thư
                  </h3>
                  <Button
                    variant="outline"
                    onClick={loadEmails}
                    className="h-10 rounded-lg border-[#DCD6CE] px-3 text-xs"
                  >
                    <RefreshCw className="mr-1.5 h-3.5 w-3.5" /> Làm mới
                  </Button>
                </div>
                <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2 lg:grid-cols-1">
                  {inbox.map((item, idx) => (
                    <div
                      key={idx}
                      className="rounded-xl border border-[#E6E0D8] bg-[#FAF8F5] p-3 text-xs"
                    >
                      <p className="font-semibold text-[#221B1D]">{item.subject}</p>
                      <p className="mt-0.5 break-all text-[11px] text-[#7E7771]">
                        Từ: {item.from} {item.to ? `→ ${item.to}` : ""}
                      </p>
                      <p className="mt-1.5 break-words text-[#352F2C]">{item.snippet}</p>
                    </div>
                  ))}
                </div>
              </Card>
            </div>
          </TabsContent>
        )}
      </Tabs>
    </div>
  );
}
