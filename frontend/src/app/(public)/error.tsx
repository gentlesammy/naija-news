"use client";

import { UnavailableState } from "@/components/news-states";
export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <section aria-label="Page unavailable">
      <UnavailableState />
      <button className="retry-button" onClick={reset}>
        Try again
      </button>
    </section>
  );
}
