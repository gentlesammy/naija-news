import { AdminLink } from "@/components/admin/primitives";

export default function AdminNotFound() {
  return (
    <section className="admin-card">
      <h1>Admin page not found</h1>
      <AdminLink href="/admin/account">Return to account</AdminLink>
    </section>
  );
}
