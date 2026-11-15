// Browser memory only: no query strings, response bodies, storage or IP overrides.
// The backend remains the authority for the shared search/autocomplete quota.
let nextStart = 0;
let blockedUntil = 0;
export function queryBlockedMs(now = Date.now()) {
  return Math.max(0, blockedUntil - now);
}
export function queryStartDelay(now = Date.now()) {
  return Math.max(0, nextStart - now);
}
export function reserveQueryStart(now = Date.now()) {
  nextStart = now + 2000;
}
export function blockQueryRequests(seconds: number, now = Date.now()) {
  blockedUntil = Math.max(
    blockedUntil,
    now + Math.min(Math.max(0, seconds) * 1000, Number.MAX_SAFE_INTEGER - now),
  );
}

// Shared public-read backoff complements (and never replaces) API quotas.
let readsBlockedUntil = 0;
export function readBlockedMs(now = Date.now()) {
  return Math.max(0, readsBlockedUntil - now);
}
export function blockReadRequests(seconds: number, now = Date.now()) {
  blockQueryRequests(seconds, now);
  readsBlockedUntil = Math.max(
    readsBlockedUntil,
    now + Math.min(Math.max(0, seconds) * 1000, Number.MAX_SAFE_INTEGER - now),
  );
}
