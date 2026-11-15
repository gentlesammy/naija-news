import Link from "next/link";
export default function NotFound() {
  return (
    <section className="news-state state-page">
      <p className="eyebrow">A different direction</p>
      <span className="state-glyph state-glyph--paper" aria-hidden="true" />
      <h1 className="page-title">Page not found</h1>
      <p>This news page is unavailable or is no longer public.</p>
      <Link prefetch={false} className="text-action" href="/">
        Return to the latest headlines
      </Link>
    </section>
  );
}
