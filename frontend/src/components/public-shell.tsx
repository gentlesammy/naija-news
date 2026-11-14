import Link from "next/link";
import type { components } from "@/lib/api/schema";
import type { ReactNode } from "react";

type Category = components["schemas"]["Category"];
export function PublicShell({
  children,
  categories = [],
  activePath,
}: {
  children: ReactNode;
  categories?: readonly Category[];
  activePath?: string;
}) {
  return (
    <>
      <a className="skip-link" href="#main-content">
        Skip to news content
      </a>
      <header className="site-header">
        <div className="site-width header-content">
          <Link
            prefetch={false}
            className="site-brand"
            href="/"
            aria-label="NaijaNews home"
          >
            NaijaNews<span>News from Nigeria</span>
          </Link>
          <nav aria-label="Primary navigation" className="primary-nav">
            <Link
              prefetch={false}
              href="/"
              aria-current={activePath === "/" ? "page" : undefined}
            >
              Home
            </Link>
            <Link
              prefetch={false}
              href="/search"
              aria-current={activePath === "/search" ? "page" : undefined}
            >
              Search
            </Link>
          </nav>
        </div>
        <CategoryNavigation categories={categories} activePath={activePath} />
      </header>
      <main id="main-content" tabIndex={-1} className="site-width site-main">
        {children}
      </main>
      <footer className="site-width site-footer">
        Headlines from approved publishers. Read each report at its source.
      </footer>
    </>
  );
}

export function CategoryNavigation({
  categories,
  activePath,
}: {
  categories: readonly Category[];
  activePath?: string;
}) {
  return categories.length > 0 ? (
    <nav className="category-nav site-width" aria-label="News categories">
      <ul>
        {categories.map((category) => {
          const href = `/categories/${encodeURIComponent(category.slug)}`;
          return (
            <li key={category.id}>
              <Link
                prefetch={false}
                href={href}
                aria-current={activePath === href ? "page" : undefined}
              >
                {category.name}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  ) : null;
}
