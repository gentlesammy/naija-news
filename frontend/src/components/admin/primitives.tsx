"use client";

import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { ApiError } from "@/lib/api/client";

export function AdminLink({
  href,
  children,
  current,
}: {
  href: string;
  children: ReactNode;
  current?: boolean;
}) {
  // Use a new document when crossing sections so the framework receives a new nonce.
  return (
    <a href={href} aria-current={current ? "page" : undefined}>
      {children}
    </a>
  );
}

export function Heading({
  children,
  focus = false,
  id,
}: {
  children: ReactNode;
  focus?: boolean;
  id?: string;
}) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (focus) ref.current?.focus();
  }, [focus]);
  return (
    <h1 ref={ref} tabIndex={focus ? -1 : undefined} id={id}>
      {children}
    </h1>
  );
}

export function problemText(error: unknown, proof = false): string {
  if (error instanceof ApiError) {
    switch (error.status) {
      case 400:
      case 422:
        return "Check the information you entered and try again.";
      case 401:
        return proof
          ? "Sign-in could not be verified. Check your details or restart."
          : "Your session could not be verified. Sign in again.";
      case 403:
        return proof
          ? "This sign-in or setup request could not be verified. Restart to continue."
          : "Permission or verification has changed. Check your session before trying again.";
      case 409:
        return "This change conflicts with the current account state. The last active owner must keep access. Review the current account before trying again.";
      case 429:
        return "Too many attempts. Wait before trying again.";
    }
  }
  return "The request could not be confirmed. Check the current state before trying again.";
}

export function useAdminAction(proof = false) {
  const inFlight = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [remaining, setRemaining] = useState(0);
  const deadline = useRef(0);

  useEffect(
    () => () => {
      inFlight.current?.abort();
      inFlight.current = null;
    },
    [],
  );
  useEffect(() => {
    if (!remaining) return;
    const timer = window.setTimeout(
      () =>
        setRemaining(
          Math.max(0, Math.ceil((deadline.current - Date.now()) / 1000)),
        ),
      1000,
    );
    return () => window.clearTimeout(timer);
  }, [remaining]);

  const run = useCallback(
    async (
      task: (signal: AbortSignal) => Promise<void>,
      onError?: (cause: unknown, signal: AbortSignal) => Promise<void> | void,
    ) => {
      if (inFlight.current || deadline.current > Date.now()) return;
      const flight = new AbortController();
      inFlight.current = flight;
      setBusy(true);
      setError("");
      try {
        await task(flight.signal);
      } catch (cause) {
        if (flight.signal.aborted) return;
        if (
          cause instanceof ApiError &&
          (cause.status === 429 || cause.retryAfterSeconds !== undefined)
        ) {
          const seconds = Math.min(
            86400,
            Math.max(1, cause.retryAfterSeconds ?? 60),
          );
          deadline.current = Date.now() + seconds * 1000;
          setRemaining(seconds);
        }
        setError(problemText(cause, proof));
        await onError?.(cause, flight.signal);
      } finally {
        if (inFlight.current === flight) {
          inFlight.current = null;
          setBusy(false);
        }
      }
    },
    [proof],
  );
  return {
    run,
    error,
    setError,
    busy,
    remaining,
    blocked: busy || remaining > 0,
  };
}

export function Feedback({
  error,
  remaining = 0,
  busy = false,
}: {
  error: string;
  remaining?: number;
  busy?: boolean;
}) {
  return (
    <>
      {error && (
        <p className="admin-error" role="alert">
          {error}
          {remaining > 0 && " Retry is temporarily unavailable."}
        </p>
      )}
      {remaining > 0 && (
        <p aria-hidden="true" className="admin-note">
          Try again in {remaining}s.
        </p>
      )}
      {busy && (
        <p role="status" className="admin-note">
          Checking…
        </p>
      )}
    </>
  );
}

export function values(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  form.querySelectorAll<HTMLInputElement>("[data-clear]").forEach((field) => {
    field.value = "";
  });
  return (field: string) => String(data.get(field) ?? "");
}

export function suspendAdminView() {
  const main = document.getElementById("admin-main");
  main?.setAttribute("hidden", "");
  main?.querySelectorAll<HTMLInputElement>("[data-clear]").forEach((field) => {
    field.value = "";
  });
}

export function CodeField({ id = "admin-code" }: { id?: string }) {
  return (
    <label htmlFor={id}>
      Authenticator code
      <input
        id={id}
        name="code"
        type="text"
        inputMode="numeric"
        autoComplete="one-time-code"
        pattern="[0-9]{6}"
        maxLength={6}
        required
        data-clear
      />
    </label>
  );
}

export function OneTime({
  title,
  children,
  onClose,
}: {
  title: string;
  children: ReactNode;
  onClose: (dismissed: boolean) => void;
}) {
  const dismiss = useRef(onClose);
  useEffect(() => {
    dismiss.current = onClose;
  }, [onClose]);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
    const clear = () => dismiss.current(false);
    const timer = window.setTimeout(clear, 120_000);
    window.addEventListener("pagehide", clear);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("pagehide", clear);
    };
  }, []);
  return (
    <section className="admin-once" aria-labelledby="admin-once-title">
      <h2 id="admin-once-title" ref={heading} tabIndex={-1}>
        {title}
      </h2>
      {children}
      <p>Save this privately. It will only be shown once.</p>
      <button type="button" onClick={() => onClose(true)}>
        Done
      </button>
    </section>
  );
}

export function RecoveryCodes({
  codes,
  onClose,
}: {
  codes: string[];
  onClose: (dismissed: boolean) => void;
}) {
  return (
    <OneTime title="Recovery codes" onClose={onClose}>
      <p>
        Each code works once. Keep the set somewhere you can reach if you lose
        your authenticator.
      </p>
      <ol className="admin-codes">
        {codes.map((code) => (
          <li key={code}>
            <code>{code}</code>
          </li>
        ))}
      </ol>
    </OneTime>
  );
}

export function Confirmation({
  title,
  detail,
  cancel,
  accept,
}: {
  title: string;
  detail: string;
  cancel: () => void;
  accept: () => void;
}) {
  const label = useId();
  const description = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const cancelButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const element = dialog.current;
    const previous = document.activeElement;
    element?.showModal();
    cancelButton.current?.focus();
    return () => {
      element?.close();
      if (previous instanceof HTMLElement && previous.isConnected)
        previous.focus();
    };
  }, []);
  return (
    <dialog
      ref={dialog}
      className="admin-dialog"
      aria-labelledby={label}
      aria-describedby={description}
      onCancel={(event) => {
        event.preventDefault();
        cancel();
      }}
    >
      <h2 id={label}>{title}</h2>
      <p id={description}>{detail}</p>
      <div className="admin-actions">
        <button
          type="button"
          ref={cancelButton}
          className="admin-secondary"
          onClick={cancel}
        >
          Cancel
        </button>
        <button type="button" onClick={accept}>
          Confirm
        </button>
      </div>
    </dialog>
  );
}

export function adminDate(value: string) {
  return (
    new Intl.DateTimeFormat("en-NG", {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: "Africa/Lagos",
    }).format(new Date(value)) + " WAT"
  );
}
