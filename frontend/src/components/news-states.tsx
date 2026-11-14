import type { ReactNode } from "react";

export function EmptyState({
  title = "No headlines yet",
  children,
}: {
  title?: string;
  children?: ReactNode;
}) {
  return (
    <div className="news-state">
      <p className="state-title">{title}</p>
      {children && <p>{children}</p>}
    </div>
  );
}
export function UnavailableState({
  retryAfterSeconds,
}: {
  retryAfterSeconds?: number;
}) {
  return (
    <div className="news-state news-error" role="status">
      <p className="state-title">News is temporarily unavailable</p>
      <p>
        {retryAfterSeconds !== undefined
          ? `Please try again in ${Math.max(0, Math.ceil(retryAfterSeconds))} seconds.`
          : "Please try again shortly."}
      </p>
    </div>
  );
}
export function LoadingState() {
  return (
    <div className="news-state news-loading" role="status" aria-live="polite">
      <p className="state-title">Loading headlines</p>
      <p>Please wait while we gather the latest news.</p>
    </div>
  );
}
