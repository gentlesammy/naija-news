import type { ReactNode } from "react";

export function PageIntro({
  eyebrow,
  title,
  description,
  children,
}: {
  eyebrow: string;
  title: ReactNode;
  description?: string;
  children?: ReactNode;
}) {
  return (
    <header className="page-intro">
      <div className="page-intro-copy">
        <p className="eyebrow">{eyebrow}</p>
        <h1 className="page-title">{title}</h1>
        {description && <p className="page-description">{description}</p>}
        {children}
      </div>
      <aside className="intro-note" aria-label="About NaijaNews">
        <span className="intro-note-mark" aria-hidden="true">
          N.
        </span>
        <p>
          More perspectives.
          <br />
          <strong>A clearer picture.</strong>
        </p>
        <span>Discover the news. Read it at the source.</span>
      </aside>
    </header>
  );
}
