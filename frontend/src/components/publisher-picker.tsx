"use client";
import {
  useEffect,
  useCallback,
  useId,
  useRef,
  useState,
  useSyncExternalStore,
  type KeyboardEvent,
} from "react";
import { ApiError, createApiClient } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { validQueryText } from "@/lib/news/search-state";
import {
  blockQueryRequests,
  queryBlockedMs,
  queryStartDelay,
  reserveQueryStart,
} from "@/lib/api/query-gate";

type Publisher = components["schemas"]["Publisher"];
const subscribe = () => () => undefined;
const clientSnapshot = () => true;
const serverSnapshot = () => false;
export function PublisherPicker({
  initialPublisher = "",
  retryAfterSeconds,
}: {
  initialPublisher?: string;
  retryAfterSeconds?: number;
}) {
  const enhanced = useSyncExternalStore(
    subscribe,
    clientSnapshot,
    serverSnapshot,
  );
  const id = useId();
  const [publisher, setPublisher] = useState(initialPublisher);
  const [query, setQuery] = useState("");
  const [options, setOptions] = useState<Publisher[]>([]);
  const [active, setActive] = useState(-1);
  const [message, setMessage] = useState(
    retryAfterSeconds === undefined
      ? "Type at least two characters to find a publisher."
      : `Publisher suggestions paused. Try again in ${retryAfterSeconds} seconds.`,
  );
  const [blocked, setBlocked] = useState(retryAfterSeconds !== undefined);
  const [canRetry, setCanRetry] = useState(false);
  const version = useRef(0);
  const focused = useRef(false);
  const finderInput = useRef<HTMLInputElement>(null);
  const controller = useRef<AbortController | undefined>(undefined);
  const debounce = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const recovery = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const cancel = useCallback(() => {
    version.current++;
    clearTimeout(debounce.current);
    controller.current?.abort();
  }, []);
  const pause = (delay: number) => {
    setBlocked(true);
    setCanRetry(false);
    setOptions([]);
    setActive(-1);
    setMessage(
      `Publisher suggestions paused. Try again in ${Math.ceil(delay / 1000)} seconds.`,
    );
    clearTimeout(recovery.current);
    if (delay <= 2147483647)
      recovery.current = setTimeout(() => {
        if (queryBlockedMs() > 0) {
          pause(queryBlockedMs());
          return;
        }
        setCanRetry(true);
        setMessage("Publisher suggestions can be retried now.");
      }, delay);
  };
  useEffect(() => {
    if (retryAfterSeconds !== undefined) {
      blockQueryRequests(retryAfterSeconds);
      const delay = queryBlockedMs();
      if (delay <= 2147483647)
        recovery.current = setTimeout(() => {
          setCanRetry(true);
          setMessage("Publisher suggestions can be retried now.");
        }, delay);
    }
    return () => {
      cancel();
      clearTimeout(recovery.current);
    };
  }, [retryAfterSeconds, cancel]);
  useEffect(() => {
    if (active >= 0)
      document
        .getElementById(id + "-option-" + active)
        ?.scrollIntoView?.({ block: "nearest" });
  }, [active, id]);
  const run = async (text: string, ticket: number) => {
    if (ticket !== version.current || !focused.current) return;
    if (queryBlockedMs() > 0) {
      pause(queryBlockedMs());
      return;
    }
    if (queryStartDelay() > 0) {
      debounce.current = setTimeout(() => {
        void run(text, ticket);
      }, queryStartDelay());
      return;
    }
    reserveQueryStart();
    controller.current = new AbortController();
    setBlocked(false);
    setCanRetry(false);
    setMessage("Finding publishers...");
    try {
      const result = await createApiClient().request("publishers", {
        query: { q: text, limit: 5 },
        signal: controller.current.signal,
      });
      if (ticket !== version.current || !focused.current) return;
      setOptions(result.body.data);
      setActive(-1);
      setMessage(
        result.body.data.length
          ? `${result.body.data.length} publisher suggestions. Use the arrow keys and Enter to select.`
          : "No matching publishers. Try another name or enter a known short name above.",
      );
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      if (error.status === 429 || error.status === 503)
        blockQueryRequests(
          error.retryAfterSeconds ?? (error.status === 429 ? 60 : 5),
        );
      if (
        ticket !== version.current ||
        !focused.current ||
        error.kind === "aborted"
      )
        return;
      setOptions([]);
      setActive(-1);
      if (error.status === 429 || error.status === 503)
        pause(Math.max(queryBlockedMs(), queryStartDelay()));
      else {
        setCanRetry(true);
        setMessage(
          error.status === 400
            ? "Check the publisher name and try again."
            : "Publisher suggestions are unavailable. You can still enter a known publisher short name.",
        );
      }
    }
  };
  const change = (value: string) => {
    cancel();
    setQuery(value);
    setOptions([]);
    setActive(-1);
    setCanRetry(false);
    if (queryBlockedMs() > 0) {
      pause(queryBlockedMs());
      return;
    }
    setBlocked(false);
    if (!validQueryText(value)) {
      setMessage("Enter 2 to 200 characters to find a publisher.");
      return;
    }
    setMessage("Waiting to find publishers...");
    const ticket = version.current;
    debounce.current = setTimeout(
      () => {
        void run(value, ticket);
      },
      Math.max(400, queryStartDelay()),
    );
  };
  const choose = (item: Publisher) => {
    cancel();
    setPublisher(item.slug);
    setQuery(item.name);
    setOptions([]);
    setActive(-1);
    setMessage(`Publisher selected: ${item.name}.`);
  };
  const close = () => {
    cancel();
    setOptions([]);
    setActive(-1);
    setMessage("Suggestions closed. Type to find publishers again.");
  };
  const keys = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      close();
      setMessage("Suggestions closed.");
    }
    if (["ArrowDown", "ArrowUp"].includes(event.key) && options.length) {
      event.preventDefault();
      setActive((current) =>
        event.key === "ArrowDown"
          ? (current + 1) % options.length
          : current <= 0
            ? options.length - 1
            : current - 1,
      );
    }
    if (event.key === "Enter") {
      event.preventDefault();
      if (active >= 0 && options[active]) choose(options[active]);
      else
        setMessage(
          "Choose a suggestion or enter a publisher short name above.",
        );
    }
  };
  return (
    <div className="publisher-picker">
      <label htmlFor={`${id}-filter`}>Publisher (optional)</label>
      <input
        id={`${id}-filter`}
        name="publisher"
        value={publisher}
        onChange={(event) => setPublisher(event.target.value)}
        aria-describedby={`${id}-hint`}
        placeholder="e.g. punch"
        autoComplete="off"
      />
      <p id={`${id}-hint`} className="field-hint">
        Enter a publisher short name, or use Find publisher when available.
      </p>
      {enhanced && (
        <div className="publisher-finder">
          <label htmlFor={`${id}-query`}>Find publisher by name</label>
          <input
            id={`${id}-query`}
            ref={finderInput}
            role="combobox"
            value={query}
            onChange={(event) => change(event.target.value)}
            onFocus={() => {
              focused.current = true;
            }}
            onBlur={() => {
              focused.current = false;
              close();
            }}
            onKeyDown={keys}
            aria-autocomplete="list"
            aria-expanded={options.length > 0}
            aria-controls={`${id}-options`}
            aria-activedescendant={
              active >= 0 ? `${id}-option-${active}` : undefined
            }
            aria-describedby={`${id}-status`}
            autoComplete="off"
          />
          {options.length > 0 && (
            <ul
              id={`${id}-options`}
              role="listbox"
              aria-label="Publisher suggestions"
            >
              {options.map((item, index) => (
                <li
                  key={item.id}
                  id={`${id}-option-${index}`}
                  role="option"
                  aria-selected={index === active}
                  tabIndex={-1}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => choose(item)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ")
                      choose(item);
                  }}
                >
                  {item.name}
                </li>
              ))}
            </ul>
          )}
          <p id={`${id}-status`} className="field-hint" role="status">
            {message}
          </p>
          {(blocked || canRetry) && (
            <button
              type="button"
              className="retry-button"
              disabled={blocked && !canRetry}
              onClick={() => {
                finderInput.current?.focus();
                change(query);
              }}
            >
              Try suggestions again
            </button>
          )}
        </div>
      )}
    </div>
  );
}
