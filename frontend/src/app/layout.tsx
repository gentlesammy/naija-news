import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "NaijaNews",
  description: "Nigerian news from approved publishers",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
