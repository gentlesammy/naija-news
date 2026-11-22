import { notFound, redirect } from "next/navigation";
import { AdminEntry } from "@/components/admin/entry";
import { AdminWorkspace } from "@/components/admin/workspace";
import { isAdminPage, safeReturn } from "@/lib/admin/routes";

export default async function AdminRoute({
  params,
  searchParams,
}: {
  params: Promise<{ section?: string[] }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { section = [] } = await params;
  if (!section.length) redirect("/admin/account");
  if (section.length !== 1) notFound();
  const route = section[0];
  if (
    route === "login" ||
    route === "invite" ||
    route === "recovery" ||
    route === "enrolment"
  ) {
    return (
      <AdminEntry
        key={route}
        mode={route}
        destination={safeReturn((await searchParams).next)}
      />
    );
  }
  if (isAdminPage(route)) return <AdminWorkspace key={route} page={route} />;
  notFound();
}
