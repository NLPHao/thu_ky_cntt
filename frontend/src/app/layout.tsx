import type { Metadata } from "next";
import { Be_Vietnam_Pro, Geist_Mono } from "next/font/google";
import "./globals.css";

const beVietnamPro = Be_Vietnam_Pro({
  variable: "--font-sans",
  subsets: ["latin", "vietnamese"],
  weight: ["400", "500", "600", "700"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Thư ký ảo Khoa CNTT — Trường Đại học Nha Trang",
  description:
    "Cổng Thư ký ảo hỗ trợ tra cứu thông tin học vụ, đặt lịch hẹn giảng viên và quản lý tài liệu Khoa Công nghệ Thông tin — Trường Đại học Nha Trang.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="vi"
      className={`${beVietnamPro.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-[100dvh] overflow-x-hidden bg-[#FAF8F5] font-sans text-[#221B1D]">
        {children}
      </body>
    </html>
  );
}
