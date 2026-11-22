import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "NaijaNews: All Nigerian News In One Place",
  description: "Nigerian news from approved publishers",
};
export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <head>
        <link
          rel="preload"
          href="/fonts/plus-jakarta-sans/PlusJakartaSans-Variable.ttf"
          as="font"
          type="font/ttf"
          crossOrigin="anonymous"
        />
      </head>
      <body>{children}</body>
    </html>
  );
}
