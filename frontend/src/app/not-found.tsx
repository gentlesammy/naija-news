import Link from "next/link";
export default function NotFound() {
  return (
    <section className="news-state">
      <h1 className="page-title">Page not found</h1>
      <p>This news page is unavailable or is no longer public.</p>
      <Link prefetch={false} href="/">
        Return to the latest headlines
      </Link>
    </section>
  );
}
