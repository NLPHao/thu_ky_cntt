export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

const TOKEN_STORAGE_KEY = "ntu_cntt_auth_token";

export type UserRole = "student" | "lecturer" | "admin";

export interface HealthStatus {
  status: string;
  rag_stats: {
    total_chunks: number;
    total_files: number;
    files: string[];
  };
  last_web_crawl: string | null;
  auto_crawl_interval_hours: number;
}

export interface UserAccount {
  id: number;
  username: string;
  full_name: string;
  email: string;
  role: UserRole;
  student_id: string;
  department: string;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: UserAccount;
}

export interface AttachmentItem {
  filename: string;
  download_url: string;
  size_kb: string;
}

export interface ChatSessionItem {
  thread_id: string;
  user_id: number | null;
  role: string;
  title: string;
  is_pinned: boolean;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ChatMessageItem {
  id?: number;
  thread_id?: string;
  sender: "user" | "assistant";
  content: string;
  tools_used?: string[];
  attachments?: AttachmentItem[];
  created_at?: string;
}

export interface ChatResponse {
  reply: string;
  thread_id: string;
  tools_used: string[];
  attachments: AttachmentItem[];
}

export interface LecturerItem {
  id: number;
  full_name: string;
  email: string;
  department: string;
}

export interface OfficeHourItem {
  id: number;
  lecturer_id: number | null;
  lecturer_name: string;
  lecturer_email: string;
  day_of_week: number;
  day_name: string;
  start_time: string;
  end_time: string;
  room: string;
}

export interface AppointmentItem {
  id: number;
  student_user_id: number | null;
  lecturer_user_id: number | null;
  student_name: string;
  student_id: string;
  student_email: string;
  lecturer_name: string;
  date: string;
  time_slot: string;
  reason: string;
  status: "Approved" | "Pending" | "Rejected";
  is_office_hours: number;
  lecturer_note: string;
  created_at: string;
  updated_at: string;
  google_calendar_url: string;
  ics_url: string;
}

export interface EmailInboxItem {
  from: string;
  to?: string;
  subject: string;
  snippet: string;
  source: string;
}

export interface EmailLogItem {
  id: number;
  direction: string;
  recipient: string;
  subject: string;
  body: string;
  status: string;
  created_at: string;
}

export interface RagDocumentItem {
  id: number;
  filename: string;
  file_path: string;
  file_type: string;
  source_type: string;
  uploaded_by: string;
  size_kb: number;
  chunk_count: number;
  used_ocr: boolean;
  updated_at: string;
  download_url: string;
}

export function getSavedToken(): string {
  if (typeof window === "undefined") return "";
  return (
    window.localStorage.getItem(TOKEN_STORAGE_KEY) ||
    window.sessionStorage.getItem(TOKEN_STORAGE_KEY) ||
    ""
  );
}

export function saveToken(token: string, remember = true): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  if (remember) {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
  }
}

export function clearToken(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getSavedToken();
  const headers = new Headers(init?.headers);
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `Lỗi hệ thống (${res.status})`;
    try {
      const data = await res.json();
      detail = data?.detail || detail;
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export function getAuthorizedDownloadUrl(pathOrUrl: string): string {
  if (!pathOrUrl) return "";
  if (pathOrUrl.startsWith("http://") || pathOrUrl.startsWith("https://")) {
    return pathOrUrl;
  }
  const token = getSavedToken();
  const sep = pathOrUrl.includes("?") ? "&" : "?";
  return `${API_BASE_URL}${pathOrUrl}${token ? `${sep}token=${encodeURIComponent(token)}` : ""}`;
}

export const fetchHealth = () => apiFetch<HealthStatus>("/api/health");

export const loginApi = (email: string, password: string) =>
  apiFetch<AuthResponse>("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });

export const registerStudentApi = (payload: {
  email: string;
  password: string;
  full_name: string;
  student_id: string;
}) =>
  apiFetch<AuthResponse>("/api/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

export const fetchMe = () => apiFetch<{ user: UserAccount }>("/api/auth/me");

export const forgotPasswordApi = (email: string) =>
  apiFetch<{
    sent: boolean;
    email: string;
    delivery_status: string;
    expires_in_minutes: number;
    message: string;
  }>("/api/auth/forgot-password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email }),
  });

export const resetPasswordApi = (payload: {
  email: string;
  code: string;
  new_password: string;
}) =>
  apiFetch<{ reset: boolean; email: string; message: string }>("/api/auth/reset-password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

export const changePasswordApi = (payload: {
  current_password: string;
  new_password: string;
}) =>
  apiFetch<{ changed: boolean; message: string }>("/api/auth/change-password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

export const sendChat = (payload: { message: string; thread_id: string }) =>
  apiFetch<ChatResponse>("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

export const fetchChatSessions = () =>
  apiFetch<{ items: ChatSessionItem[] }>("/api/chat/sessions");

export const fetchChatMessages = (threadId: string) =>
  apiFetch<{ thread_id: string; items: ChatMessageItem[] }>(
    `/api/chat/sessions/${encodeURIComponent(threadId)}/messages`
  );

export const togglePinChatSession = (threadId: string, isPinned?: boolean) =>
  apiFetch<{ item: { thread_id: string; is_pinned: boolean; title: string } }>(
    `/api/chat/sessions/${encodeURIComponent(threadId)}/pin`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(isPinned === undefined ? {} : { is_pinned: isPinned }),
    }
  );

export const deleteChatSession = (threadId: string) =>
  apiFetch<{ deleted: boolean }>(`/api/chat/sessions/${encodeURIComponent(threadId)}`, {
    method: "DELETE",
  });

export const fetchLecturers = () =>
  apiFetch<{ items: LecturerItem[] }>("/api/lecturers");

export interface TeachingSlotItem {
  lecturer_name: string;
  day_of_week: number;
  day_name: string;
  start_time: string;
  end_time: string;
  course: string;
  classroom: string;
}

export interface SuggestedSlotItem {
  date: string;
  day_name: string;
  time_slot: string;
  room: string;
  kind: string;
}

export const fetchOfficeHours = () =>
  apiFetch<{ items: OfficeHourItem[] }>("/api/office-hours");

export const fetchLecturerAvailability = (lecturerName: string, preferDate?: string) => {
  const params = new URLSearchParams({ lecturer_name: lecturerName });
  if (preferDate) params.set("prefer_date", preferDate);
  return apiFetch<{
    office_hours: OfficeHourItem[];
    teaching_schedule: TeachingSlotItem[];
    suggested_slots: SuggestedSlotItem[];
  }>(`/api/lecturers/availability?${params.toString()}`);
};

export const fetchAppointments = (status?: string) => {
  const q = status && status !== "ALL" ? `?status=${encodeURIComponent(status)}` : "";
  return apiFetch<{ items: AppointmentItem[] }>(`/api/appointments${q}`);
};

export const createAppointment = (payload: {
  student_name: string;
  student_id?: string;
  student_email?: string;
  lecturer_name: string;
  date: string;
  time_slot: string;
  reason: string;
  auto_polish?: boolean;
}) =>
  apiFetch<{ item: AppointmentItem & { notification_status?: string } }>("/api/appointments", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

export const polishAppointmentReasonApi = (payload: {
  reason: string;
  lecturer_name?: string;
}) =>
  apiFetch<{ original: string; polished: string }>("/api/appointments/polish-reason", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

export const reviewAppointment = (
  appointmentId: number,
  payload: { decision: "Approved" | "Rejected"; lecturer_note?: string }
) =>
  apiFetch<{ item: AppointmentItem }>(`/api/appointments/${appointmentId}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

export const fetchEmails = () =>
  apiFetch<{ inbox: EmailInboxItem[]; logs: EmailLogItem[] }>("/api/emails");

export const sendEmailApi = (payload: { recipient: string; subject: string; body: string }) =>
  apiFetch<{ item: EmailLogItem }>("/api/emails/send", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

export const fetchRagDocuments = () =>
  apiFetch<{ items: RagDocumentItem[] }>("/api/rag/documents");

export const uploadRagFile = async (file: File) => {
  const form = new FormData();
  form.append("file", file);
  return apiFetch<{
    filename: string;
    size_kb: number;
    chunks: number;
    uploaded_by: string;
  }>("/api/rag/upload", {
    method: "POST",
    body: form,
  });
};

export const triggerWebCrawl = (maxArticles = 5) =>
  apiFetch<{ crawled_pages: number; updated_at: string }>(
    `/api/rag/crawl?max_articles=${maxArticles}`,
    { method: "POST" }
  );

export const deleteRagDocument = (docId: number) =>
  apiFetch<{ deleted: boolean; filename: string; removed_chunks: number }>(
    `/api/rag/documents/${docId}`,
    { method: "DELETE" }
  );
