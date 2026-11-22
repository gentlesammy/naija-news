"use client";

export default function AdminError() {
  return (
    <section className="admin-card">
      <h1>Admin page unavailable</h1>
      <p>Reload to check your session and the connection to NaijaNews.</p>
      <button type="button" onClick={() => window.location.reload()}>
        Reload page
      </button>
    </section>
  );
}
