"use client";

import { useEffect, useRef, useState } from "react";
import { isHttpUrl } from "@/lib/api/contract";
import { replaceWithPublisher } from "@/lib/news/handoff-navigation";

// Product timing, not campaign configuration. Any later campaign must keep this cap.
export const HANDOFF_MAX_VISIBLE_MS = 5000;
const BRAND_VISIBLE_MS = Math.min(2000, HANDOFF_MAX_VISIBLE_MS);
const MAX_HANDOFF_AGE_MS = 60000;

export function HandoffControls({
  destination,
  resolvedAt,
}: {
  destination: string;
  resolvedAt: number;
}) {
  const [stopped, setStopped] = useState(false);
  const cancel = useRef<() => void>(() => undefined);
  useEffect(() => {
    if (!isHttpUrl(destination)) return;
    let remaining = BRAND_VISIBLE_MS;
    let started: number | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let frame: number | undefined;
    let disposed = false;
    const pause = () => {
      if (started !== undefined)
        remaining = Math.max(0, remaining - (performance.now() - started));
      started = undefined;
      clearTimeout(timer);
      if (frame !== undefined) cancelAnimationFrame(frame);
    };
    const stop = () => {
      disposed = true;
      pause();
      setStopped(true);
    };
    cancel.current = stop;
    const start = () => {
      if (
        disposed ||
        document.visibilityState !== "visible" ||
        started !== undefined
      )
        return;
      // Never resume automatic navigation from stale rendered data. An ordinary
      // reload is required to resolve current public eligibility again.
      if (
        !Number.isFinite(resolvedAt) ||
        Date.now() - resolvedAt > MAX_HANDOFF_AGE_MS ||
        resolvedAt > Date.now() + MAX_HANDOFF_AGE_MS
      ) {
        stop();
        return;
      }
      // Two frames allow the branding to paint before charging visible dwell time.
      frame = requestAnimationFrame(() => {
        frame = requestAnimationFrame(() => {
          if (disposed || document.visibilityState !== "visible") return;
          started = performance.now();
          timer = setTimeout(() => {
            if (disposed || document.visibilityState !== "visible") return;
            stop();
            if (Date.now() - resolvedAt <= MAX_HANDOFF_AGE_MS)
              replaceWithPublisher(destination);
          }, remaining);
        });
      });
    };
    const visibility = () => {
      pause();
      if (document.visibilityState === "visible") start();
    };
    const restored = (event: PageTransitionEvent) => {
      if (event.persisted) stop();
    };
    // A restored document never starts another automatic journey. A fresh request
    // (ordinary reload) must resolve the article again on the server.
    const navigation = performance.getEntriesByType?.("navigation")[0] as
      | PerformanceNavigationTiming
      | undefined;
    if (navigation?.type === "back_forward") stop();
    else start();
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("pagehide", stop);
    window.addEventListener("pageshow", restored);
    return () => {
      disposed = true;
      pause();
      cancel.current = () => undefined;
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("pagehide", stop);
      window.removeEventListener("pageshow", restored);
    };
  }, [destination, resolvedAt]);

  if (!isHttpUrl(destination)) return null;
  return (
    <div className="handoff-continuation">
      <a
        className="handoff-continue"
        href={destination}
        rel="noopener noreferrer"
        referrerPolicy="no-referrer"
        onClick={() => cancel.current()}
      >
        Continue now <span aria-hidden="true">&rarr;</span>
      </a>
      <noscript>
        <p>
          Automatic navigation needs JavaScript. Use Continue now to read the
          report.
        </p>
      </noscript>
      <p className="handoff-status" role="status">
        {stopped
          ? "Automatic navigation stopped. Continue when you are ready."
          : "With JavaScript, we will continue after two seconds while this page is visible."}
      </p>
      <button
        className="handoff-stop"
        type="button"
        aria-disabled={stopped}
        onClick={() => {
          if (!stopped) cancel.current();
        }}
      >
        {stopped ? "Automatic navigation stopped" : "Stop automatic navigation"}
      </button>
    </div>
  );
}
