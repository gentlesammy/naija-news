export const adminPages = ["account", "sessions", "users", "invites"] as const;
export type AdminPage = (typeof adminPages)[number];

export function isAdminPage(value: string): value is AdminPage {
  return adminPages.some((page) => page === value);
}

export function signInPath(page: AdminPage) {
  return `/admin/login?next=${encodeURIComponent(`/admin/${page}`)}`;
}

export function safeReturn(value: string | string[] | undefined) {
  return adminPages.find((page) => value === `/admin/${page}`) ?? "account";
}

export function takeInviteFragment(location: Location, history: History) {
  if (!location.hash) return "";
  const match = /^#token=([A-Za-z0-9_-]{43})$(?![\s\S])/.exec(location.hash);
  history.replaceState(history.state, "", location.pathname);
  return match?.[1] ?? "";
}
