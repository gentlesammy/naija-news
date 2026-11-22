import type { Page, Route } from "@playwright/test";
import type { components } from "../src/lib/api/admin-schema";

type Role = components["schemas"]["AdminIdentityData"]["role"];
type User = components["schemas"]["AdminUserData"];
type Invite = components["schemas"]["AdminInviteData"];
type Session = components["schemas"]["AdminSessionData"];
const self = [
  "account.read_self",
  "session.logout_self",
  "account.step_up",
  "session.list_self",
  "session.revoke_self",
  "account.change_password",
  "account.recovery_codes",
];
const owner = [
  "admin.list",
  "admin.invite",
  "admin.list_invites",
  "admin.revoke_invite",
  "admin.manage",
  "admin.list_sessions",
  "admin.revoke_session",
  "admin.docs",
];
export const ownerUser: User = {
  id: 1,
  email: "owner@example.test",
  status: "active",
  role: "owner",
};
export const member: User = {
  id: 2,
  email: "member@example.test",
  status: "active",
  role: "viewer",
};
export const fixturePassword = "synthetic account passphrase";
export const invitationCode = "I".repeat(43);
export const setupCode = "S".repeat(43);
export const setupKey = "A".repeat(32);
export const recoveryCodes = Array.from({ length: 10 }, (_, index) =>
  String(index).repeat(32),
);
const sessionId = "f16f11af-447b-48d9-97da-9c737f9f9f1d";
const otherId = "a16f11af-447b-48d9-97da-9c737f9f9f1d";
const date = (offset = 0) => new Date(Date.now() + offset).toISOString();
const session = (current: boolean): Session => ({
  id: current ? sessionId : otherId,
  current,
  device: current ? "This browser" : "Other browser",
  created_at: date(),
  last_seen: date(),
  ip: "192.0.2.11",
});

export function adminFixture() {
  const database = {
    users: [{ ...ownerUser }, { ...member }],
    invites: [] as Invite[],
    sessions: [session(true), session(false)],
  };
  async function attach(page: Page, initialRole?: Role, initialFresh = false) {
    const state = {
      actor: initialRole
        ? initialRole === "owner"
          ? { ...ownerUser }
          : { ...member, role: initialRole }
        : undefined,
      step: initialFresh ? date(300_000) : (null as string | null),
      csrf: "C".repeat(43),
      challenge: "" as "password" | "bootstrap" | "invite" | "recovery" | "",
      pending: undefined as User | undefined,
      fail: undefined as
        | { path: string; status?: number; retry?: string }
        | undefined,
      holdIdentity: undefined as Promise<void> | undefined,
      requests: [] as {
        path: string;
        method: string;
        origin?: string;
        referrer?: string;
        csrf?: string;
      }[],
    };
    await page.route("**/api/v1/admin/**", async (route: Route) => {
      const request = route.request();
      const url = new URL(request.url());
      const path = url.pathname.replace("/api/v1/admin", "");
      const method = request.method();
      const headers = await request.allHeaders();
      state.requests.push({
        path,
        method,
        origin: headers.origin,
        referrer: headers.referer,
        csrf: headers["x-csrf-token"],
      });
      const send = (data: unknown, meta = {}) =>
        route.fulfill({
          json: { data, meta },
          headers: { "Cache-Control": "no-store" },
        });
      const deny = (status: number, retry?: string) =>
        route.fulfill({
          status,
          contentType: "application/problem+json",
          body: JSON.stringify({
            status,
            code: "fixture",
            detail: "private fixture detail",
          }),
          headers: retry ? { "Retry-After": retry } : {},
        });
      const actor = state.actor;
      const identity = (user: User) => ({
        id: user.id,
        email: user.email,
        role: user.role,
        permissions: user.role === "owner" ? [...self, ...owner] : self,
        csrf_token: state.csrf,
        step_up_expires_at: state.step,
      });
      if (
        method !== "GET" &&
        (headers.origin !== url.origin ||
          headers.referer ||
          headers["x-csrf-token"] !== state.csrf)
      )
        return deny(403);
      if (state.fail?.path === path) {
        const { status, retry } = state.fail;
        state.fail = undefined;
        return status ? deny(status, retry) : route.abort();
      }
      switch (path) {
        case "/auth/me":
          await state.holdIdentity;
          return actor ? send(identity(actor)) : deny(401);
        case "/auth/csrf":
          state.csrf = "P".repeat(43);
          return send({ csrf_token: state.csrf });
        case "/auth/login": {
          const { email, password } = request.postDataJSON();
          state.pending = database.users.find(
            (user) => user.email === email && user.status === "active",
          );
          if (!state.pending || password !== fixturePassword) return deny(401);
          state.challenge = "password";
          state.csrf = "T".repeat(43);
          return send({ csrf_token: state.csrf, state: "password" });
        }
        case "/auth/totp":
          if (
            !state.pending ||
            state.challenge !== "password" ||
            request.postDataJSON().code !== "123456"
          )
            return deny(401);
          state.actor = { ...state.pending };
          state.step = null;
          state.csrf = "U".repeat(43);
          return send(identity(state.actor));
        case "/auth/logout":
          state.actor = undefined;
          state.challenge = "";
          return send({});
        case "/auth/step-up":
          if (!actor || request.postDataJSON().code !== "654321")
            return deny(401);
          state.step = date(300_000);
          return send({ step_up_expires_at: state.step });
        case "/auth/recovery":
        case "/auth/enrolment/start":
        case `/invites/${invitationCode}/accept`: {
          if (path.startsWith("/invites")) {
            const invite = database.invites.find(
              (item) => !item.revoked && !item.consumed,
            );
            if (!invite) return deny(401);
            invite.consumed = true;
            state.pending = {
              id: 3,
              email: invite.email,
              status: "active",
              role: invite.role,
            };
            state.challenge = "invite";
          } else {
            state.challenge =
              path === "/auth/recovery" ? "recovery" : "bootstrap";
          }
          state.csrf = "E".repeat(43);
          return send({
            csrf_token: state.csrf,
            state: state.challenge,
            secret: setupKey,
          });
        }
        case "/auth/enrolment/confirm":
          if (!state.challenge || request.postDataJSON().code !== "111111")
            return deny(401);
          if (state.challenge === "invite" && state.pending)
            database.users.push(state.pending);
          state.challenge = "";
          return send({ recovery_codes: recoveryCodes });
        case "/auth/sessions":
          return actor
            ? send(database.sessions, { next_cursor: null })
            : deny(401);
        case `/auth/sessions/${sessionId}`:
        case `/auth/sessions/${otherId}`:
          if (!actor) return deny(401);
          if (path.endsWith(sessionId)) state.actor = undefined;
          database.sessions = database.sessions.filter(
            (item) => !path.endsWith(item.id),
          );
          return send({});
        case "/auth/password":
          if (!actor || !state.step) return deny(403);
          state.actor = undefined;
          return send({});
        case "/auth/recovery-codes":
          return actor && state.step
            ? send({ recovery_codes: recoveryCodes })
            : deny(403);
      }
      if (
        !actor ||
        actor.role !== "owner" ||
        !state.step ||
        Date.parse(state.step) <= Date.now()
      )
        return deny(actor ? 403 : 401);
      switch (path) {
        case "/users":
          return url.searchParams.has("cursor")
            ? send(database.users.slice(1), { next_cursor: null })
            : send(database.users.slice(0, 1), { next_cursor: "next" });
        case "/users/invites": {
          if (method === "GET")
            return send(database.invites, { next_cursor: null });
          const { email, role } = request.postDataJSON();
          const id = database.invites.length + 1;
          const expires_at = date(24 * 3600_000);
          database.invites
            .filter((item) => item.email === email && !item.consumed)
            .forEach((item) => {
              item.revoked = true;
            });
          database.invites.unshift({
            id,
            email,
            role,
            expires_at,
            consumed: false,
            revoked: false,
          });
          return send({ id, expires_at, token: invitationCode });
        }
        case "/users/2/sessions":
          return send(
            database.sessions.filter((row) => !row.current),
            { next_cursor: null },
          );
        case `/users/2/sessions/${otherId}`:
          database.sessions = database.sessions.filter((row) => row.current);
          return send({});
        default: {
          const target = database.users.find(
            (user) => path === `/users/${user.id}`,
          );
          if (target) {
            const { role, active, reset_factor } = request.postDataJSON();
            if (
              target.role === "owner" &&
              (role || active === false || reset_factor)
            )
              return deny(409);
            if (role) target.role = role;
            if (typeof active === "boolean")
              target.status = active ? "active" : "disabled";
            if (reset_factor) target.status = "pending";
            return send(reset_factor ? { token: setupCode } : {});
          }
          const invite = database.invites.find(
            (item) => path === `/users/invites/${item.id}`,
          );
          if (invite) {
            invite.revoked = true;
            return send({});
          }
          return deny(404);
        }
      }
    });
    return state;
  }
  return { database, attach };
}
