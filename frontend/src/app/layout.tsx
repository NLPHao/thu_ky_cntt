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
    "Hệ thống Thư ký ảo Khoa Công nghệ Thông tin (ĐH Nha Trang) xây dựng theo kiến trúc Local-First AI, RAG, LangGraph và SQL Server.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="vi"
      className={`${beVietnamPro.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full bg-[#F5F7FB] font-sans text-slate-900">{children}</body>
    </html>
  );
}
