"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  ApiError,
  createAdminApiClient,
  type AdminBody,
} from "@/lib/api/client";
import { takeInviteFragment, type AdminPage } from "@/lib/admin/routes";
import {
  AdminLink,
  CodeField,
  Feedback,
  Heading,
  RecoveryCodes,
  suspendAdminView,
  values,
  useAdminAction,
} from "./primitives";

type EntryMode = "login" | "invite" | "enrolment" | "recovery";
type Screen =
  | { kind: "entry" }
  | { kind: "totp" }
  | { kind: "setup"; secret: string }
  | { kind: "codes"; codes: string[] }
  | { kind: "done" };

const titles: Record<EntryMode, string> = {
  login: "Admin sign-in",
  invite: "Accept an invitation",
  enrolment: "Set up your authenticator",
  recovery: "Recover admin access",
};

export function AdminEntry({
  mode,
  destination,
}: {
  mode: EntryMode;
  destination: AdminPage;
}) {
  const [api] = useState(createAdminApiClient);
  const [screen, setScreen] = useState<Screen>({ kind: "entry" });
  const [inviteProof, setInviteProof] = useState("");
  const [ready, setReady] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  const capturedProof = useRef<string | undefined>(undefined);
  const action = useAdminAction(true);
  const { run, setError } = action;

  const initialize = useCallback(
    () =>
      void run(async (signal) => {
        try {
          await api.request("me", { signal });
          setSignedIn(true);
        } catch (error) {
          if (!(error instanceof ApiError) || error.status !== 401) throw error;
          await api.csrf({ signal });
          setSignedIn(false);
        }
        setReady(true);
      }),
    [api, run],
  );

  useEffect(() => {
    if (mode === "invite")
      capturedProof.current ??= takeInviteFragment(
        window.location,
        window.history,
      );
    let mounted = true;
    if (capturedProof.current)
      void Promise.resolve().then(() => {
        if (mounted) setInviteProof(capturedProof.current ?? "");
      });
    initialize();
    const clear = () => {
      suspendAdminView();
      api.clear();
      capturedProof.current = "";
      setInviteProof("");
      setScreen({ kind: "entry" });
      setReady(false);
    };
    window.addEventListener("pagehide", clear);
    const restore = (event: PageTransitionEvent) => {
      if (event.persisted) window.location.reload();
    };
    window.addEventListener("pageshow", restore);
    return () => {
      mounted = false;
      window.removeEventListener("pagehide", clear);
      window.removeEventListener("pageshow", restore);
    };
  }, [api, initialize, mode]);

  useEffect(() => {
    const kind = screen.kind;
    if (kind !== "setup" && kind !== "totp") return;
    const timer = window.setTimeout(
      () => {
        api.clear();
        setScreen({ kind: "entry" });
        setReady(false);
        setError(
          "This verification expired. Check the connection to start again.",
        );
      },
      kind === "totp" ? 300_000 : 600_000,
    );
    return () => window.clearTimeout(timer);
  }, [api, screen.kind, setError]);

  function submitEntry(event: FormEvent<HTMLFormElement>) {
    const input = values(event);
    capturedProof.current = "";
    setInviteProof("");
    void action.run(async (signal) => {
      let response: AdminBody<"login">;
      switch (mode) {
        case "login":
          response = await api.request("login", {
            body: { email: input("email"), password: input("password") },
            signal,
          });
          break;
        case "invite":
          response = await api.request("accept", {
            path: { token: input("token") },
            body: { password: input("password") },
            signal,
          });
          break;
        case "enrolment":
          response = await api.request("start", {
            body: { token: input("token"), password: input("password") },
            signal,
          });
          break;
        case "recovery":
          response = await api.request("recovery", {
            body: {
              email: input("email"),
              password: input("password"),
              code: input("recovery"),
            },
            signal,
          });
          break;
      }
      const result = response.data;
      if (mode === "login" && result.state === "password")
        setScreen({ kind: "totp" });
      else if (
        mode !== "login" &&
        result.secret &&
        (mode === "enrolment"
          ? ["bootstrap", "recovery"].includes(result.state)
          : result.state === mode)
      ) {
        setInviteProof("");
        setScreen({ kind: "setup", secret: result.secret });
      } else throw new ApiError("contract");
    });
  }

  function submitCode(event: FormEvent<HTMLFormElement>) {
    const input = values(event);
    void action.run(async (signal) => {
      if (screen.kind === "totp") {
        await api.request("totp", { body: { code: input("code") }, signal });
        window.location.replace(`/admin/${destination}`);
      } else if (screen.kind === "setup") {
        const result = await api.request("confirm", {
          body: { code: input("code") },
          signal,
        });
        setScreen({ kind: "codes", codes: result.data.recovery_codes });
      }
    });
  }

  function restart() {
    void action.run(async (signal) => {
      await api.request("logout", { body: {}, signal });
      setScreen({ kind: "entry" });
      capturedProof.current = "";
      setInviteProof("");
      await api.csrf({ signal });
      setSignedIn(false);
    });
  }

  if (screen.kind === "done")
    return (
      <section className="admin-card">
        <Heading focus>Authenticator set up</Heading>
        <p>Sign in with your password and a new authenticator code.</p>
        <AdminLink href="/admin/login">Go to sign-in</AdminLink>
      </section>
    );
  if (screen.kind === "codes")
    return (
      <div className="admin-card">
        <Heading>Setup complete</Heading>
        <RecoveryCodes
          codes={screen.codes}
          onClose={() => setScreen({ kind: "done" })}
        />
      </div>
    );
  return (
    <section className="admin-card admin-entry">
      <Heading key={screen.kind} focus={screen.kind !== "entry"}>
        {screen.kind === "totp"
          ? "Verify your sign-in"
          : screen.kind === "setup"
            ? "Confirm your authenticator"
            : titles[mode]}
      </Heading>
      {!ready && action.error && (
        <button type="button" onClick={initialize} disabled={action.blocked}>
          Check connection
        </button>
      )}
      <noscript>
        <p>Enable JavaScript to use the admin sign-in.</p>
      </noscript>
      {ready && signedIn && (
        <>
          <p>You are already signed in.</p>
          <div className="admin-actions">
            <AdminLink href={`/admin/${destination}`}>
              Continue to admin
            </AdminLink>
            <button onClick={restart} type="button" disabled={action.blocked}>
              Sign out
            </button>
          </div>
        </>
      )}
      {ready && !signedIn && screen.kind === "entry" && (
        <>
          <form
            key={inviteProof ? "from-email" : "manual"}
            onSubmit={submitEntry}
            method="post"
          >
            {(mode === "login" || mode === "recovery") && (
              <label>
                Email address
                <input
                  name="email"
                  type="email"
                  autoComplete="username"
                  maxLength={254}
                  required
                />
              </label>
            )}
            {(mode === "invite" || mode === "enrolment") && (
              <label>
                {mode === "invite" ? "Invitation code" : "Setup code"}
                <input
                  name="token"
                  type="password"
                  autoComplete="off"
                  maxLength={43}
                  pattern={"[A-Za-z0-9_\\-]{43}"}
                  defaultValue={inviteProof}
                  required
                  data-clear
                />
              </label>
            )}
            <label>
              {mode === "invite" ? "Choose a password" : "Password"}
              <input
                name="password"
                type="password"
                autoComplete={
                  mode === "invite" ? "new-password" : "current-password"
                }
                minLength={mode === "invite" ? 12 : 1}
                maxLength={256}
                pattern={mode === "invite" ? ".{12,128}" : ".{1,128}"}
                required
                data-clear
              />
            </label>
            {mode === "recovery" && (
              <label>
                Recovery code
                <input
                  name="recovery"
                  type="password"
                  autoComplete="off"
                  pattern="[0-9a-f]{32}"
                  maxLength={32}
                  required
                  data-clear
                />
              </label>
            )}
            <button type="submit" disabled={action.blocked}>
              Continue
            </button>
          </form>
          <nav className="admin-entry-links" aria-label="Other sign-in options">
            {mode !== "login" && (
              <AdminLink href="/admin/login">Sign in</AdminLink>
            )}
            {mode !== "invite" && (
              <AdminLink href="/admin/invite">Accept an invitation</AdminLink>
            )}
            {mode !== "enrolment" && (
              <AdminLink href="/admin/enrolment">Use a setup code</AdminLink>
            )}
            {mode !== "recovery" && (
              <AdminLink href="/admin/recovery">Use a recovery code</AdminLink>
            )}
          </nav>
        </>
      )}
      {ready &&
        !signedIn &&
        (screen.kind === "totp" || screen.kind === "setup") && (
          <>
            {screen.kind === "setup" && (
              <div className="admin-once">
                <p>
                  Add NaijaNews to your authenticator as a time-based entry.
                  Enter this setup key in the app.
                </p>
                <code>{screen.secret}</code>
              </div>
            )}
            <form onSubmit={submitCode} method="post">
              <CodeField />
              <button type="submit" disabled={action.blocked}>
                {screen.kind === "setup" ? "Confirm setup" : "Sign in"}
              </button>
            </form>
          </>
        )}
      {ready && !signedIn && (screen.kind !== "entry" || action.error) && (
        <button
          type="button"
          className="admin-secondary"
          onClick={restart}
          disabled={action.blocked}
        >
          Restart
        </button>
      )}
      {ready && action.error && (
        <button
          type="button"
          className="admin-secondary"
          onClick={() => window.location.reload()}
          disabled={action.blocked}
        >
          Reload page
        </button>
      )}
      <Feedback {...action} />
    </section>
  );
}
