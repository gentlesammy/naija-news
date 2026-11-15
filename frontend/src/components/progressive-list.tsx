"use client";

import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import Link from "next/link";
import { ApiError } from "@/lib/api/client";
import {
  blockQueryRequests,
  queryBlockedMs,
  queryStartDelay,
  reserveQueryStart,
  blockReadRequests,
  readBlockedMs,
} from "@/lib/api/query-gate";
import {
  appendPage,
  fetchListPage,
  listHref,
  uniqueRows,
  MAX_RETAINED_PAGES,
  MAX_RETAINED_ARTICLES,
  MAX_RETAINED_STORIES,
  type ListPage,
  type ListScope,
} from "@/lib/news/pagination";
import { HeadlineList, StoryList } from "./headline-list";

const subscribe = () => () => undefined;
const clientSnapshot = () => true;
const serverSnapshot = () => false;
type Props = {
  scope: ListScope;
  initial: ListPage;
  base: string;
  cursor?: string;
  otherCursor?: string;
  now: number;
  id: string;
  title: string;
  emptyTitle?: string;
  navigationLabel?: string;
};
type Phase = "idle" | "loading" | "error" | "restart" | "limit" | "cooldown";
export function ProgressiveList(props: Props) {
  // Server navigation/refresh owns a new traversal; density re-renders do not.
  const identity = JSON.stringify([
    props.scope,
    props.cursor,
    props.initial.meta.next_cursor,
    props.now,
    props.initial.data.map((row) => row.id),
  ]);
  return <ListSession key={identity} {...props} />;
}
function ListSession({
  scope,
  initial,
  base,
  cursor,
  otherCursor,
  now,
  id,
  title,
  emptyTitle,
  navigationLabel,
}: Props) {
  const enhanced = useSyncExternalStore(
    subscribe,
    clientSnapshot,
    serverSnapshot,
  );
  const [page, setPage] = useState<ListPage>(() =>
    initial.kind === "articles"
      ? { ...initial, data: uniqueRows([], initial.data) }
      : { ...initial, data: uniqueRows([], initial.data) },
  );
  const [phase, setPhase] = useState<Phase>("idle");
  const [message, setMessage] = useState("");
  const [pages, setPages] = useState(1);
  const inFlight = useRef(false);
  const generation = useRef(0);
  const controller = useRef<AbortController | undefined>(undefined);
  const reminder = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const consumed = useRef(new Set(cursor ? [cursor] : []));
  const regionId = useId();
  const statusId = useId();
  const cancel = useCallback(() => {
    generation.current++;
    inFlight.current = false;
    controller.current?.abort();
    clearTimeout(reminder.current);
  }, []);
  useEffect(() => cancel, [cancel]);
  const cap =
    page.kind === "stories" ? MAX_RETAINED_STORIES : MAX_RETAINED_ARTICLES;
  const atBound = pages >= MAX_RETAINED_PAGES || page.data.length >= cap;
  const stopped =
    phase === "restart" || phase === "limit" || atBound || !page.meta.has_more;
  const wait = (delay: number) => {
    setPhase("cooldown");
    setMessage(
      "Please wait " +
        Math.ceil(delay / 1000) +
        " seconds before trying Load more again.",
    );
    clearTimeout(reminder.current);
    if (delay <= 2147483647)
      reminder.current = setTimeout(() => {
        const remaining = Math.max(
          readBlockedMs(),
          scope.kind === "search"
            ? Math.max(queryBlockedMs(), queryStartDelay())
            : 0,
        );
        if (remaining > 0) {
          wait(remaining);
          return;
        }
        setPhase("error");
        setMessage("You can try Load more again. No automatic retry was sent.");
      }, delay);
  };
  const navigate = () => {
    cancel();
    setPhase("idle");
    setMessage("Loading stopped for page navigation.");
  };
  const load = async () => {
    if (
      inFlight.current ||
      stopped ||
      phase === "loading" ||
      phase === "cooldown"
    )
      return;
    const delay = Math.max(
      readBlockedMs(),
      scope.kind === "search"
        ? Math.max(queryBlockedMs(), queryStartDelay())
        : 0,
    );
    if (delay > 0) {
      wait(delay);
      return;
    }
    const nextCursor = page.meta.next_cursor;
    if (!nextCursor || consumed.current.has(nextCursor)) {
      setPhase("restart");
      setMessage(
        "This page sequence cannot continue. Restart from the first page.",
      );
      return;
    }
    inFlight.current = true;
    const ticket = ++generation.current;
    controller.current = new AbortController();
    if (scope.kind === "search") reserveQueryStart();
    setPhase("loading");
    setMessage(
      "Loading more " +
        (page.kind === "stories" ? "stories" : "reports") +
        "...",
    );
    try {
      const incoming = await fetchListPage(
        scope,
        nextCursor,
        controller.current.signal,
      );
      if (ticket !== generation.current) return;
      if (
        incoming.meta.has_more &&
        (incoming.meta.next_cursor === nextCursor ||
          consumed.current.has(incoming.meta.next_cursor!))
      )
        throw new ApiError("contract");
      const merged = appendPage(page, incoming);
      if (merged.data.length > cap) {
        setPhase("limit");
        setMessage(
          "This view has reached its reading limit. Open the next page to continue without discarding reports.",
        );
        return;
      }
      const added = merged.data.length - page.data.length;
      consumed.current.add(nextCursor);
      setPage(merged);
      setPages(pages + 1);
      setPhase("idle");
      setMessage(
        added +
          " additional " +
          (page.kind === "stories" ? "stories" : "reports") +
          " loaded. " +
          merged.data.length +
          " displayed." +
          (!merged.meta.has_more ? " End of this list." : ""),
      );
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      if (error.status === 429 || error.status === 503) {
        const seconds =
          error.retryAfterSeconds ?? (error.status === 429 ? 60 : 5);
        blockReadRequests(seconds);
        if (scope.kind === "search") blockQueryRequests(seconds);
      }
      if (ticket !== generation.current || error.kind === "aborted") return;
      if (
        error.problem?.code === "invalid_cursor" ||
        error.status === 404 ||
        error.status === 400 ||
        error.kind === "contract"
      ) {
        setPhase("restart");
        setMessage(
          "This list has expired, changed or cannot be continued safely. Restart from the first page. Your displayed reports have been kept.",
        );
      } else if (error.status === 429 || error.status === 503)
        wait(readBlockedMs());
      else {
        setPhase("error");
        setMessage(
          "More reports could not be loaded. Your displayed reports are unchanged. Try Load more again.",
        );
      }
    } finally {
      if (ticket === generation.current) inFlight.current = false;
    }
  };
  return (
    <div className="progressive-list">
      <div id={regionId} aria-busy={phase === "loading"}>
        {page.kind === "stories" ? (
          <StoryList id={id} title={title} stories={page.data} now={now} />
        ) : (
          <HeadlineList
            id={id}
            title={title}
            articles={page.data}
            now={now}
            emptyTitle={emptyTitle}
            countLabel={pages > 1 ? page.data.length + " displayed" : undefined}
          />
        )}
      </div>
      <nav
        className="page-navigation"
        aria-label={navigationLabel ?? title + " pages"}
      >
        {enhanced && initial.meta.has_more && (
          <button
            type="button"
            className="load-more-button"
            aria-controls={regionId}
            aria-describedby={statusId}
            aria-disabled={
              phase === "loading" || phase === "cooldown" || stopped
            }
            onClick={() => {
              void load();
            }}
          >
            Load more
          </button>
        )}
        {page.meta.has_more && page.meta.next_cursor && phase !== "restart" && (
          <Link
            prefetch={false}
            href={listHref(scope, base, page.meta.next_cursor, otherCursor)}
            aria-disabled={phase === "loading" || phase === "cooldown"}
            onClick={(event) => {
              if (phase === "loading" || phase === "cooldown")
                event.preventDefault();
              else navigate();
            }}
          >
            Next page
          </Link>
        )}
        {(cursor || phase === "restart" || phase === "limit" || atBound) && (
          <Link
            prefetch={false}
            href={listHref(scope, base, undefined, otherCursor)}
            onClick={() => navigate()}
          >
            {phase === "restart"
              ? "Restart from the first page"
              : "Back to the first page"}
          </Link>
        )}
        {!page.meta.has_more && <span>End of this list</span>}
      </nav>
      {(initial.meta.has_more || message) && (
        <p
          id={statusId}
          role="status"
          aria-live="polite"
          aria-atomic="true"
          className="pagination-status"
        >
          {atBound && page.meta.has_more
            ? message +
              " Reading limit reached. Use Next page to continue in a fresh view."
            : message}
        </p>
      )}
    </div>
  );
}
