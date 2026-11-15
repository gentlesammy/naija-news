"use client";

import { useEffect, useRef, useState } from "react";
import { ApiError, createApiClient } from "@/lib/api/client";
import { blockReadRequests, readBlockedMs } from "@/lib/api/query-gate";

const INTERVAL = 45000;
const jitter = () => Math.floor(Math.random() * 2001);
type Phase = "watching" | "recover" | "recovering" | "recovered" | "refreshing";

/** A mounted feed owns its baseline; append/poll responses never advance it. */
export function NewHeadlines(props: { baseline?: string; base: string }) {
  return <HeadlinesSession key={JSON.stringify(props)} {...props} />;
}

function HeadlinesSession({
  baseline,
  base,
}: {
  baseline?: string;
  base: string;
}) {
  const [count, setCount] = useState(0);
  const [phase, setPhase] = useState<Phase>("watching");
  const [notice, setNotice] = useState("");
  const [recoverable, setRecoverable] = useState(true);
  const recover = useRef<(() => void) | undefined>(undefined);
  const stop = useRef<(() => void) | undefined>(undefined);

  useEffect(() => {
    let alive = true;
    let generation = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let controller: AbortController | undefined;
    let inFlight = false;
    let since = baseline ?? "initial";
    let recovering = false;
    let halted = false;
    let failures = 0;
    let nextDue = Date.now() + INTERVAL + jitter();
    let recoveryDue = 0;
    const clear = () => {
      generation++;
      clearTimeout(timer);
      controller?.abort();
      controller = undefined;
      inFlight = false;
    };
    const schedule = () => {
      clearTimeout(timer);
      if (!alive || document.visibilityState !== "visible") return;
      if (halted) {
        if (recoveryDue > 0) {
          const delay = Math.max(recoveryDue - Date.now(), readBlockedMs());
          if (delay > 0)
            timer = setTimeout(schedule, Math.min(delay, 2147483647));
          else setRecoverable(true);
        }
        return;
      }
      const delay = Math.max(0, nextDue - Date.now(), readBlockedMs());
      // Large Retry-After values are revisited without overflowing browser timers.
      timer = setTimeout(
        () => {
          if (Math.max(nextDue - Date.now(), readBlockedMs()) > 0) schedule();
          else void poll();
        },
        Math.min(delay, 2147483647),
      );
    };
    const poll = async () => {
      if (
        !alive ||
        halted ||
        inFlight ||
        document.visibilityState !== "visible"
      )
        return;
      inFlight = true;
      nextDue = Date.now() + INTERVAL;
      controller = new AbortController();
      const ticket = ++generation;
      try {
        const result = await createApiClient().request("updates", {
          query: { since },
          signal: controller.signal,
        });
        if (!alive || ticket !== generation) return;
        const { new_count, version } = result.body.data;
        if (
          !Number.isSafeInteger(new_count) ||
          new_count < 0 ||
          !version ||
          version.length > 4096 ||
          /[\u0000-\u0020\u007f]/.test(version) ||
          (since === "initial" && new_count !== 0)
        )
          throw new ApiError("contract");
        failures = 0;
        if (recovering) {
          // Recovery establishes no displayed-feed history: require full navigation.
          recovering = false;
          halted = true;
          setPhase("recovered");
          setCount(0);
          setNotice(
            "Update checks are ready. Refresh headlines to replace this feed and its baseline.",
          );
        } else {
          // Only an explicit initial baseline may be adopted without changing rows.
          if (since === "initial") since = version;
          setCount(new_count);
          setNotice("");
        }
        nextDue = Date.now() + INTERVAL + jitter();
      } catch (error) {
        if (!alive || ticket !== generation) return;
        const failure =
          error instanceof ApiError ? error : new ApiError("network");
        if (failure.kind === "aborted") return;
        if (
          (failure.status === 400 &&
            failure.problem?.code === "invalid_update_version") ||
          failure.kind === "contract" ||
          failure.status === 422 ||
          failure.status === 404
        ) {
          halted = true;
          recovering = false;
          setPhase("recover");
          setRecoverable(true);
          setNotice(
            "Update history is unavailable or has expired. Restart update checks or refresh headlines.",
          );
        } else {
          failures = Math.min(failures + 1, 4);
          const delay = Math.max(
            INTERVAL * 2 ** failures,
            (failure.retryAfterSeconds ?? 0) * 1000,
          );
          if (failure.status === 429 || failure.status === 503)
            blockReadRequests(Math.max(failure.retryAfterSeconds ?? 5, 5));
          nextDue = Date.now() + delay + jitter();
          setNotice(
            "Update checks are delayed. Your displayed headlines have been kept.",
          );
          if (recovering) {
            recovering = false;
            halted = true;
            recoveryDue = nextDue;
            setPhase("recover");
            setRecoverable(false);
          }
        }
      } finally {
        if (alive && ticket === generation) {
          inFlight = false;
          controller = undefined;
          schedule();
        }
      }
    };
    const visibility = () => {
      clear();
      // One resume read at most, with jitter; no catch-up loop for missed intervals.
      if (document.visibilityState === "visible") {
        nextDue = Math.max(nextDue, Date.now() + jitter());
        if (recovering) {
          recovering = false;
          halted = true;
          setPhase("recover");
        }
        schedule();
      }
    };
    recover.current = () => {
      if (
        !alive ||
        inFlight ||
        document.visibilityState !== "visible" ||
        Math.max(readBlockedMs(), recoveryDue - Date.now()) > 0
      )
        return;
      clear();
      halted = false;
      recovering = true;
      recoveryDue = 0;
      since = "initial";
      setPhase("recovering");
      setNotice(
        "Restarting update checks. Your displayed headlines have been kept.",
      );
      void poll();
    };
    stop.current = () => {
      halted = true;
      clear();
      setPhase("refreshing");
      setNotice("Refreshing headlines.");
    };
    document.addEventListener("visibilitychange", visibility);
    schedule();
    return () => {
      alive = false;
      clear();
      recover.current = undefined;
      stop.current = undefined;
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [baseline]);

  return (
    <aside
      className="new-headlines"
      aria-label="New headlines across all categories"
    >
      <div aria-live="polite" aria-atomic="true">
        {count > 0 && (
          <p>
            {count} new {count === 1 ? "headline" : "headlines"} across all
            categories
          </p>
        )}
        {notice && <p>{notice}</p>}
      </div>
      {/* Native document navigation replaces both sections, cursors and baseline.
          It also works without scripts, including when already on the first page. */}
      <a
        className="text-action"
        href={base}
        onClick={(event) => {
          if (
            !event.ctrlKey &&
            !event.metaKey &&
            !event.shiftKey &&
            !event.altKey &&
            event.button === 0
          )
            stop.current?.();
        }}
      >
        Refresh headlines
      </a>
      {(phase === "recover" ||
        phase === "recovering" ||
        phase === "recovered") && (
        <button
          type="button"
          className="text-action"
          aria-disabled={phase !== "recover" || !recoverable}
          onClick={() => {
            if (phase === "recover" && recoverable) recover.current?.();
          }}
        >
          Restart update checks
        </button>
      )}
    </aside>
  );
}
