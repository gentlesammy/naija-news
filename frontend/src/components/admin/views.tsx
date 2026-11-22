import type { FormEvent } from "react";
import type { AdminBody, AdminOptions } from "@/lib/api/client";
import { adminDate, values } from "./primitives";

export type User = AdminBody<"users">["data"][number];
export type Invite = AdminBody<"invites">["data"][number];
export type Session = AdminBody<"sessions">["data"][number];
export type Role = AdminBody<"me">["data"]["role"];
const roles: Role[] = ["viewer", "editor", "owner"];

function roleOf(value: string) {
  return roles.find((role) => role === value);
}

export function invitationStatus(row: Invite) {
  if (row.revoked) return "Revoked";
  if (row.consumed) return "Accepted";
  return Date.parse(row.expires_at) <= Date.now() ? "Expired" : "Pending";
}

export function AccountControls({
  identity,
  disabled,
  verified,
  changePassword,
  replaceCodes,
}: {
  identity: Pick<AdminBody<"me">["data"], "email" | "role" | "permissions">;
  disabled: boolean;
  verified: boolean;
  changePassword: (event: FormEvent<HTMLFormElement>) => void;
  replaceCodes?: () => void;
}) {
  return (
    <>
      <dl className="admin-details">
        {identity.email && (
          <div>
            <dt>Email address</dt>
            <dd>{identity.email}</dd>
          </div>
        )}
        <div>
          <dt>Role</dt>
          <dd className="admin-status">{identity.role}</dd>
        </div>
      </dl>
      {verified && identity.permissions.includes("account.change_password") && (
        <section
          className="admin-inset"
          aria-labelledby="change-password-title"
        >
          <h2 id="change-password-title">Change password</h2>
          <p>
            Changing your password signs you out on all devices. Use at least 12
            characters for the new password.
          </p>
          <form onSubmit={changePassword} method="post">
            <input
              type="hidden"
              name="username"
              value={identity.email ?? ""}
              autoComplete="username"
            />
            <label>
              Current password
              <input
                type="password"
                name="current"
                autoComplete="current-password"
                maxLength={256}
                pattern=".{1,128}"
                required
                data-clear
              />
            </label>
            <label>
              New password
              <input
                type="password"
                name="password"
                autoComplete="new-password"
                minLength={12}
                maxLength={256}
                pattern=".{12,128}"
                required
                data-clear
              />
            </label>
            <label>
              Confirm new password
              <input
                type="password"
                name="confirmation"
                autoComplete="new-password"
                minLength={12}
                maxLength={256}
                pattern=".{12,128}"
                required
                data-clear
              />
            </label>
            <button type="submit" disabled={disabled}>
              Change password
            </button>
          </form>
        </section>
      )}
      {verified && replaceCodes && (
        <section className="admin-inset" aria-labelledby="replace-codes-title">
          <h2 id="replace-codes-title">Recovery codes</h2>
          <p>
            Generate a new set if your saved codes are missing or may have been
            exposed.
          </p>
          <button
            type="button"
            className="admin-secondary"
            onClick={replaceCodes}
            disabled={disabled}
          >
            Replace recovery codes
          </button>
        </section>
      )}
    </>
  );
}

export function Sessions({
  rows,
  disabled,
  owner,
  close,
  revoke,
}: {
  rows: Session[];
  disabled: boolean;
  owner?: User;
  close?: () => void;
  revoke?: (row: Session) => void;
}) {
  return (
    <section
      className={owner ? "admin-inset" : undefined}
      aria-label={owner ? `Sessions for ${owner.email}` : "Active sessions"}
    >
      {owner && (
        <>
          <h2>Sessions for {owner.email}</h2>
          <button
            type="button"
            className="admin-secondary"
            disabled={disabled}
            onClick={close}
          >
            Close sessions
          </button>
        </>
      )}
      {!rows.length && <p>No active sessions.</p>}
      <ul className="admin-list">
        {rows.map((row) => (
          <li key={row.id}>
            <div>
              <h3>
                {row.device || "Unknown device"}
                {row.current && (
                  <span className="admin-status">Current session</span>
                )}
              </h3>
              <dl className="admin-details">
                {row.ip && (
                  <div>
                    <dt>IP address</dt>
                    <dd>{row.ip}</dd>
                  </div>
                )}
                <div>
                  <dt>Signed in</dt>
                  <dd>{adminDate(row.created_at)}</dd>
                </div>
                <div>
                  <dt>Last active</dt>
                  <dd>{adminDate(row.last_seen)}</dd>
                </div>
              </dl>
            </div>
            {revoke && (
              <button
                type="button"
                className="admin-secondary"
                onClick={() => revoke(row)}
                disabled={disabled}
                aria-label={
                  row.current
                    ? "Revoke current session"
                    : `Revoke session for ${row.device || "unknown device"}`
                }
              >
                Revoke session
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Users({
  rows,
  disabled,
  manage,
  viewSessions,
}: {
  rows: User[];
  disabled: boolean;
  manage?: (row: User, change: AdminOptions<"manage">["body"]) => void;
  viewSessions?: (row: User) => void;
}) {
  if (!rows.length) return <p>No admin accounts on this page.</p>;
  return (
    <ul className="admin-list">
      {rows.map((row) => (
        <li key={row.id}>
          <div>
            <h2>{row.email}</h2>
            <p>
              <span className="admin-status">{row.role}</span>{" "}
              <span className="admin-status">{row.status}</span>
            </p>
          </div>
          <div className="admin-user-actions">
            {manage && roleOf(row.role) && (
              <form
                method="post"
                key={row.role}
                onSubmit={(event) => {
                  const role = roleOf(values(event)("role"));
                  if (role && role !== row.role) manage(row, { role });
                }}
              >
                <label>
                  New role for {row.email}
                  <select name="role" defaultValue="" required>
                    <option value="" disabled>
                      Select a role
                    </option>
                    {roles
                      .filter((role) => role !== row.role)
                      .map((role) => (
                        <option key={role}>{role}</option>
                      ))}
                  </select>
                </label>
                <button
                  type="submit"
                  className="admin-secondary"
                  disabled={disabled}
                >
                  Change role
                </button>
              </form>
            )}
            <div className="admin-actions">
              {viewSessions && (
                <button
                  type="button"
                  className="admin-secondary"
                  onClick={() => viewSessions(row)}
                  disabled={disabled}
                >
                  View sessions
                </button>
              )}
              {manage && row.status !== "disabled" && (
                <button
                  type="button"
                  className="admin-secondary"
                  onClick={() => manage(row, { reset_factor: true })}
                  disabled={disabled}
                >
                  Reset authenticator
                </button>
              )}
              {manage && (
                <button
                  type="button"
                  className="admin-secondary"
                  onClick={() =>
                    manage(row, { active: row.status === "disabled" })
                  }
                  disabled={disabled}
                >
                  {row.status === "disabled"
                    ? "Reactivate account"
                    : "Deactivate account"}
                </button>
              )}
            </div>
          </div>
        </li>
      ))}
    </ul>
  );
}

export function Invitations({
  rows,
  disabled,
  create,
  revoke,
}: {
  rows: Invite[];
  disabled: boolean;
  create?: (email: string, role: Role, replacement?: Invite) => void;
  revoke?: (row: Invite) => void;
}) {
  return (
    <>
      {create && (
        <section className="admin-inset" aria-labelledby="new-invite-title">
          <h2 id="new-invite-title">Invite an administrator</h2>
          <form
            method="post"
            onSubmit={(event) => {
              const input = values(event);
              const role = roleOf(input("role"));
              if (role) create(input("email"), role);
            }}
          >
            <label>
              Email address
              <input
                name="email"
                type="email"
                maxLength={254}
                autoComplete="off"
                required
              />
            </label>
            <div>
              <label htmlFor="invitation-role">Role</label>
              <select id="invitation-role" name="role" defaultValue="viewer">
                {roles.map((role) => (
                  <option key={role}>{role}</option>
                ))}
              </select>
            </div>
            <button type="submit" disabled={disabled}>
              Create invitation
            </button>
          </form>
        </section>
      )}
      {!rows.length && <p>No invitations on this page.</p>}
      <ul className="admin-list">
        {rows.map((row) => {
          const status = invitationStatus(row);
          const role = roleOf(row.role);
          return (
            <li key={row.id}>
              <div>
                <h2>{row.email}</h2>
                <p>
                  <span className="admin-status">{row.role}</span>{" "}
                  <span className="admin-status">{status}</span>
                </p>
                <p>Expires {adminDate(row.expires_at)}</p>
              </div>
              <div className="admin-actions">
                {create && role && !row.consumed && (
                  <button
                    type="button"
                    className="admin-secondary"
                    onClick={() => create(row.email, role, row)}
                    disabled={disabled}
                  >
                    Reissue invitation
                  </button>
                )}
                {revoke && status === "Pending" && (
                  <button
                    type="button"
                    className="admin-secondary"
                    onClick={() => revoke(row)}
                    disabled={disabled}
                  >
                    Revoke invitation
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </>
  );
}
