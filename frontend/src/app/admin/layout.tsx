import type { Metadata } from "next";
import { connection } from "next/server";
import type { ReactNode } from "react";
import { Brand } from "@/components/brand";
import "./admin.css";

export const metadata: Metadata = {
  title: "NaijaNews Admin",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default async function AdminLayout({
  children,
}: {
  children: ReactNode;
}) {
  await connection();
  return (
    <div className="admin-shell">
      <a className="skip-link" href="#admin-main">
        Skip to admin content
      </a>
      <header className="admin-header">
        <div className="admin-width">
          <Brand compact />
          <span>Administration</span>
        </div>
      </header>
      <main className="admin-width admin-main" id="admin-main" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}
