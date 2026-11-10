import { HealthStatus } from "@/components/health-status";
import { getHealth } from "@/lib/api/client";

export default async function Home() {
  let available = false;
  try {
    const health = await getHealth();
    available = health.data.status === "ok";
  } catch {
    // Keep the shell available while the API is starting or unreachable.
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col justify-center px-6 py-20">
      <span className="text-sm font-semibold uppercase tracking-widest text-emerald-700">
        NaijaNews.com.ng
      </span>
      <h1 className="mt-3 text-4xl font-bold tracking-tight">
        News from Nigeria, in one place.
      </h1>
      <p className="mt-4 text-lg text-slate-600">
        The frontend shell is running. News and publisher pages will arrive in
        later milestones.
      </p>
      <HealthStatus available={available} />
    </main>
  );
}
