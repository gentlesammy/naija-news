import Link from "next/link";
import type { components } from "@/lib/api/schema";
import type { ReactNode } from "react";
import { Brand } from "./brand";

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
      <div className="site-kicker">
        <div className="site-width kicker-content">
          <span>Your window on Nigerian news</span>
          <span className="kicker-detail">
            Different sources. Shared perspectives.
          </span>
        </div>
      </div>
      <header className="site-header" id="site-top">
        <div className="site-width header-content">
          <Link
            prefetch={false}
            className="site-brand"
            href="/"
            aria-label="NaijaNews home"
          >
            <Brand />
          </Link>
          <nav aria-label="Primary navigation" className="primary-nav">
            <Link
              prefetch={false}
              href="/"
              aria-current={activePath === "/" ? "page" : undefined}
            >
              Home
            </Link>
            <Link prefetch={false} href="/#top-stories">
              Top stories
            </Link>
            <Link
              prefetch={false}
              href="/search"
              aria-current={activePath === "/search" ? "page" : undefined}
            >
              Search
            </Link>
            <Link prefetch={false} className="nav-action" href="/#latest">
              Latest headlines<span aria-hidden="true">&nbsp;&rarr;</span>
            </Link>
          </nav>
        </div>
        <CategoryNavigation categories={categories} activePath={activePath} />
      </header>
      <main id="main-content" tabIndex={-1} className="site-width site-main">
        {children}
      </main>
      <footer className="site-footer">
        <div className="site-width footer-content">
          <div>
            <Brand compact />
            <p>
              Headlines from approved publishers.
              <br />
              Read each report at its source.
            </p>
          </div>
          <div className="footer-note">
            <span className="eyebrow">A wider view</span>
            <p>
              Find the story.
              <br />
              Explore every angle.
            </p>
          </div>
          <a className="back-to-top" href="#site-top">
            Back to top<span aria-hidden="true">&nbsp;&uarr;</span>
          </a>
        </div>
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
    <nav className="category-nav" aria-label="News categories" tabIndex={0}>
      <span className="category-nav-label">Explore topics</span>
      <ul>
        <li>
          <Link prefetch={false} href="/#top-stories">
            Top stories
          </Link>
        </li>
        {categories
          .filter((category) => category.slug !== "top-stories")
          .map((category) => {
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
