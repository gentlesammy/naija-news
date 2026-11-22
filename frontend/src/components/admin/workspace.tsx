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
  type AdminOptions,
} from "@/lib/api/client";
import { signInPath, type AdminPage } from "@/lib/admin/routes";
import {
  AdminLink,
  CodeField,
  Confirmation,
  Feedback,
  Heading,
  OneTime,
  RecoveryCodes,
  suspendAdminView,
  adminDate,
  useAdminAction,
  values,
} from "./primitives";
import {
  AccountControls,
  Invitations,
  Sessions,
  Users,
  type Invite,
  type Role,
  type Session,
  type User,
  invitationStatus,
} from "./views";

type Identity = Omit<AdminBody<"me">["data"], "csrf_token">;
type View =
  | { kind: "account" }
  | { kind: "sessions"; rows: Session[] }
  | { kind: "users"; rows: User[]; next: string | null }
  | { kind: "invites"; rows: Invite[]; next: string | null };
type Secret =
  | { kind: "codes"; codes: string[] }
  | { kind: "invite" | "setup"; token: string; expires?: string };
type Intent =
  | { kind: "codes" }
  | { kind: "session"; row: Session; owner?: User }
  | { kind: "invite"; email: string; role: Role; replacement?: Invite }
  | { kind: "revokeInvite"; row: Invite }
  | { kind: "user"; row: User; change: AdminOptions<"manage">["body"] };

const sections: { page: AdminPage; label: string; permission: string }[] = [
  { page: "account", label: "Your account", permission: "account.read_self" },
  { page: "sessions", label: "Your sessions", permission: "session.list_self" },
  { page: "users", label: "Users", permission: "admin.list" },
  { page: "invites", label: "Invitations", permission: "admin.list_invites" },
];
const pageSize = 20;
const maxPages = 100;

function fresh(identity: Identity) {
  return (
    identity.step_up_expires_at !== null &&
    Date.parse(identity.step_up_expires_at) > Date.now()
  );
}

class SelectionChanged extends Error {}

function intentText(intent: Intent) {
  switch (intent.kind) {
    case "codes":
      return [
        "Replace recovery codes",
        "This invalidates every unused recovery code on your account.",
      ];
    case "session":
      return [
        "Revoke session",
        `${intent.row.device || "Unknown device"}${intent.owner ? " for " + intent.owner.email : ""}. ${intent.row.current ? "This signs you out of this browser." : "This signs out that device."}`,
      ];
    case "invite":
      return [
        intent.replacement ? "Reissue invitation" : "Send invitation",
        `Invite ${intent.email} as ${intent.role}. Any previous unused invitation for this address will stop working.`,
      ];
    case "revokeInvite":
      return [
        "Revoke invitation",
        `The invitation for ${intent.row.email} will stop working.`,
      ];
    case "user": {
      if (intent.change.reset_factor)
        return [
          "Reset authenticator",
          `${intent.row.email} will be signed out on all devices and must set up an authenticator before signing in.`,
        ];
      if (intent.change.role)
        return [
          "Change role",
          `${intent.row.email} will become ${intent.change.role} and be signed out on all devices.`,
        ];
      return intent.change.active
        ? [
            "Reactivate account",
            `${intent.row.email} will be able to sign in again if setup is complete.`,
          ]
        : [
            "Deactivate account",
            `${intent.row.email} will be signed out on all devices and lose admin access.`,
          ];
    }
  }
}

export function AdminWorkspace({ page }: { page: AdminPage }) {
  const [api] = useState(createAdminApiClient);
  const [identity, setIdentity] = useState<Identity>();
  const [view, setView] = useState<View>();
  const [trail, setTrail] = useState<(string | undefined)[]>([undefined]);
  const [intent, setIntent] = useState<Intent>();
  const [secret, setSecret] = useState<Secret>();
  const [otherSessions, setOtherSessions] = useState<{
    user: User;
    rows: Session[];
  }>();
  const [message, setMessage] = useState("");
  const [expired, setExpired] = useState(false);
  const [entryPending, setEntryPending] = useState(true);
  const authority = useRef<number | undefined>(undefined);
  const action = useAdminAction();
  const { run } = action;
  const section = sections.find((item) => item.page === page)!;
  const isOwnerSection = page === "users" || page === "invites";

  const clear = useCallback(() => {
    api.clear();
    setIdentity(undefined);
    setView(undefined);
    setOtherSessions(undefined);
    setIntent(undefined);
    setSecret(undefined);
    setTrail([undefined]);
    setMessage("");
  }, [api]);

  const check = useCallback(
    async (signal: AbortSignal) => {
      const { data } = await api.request("me", { signal });
      const next = {
        id: data.id,
        email: data.email,
        role: data.role,
        permissions: data.permissions,
        step_up_expires_at: data.step_up_expires_at,
      };
      if (authority.current !== undefined && authority.current !== next.id) {
        throw new ApiError("problem", 401);
      }
      authority.current = next.id;
      setExpired(false);
      setIdentity(next);
      return next;
    },
    [api],
  );

  const read = useCallback(
    async (cursor: string | undefined, signal: AbortSignal): Promise<View> => {
      switch (page) {
        case "account":
          return { kind: "account" };
        case "sessions":
          return {
            kind: "sessions",
            rows: (await api.request("sessions", { signal })).data,
          };
        case "users": {
          const result = await api.request("users", {
            query: { limit: pageSize, cursor },
            signal,
          });
          return {
            kind: "users",
            rows: result.data,
            next: result.meta.next_cursor,
          };
        }
        case "invites": {
          const result = await api.request("invites", {
            query: { limit: pageSize, cursor },
            signal,
          });
          return {
            kind: "invites",
            rows: result.data,
            next: result.meta.next_cursor,
          };
        }
      }
    },
    [api, page],
  );

  const load = useCallback(
    async (cursor: string | undefined, signal: AbortSignal) => {
      const current = await check(signal);
      setView(
        current.permissions.includes(section.permission) &&
          (!isOwnerSection || fresh(current))
          ? await read(cursor, signal)
          : undefined,
      );
    },
    [check, isOwnerSection, read, section.permission],
  );

  const failure = useCallback(
    (cause: unknown) => {
      clear();
      if (cause instanceof ApiError && cause.status === 401)
        window.location.replace(signInPath(page));
    },
    [clear, page],
  );

  useEffect(() => {
    void run(async (signal) => {
      try {
        await load(undefined, signal);
      } finally {
        if (!signal.aborted) setEntryPending(false);
      }
    }, failure);
    const restore = (event: PageTransitionEvent) => {
      if (event.persisted) window.location.reload();
    };
    const exit = () => {
      suspendAdminView();
      clear();
    };
    window.addEventListener("pagehide", exit);
    window.addEventListener("pageshow", restore);
    return () => {
      window.removeEventListener("pagehide", exit);
      window.removeEventListener("pageshow", restore);
    };
  }, [clear, failure, load, run]);

  useEffect(() => {
    const deadline = identity?.step_up_expires_at;
    if (!identity || !deadline || !fresh(identity)) return;
    const timer = window.setTimeout(
      () => {
        setExpired(true);
        setIntent(undefined);
        setSecret(undefined);
        setOtherSessions(undefined);
        if (isOwnerSection) {
          setView(undefined);
          setTrail([undefined]);
        }
      },
      Math.max(0, Date.parse(deadline) - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [identity, isOwnerSection]);

  function act(task: (signal: AbortSignal) => Promise<void>) {
    setMessage("");
    void run(task, failure);
  }

  async function verify(
    permission: string,
    stepUp: boolean,
    signal: AbortSignal,
  ) {
    const current = await check(signal);
    if (
      !current.permissions.includes(permission) ||
      (stepUp && !fresh(current))
    ) {
      throw new ApiError("problem", 403);
    }
  }

  function changePage(nextTrail: (string | undefined)[]) {
    setOtherSessions(undefined);
    act(async (signal) => {
      await load(nextTrail.at(-1), signal);
      setTrail(nextTrail);
    });
  }

  function stepUp(event: FormEvent<HTMLFormElement>) {
    const input = values(event);
    act(async (signal) => {
      await verify("account.step_up", false, signal);
      try {
        await api.request("stepUp", { body: { code: input("code") }, signal });
      } catch (cause) {
        if (!(cause instanceof ApiError) || cause.status !== 401) throw cause;
        await load(trail.at(-1), signal);
        action.setError("The authenticator code could not be verified.");
        return;
      }
      await load(trail.at(-1), signal);
      setMessage("Identity verified.");
    });
  }

  function signOut() {
    act(async (signal) => {
      await verify("session.logout_self", false, signal);
      await api.request("logout", { body: {}, signal });
      clear();
      window.location.replace("/admin/login");
    });
  }

  function changePassword(event: FormEvent<HTMLFormElement>) {
    const input = values(event);
    if (input("password") !== input("confirmation")) {
      action.setError("The new passwords must match.");
      return;
    }
    act(async (signal) => {
      await verify("account.change_password", true, signal);
      await api.request("password", {
        body: {
          current_password: input("current"),
          password: input("password"),
        },
        signal,
      });
      clear();
      window.location.replace("/admin/login");
    });
  }

  async function checkedUser(user: User, signal: AbortSignal) {
    const list = await read(trail.at(-1), signal);
    if (
      list.kind !== "users" ||
      !list.rows.some(
        (row) =>
          row.id === user.id &&
          row.email === user.email &&
          row.status === user.status &&
          row.role === user.role,
      )
    )
      throw new SelectionChanged();
  }

  async function checkedInvite(invite: Invite, signal: AbortSignal) {
    const list = await read(trail.at(-1), signal);
    if (
      list.kind !== "invites" ||
      !list.rows.some(
        (row) =>
          row.id === invite.id &&
          row.email === invite.email &&
          row.role === invite.role &&
          row.expires_at === invite.expires_at &&
          invitationStatus(row) === invitationStatus(invite),
      )
    )
      throw new SelectionChanged();
  }

  function listUserSessions(user: User) {
    act(async (signal) => {
      await verify("admin.list_sessions", true, signal);
      await checkedUser(user, signal);
      const { data } = await api.request("userSessions", {
        path: { user_id: user.id },
        signal,
      });
      setOtherSessions({ user, rows: data });
    });
  }

  function confirm(selection: Intent) {
    setIntent(undefined);
    act(async (signal) => {
      switch (selection.kind) {
        case "codes": {
          await verify("account.recovery_codes", true, signal);
          const { data } = await api.request("codes", { body: {}, signal });
          setSecret({ kind: "codes", codes: data.recovery_codes });
          return;
        }
        case "session": {
          const { row, owner } = selection;
          await verify(
            owner ? "admin.revoke_session" : "session.revoke_self",
            Boolean(owner),
            signal,
          );
          if (owner) await checkedUser(owner, signal);
          const path = { handle: row.id };
          const userPath = owner && { user_id: owner.id };
          const list = userPath
            ? await api.request("userSessions", { path: userPath, signal })
            : await api.request("sessions", { signal });
          if (
            !list.data.some(
              (item) => item.id === row.id && item.current === row.current,
            )
          )
            throw new SelectionChanged();
          if (userPath)
            await api.request("revokeUserSession", {
              path: { ...path, ...userPath },
              body: {},
              signal,
            });
          else await api.request("revokeSession", { path, body: {}, signal });
          if (row.current) {
            clear();
            window.location.replace(signInPath(page));
            return;
          }
          setOtherSessions(undefined);
          setMessage("Session revoked.");
          break;
        }
        case "invite": {
          const { replacement, email, role } = selection;
          await verify("admin.invite", true, signal);
          if (replacement) await checkedInvite(replacement, signal);
          const { data } = await api.request("invite", {
            body: { email, role },
            signal,
          });
          if (!data.token) throw new ApiError("contract");
          setSecret({
            kind: "invite",
            token: data.token,
            expires: data.expires_at,
          });
          setMessage("Invitation created.");
          break;
        }
        case "revokeInvite": {
          await verify("admin.revoke_invite", true, signal);
          await checkedInvite(selection.row, signal);
          if (invitationStatus(selection.row) !== "Pending")
            throw new SelectionChanged();
          await api.request("revokeInvite", {
            path: { invite_id: selection.row.id },
            body: {},
            signal,
          });
          setMessage("Invitation revoked.");
          break;
        }
        case "user": {
          await verify("admin.manage", true, signal);
          await checkedUser(selection.row, signal);
          const { data } = await api.request("manage", {
            path: { user_id: selection.row.id },
            body: selection.change,
            signal,
          });
          if (selection.change.reset_factor) {
            if (!data.token) throw new ApiError("contract");
            setSecret({
              kind: "setup",
              token: data.token,
              expires: data.expires_at,
            });
          }
          if (
            selection.row.id === authority.current &&
            !selection.change.reset_factor
          ) {
            clear();
            window.location.replace(signInPath(page));
            return;
          }
          setOtherSessions(undefined);
          setMessage("Account updated.");
          break;
        }
      }
      // Keep a returned one-time proof available even if a follow-up read would fail.
      if (
        selection.kind === "invite" ||
        (selection.kind === "user" && selection.change.reset_factor)
      ) {
        setView(undefined);
        return;
      }
      await load(trail.at(-1), signal);
    });
  }

  const permitted = (permission: string) =>
    identity?.permissions.includes(permission) ?? false;
  const verified = Boolean(identity && !expired && fresh(identity));
  const ready = identity && permitted(section.permission);
  const needsStepUp =
    ready &&
    !verified &&
    (isOwnerSection ||
      (page === "account" &&
        (permitted("account.change_password") ||
          permitted("account.recovery_codes"))));
  const disabled = action.blocked || !!secret;
  const confirmation = intent && intentText(intent);

  function closeSecret(dismissed: boolean) {
    setSecret(undefined);
    if (isOwnerSection && dismissed) changePage(trail);
  }

  return (
    <div className="admin-workspace">
      {identity && (
        <nav aria-label="Admin sections" className="admin-nav">
          {sections
            .filter((item) => permitted(item.permission))
            .map((item) => (
              <AdminLink
                key={item.page}
                href={`/admin/${item.page}`}
                current={page === item.page}
              >
                {item.label}
              </AdminLink>
            ))}
          {permitted("session.logout_self") && (
            <button
              type="button"
              className="admin-secondary"
              disabled={disabled}
              onClick={signOut}
            >
              Sign out
            </button>
          )}
        </nav>
      )}
      <section className="admin-card" aria-labelledby="workspace-title">
        <Heading id="workspace-title">{section.label}</Heading>
        {entryPending && <p role="status">Checking your session…</p>}
        {!entryPending && !identity && (
          <button
            type="button"
            disabled={disabled}
            onClick={() => changePage([undefined])}
          >
            Check session
          </button>
        )}
        {identity && !ready && (
          <p role="alert">
            Your account does not have permission to access this section.
          </p>
        )}
        {needsStepUp && permitted("account.step_up") && (
          <section className="admin-inset" aria-labelledby="step-up-title">
            <h2 id="step-up-title">Verify your identity</h2>
            <p>Enter a new authenticator code to unlock sensitive actions.</p>
            <form method="post" onSubmit={stepUp}>
              <CodeField id="admin-step-code" />
              <button type="submit" disabled={disabled}>
                Verify
              </button>
            </form>
          </section>
        )}
        <Feedback {...action} />
        {isOwnerSection &&
          ready &&
          verified &&
          !view &&
          !secret &&
          !action.busy && (
            <button
              type="button"
              disabled={disabled}
              onClick={() => changePage(trail)}
            >
              Refresh list
            </button>
          )}
        {message && (
          <p role="status" className="admin-note">
            {message}
          </p>
        )}
        {secret?.kind === "codes" && (
          <RecoveryCodes codes={secret.codes} onClose={closeSecret} />
        )}
        {secret && secret.kind !== "codes" && (
          <OneTime
            title={
              secret.kind === "invite"
                ? "Invitation code"
                : "Authenticator setup code"
            }
            onClose={closeSecret}
          >
            <p>
              {secret.kind === "invite"
                ? "The recipient can enter this code on the invitation page."
                : "The account holder can enter this code on the setup page."}
            </p>
            {secret.expires && <p>Expires {adminDate(secret.expires)}.</p>}
            <code>{secret.token}</code>
          </OneTime>
        )}
        {ready && view?.kind === "account" && (
          <AccountControls
            identity={identity}
            disabled={disabled}
            verified={verified}
            changePassword={changePassword}
            replaceCodes={
              permitted("account.recovery_codes")
                ? () => setIntent({ kind: "codes" })
                : undefined
            }
          />
        )}
        {ready && view?.kind === "sessions" && (
          <Sessions
            rows={view.rows}
            disabled={disabled}
            revoke={
              permitted("session.revoke_self")
                ? (row) => setIntent({ kind: "session", row })
                : undefined
            }
          />
        )}
        {ready && verified && view?.kind === "users" && (
          <>
            <Users
              rows={view.rows}
              disabled={disabled}
              manage={
                permitted("admin.manage")
                  ? (row, change) => setIntent({ kind: "user", row, change })
                  : undefined
              }
              viewSessions={
                permitted("admin.list_sessions") ? listUserSessions : undefined
              }
            />
            {otherSessions && (
              <Sessions
                rows={otherSessions.rows}
                disabled={disabled}
                owner={otherSessions.user}
                close={() => setOtherSessions(undefined)}
                revoke={
                  permitted("admin.revoke_session")
                    ? (row) =>
                        setIntent({
                          kind: "session",
                          row,
                          owner: otherSessions.user,
                        })
                    : undefined
                }
              />
            )}
          </>
        )}
        {ready && verified && view?.kind === "invites" && (
          <Invitations
            rows={view.rows}
            disabled={disabled}
            create={
              permitted("admin.invite")
                ? (email, role, replacement) =>
                    setIntent({ kind: "invite", email, role, replacement })
                : undefined
            }
            revoke={
              permitted("admin.revoke_invite")
                ? (row) => setIntent({ kind: "revokeInvite", row })
                : undefined
            }
          />
        )}
        {ready &&
          verified &&
          view &&
          (view.kind === "users" || view.kind === "invites") && (
            <nav className="admin-actions" aria-label="List pages">
              <button
                type="button"
                className="admin-secondary"
                disabled={disabled || trail.length < 2}
                onClick={() => changePage(trail.slice(0, -1))}
              >
                Previous page
              </button>
              <span>Page {trail.length}</span>
              <button
                type="button"
                className="admin-secondary"
                disabled={
                  disabled ||
                  !view.next ||
                  trail.includes(view.next) ||
                  trail.length >= maxPages
                }
                onClick={() => {
                  if (view.next) changePage([...trail, view.next]);
                }}
              >
                Next page
              </button>
            </nav>
          )}
      </section>
      {intent && confirmation && (
        <Confirmation
          title={confirmation[0]}
          detail={confirmation[1]}
          cancel={() => setIntent(undefined)}
          accept={() => confirm(intent)}
        />
      )}
    </div>
  );
}
