/** An origin response deadline, never a fresh TTL restarted by another cache layer. */
export type Freshness = { receivedAt: number; expiresAt: number | null };

export function responseFreshness(
  headers: Headers,
  startedAt: number,
  receivedAt: number,
  maximumSeconds = 60,
): Freshness {
  const uncertain: Freshness = { receivedAt, expiresAt: null };
  const control = headers.get("cache-control") ?? "";
  const directives = control
    .toLowerCase()
    .split(",")
    .map((part) => part.trim());
  const ages = directives.filter((part) => part.startsWith("max-age="));
  if (
    !directives.includes("public") ||
    directives.some((d) => /^(no-store|no-cache|private)(?:=|$)/.test(d)) ||
    ages.length !== 1 ||
    !/^max-age=\d+$/.test(ages[0])
  )
    return uncertain;
  const age = headers.get("age");
  const date = Date.parse(headers.get("date") ?? "");
  const expires = Date.parse(headers.get("expires") ?? "");
  if (
    !age ||
    !/^\d+$/.test(age) ||
    !Number.isFinite(date) ||
    !Number.isFinite(expires) ||
    receivedAt < startedAt ||
    date > receivedAt + 1000 ||
    expires <= date
  )
    return uncertain;
  const ageSeconds = Number(age);
  const maxAge = Number(ages[0].slice(8));
  if (!Number.isSafeInteger(ageSeconds) || !Number.isSafeInteger(maxAge))
    return uncertain;
  const elapsed = receivedAt - startedAt;
  const remaining =
    Math.min(
      (Math.min(maxAge, maximumSeconds) - ageSeconds) * 1000,
      expires - receivedAt,
      date + Math.min(maxAge, maximumSeconds) * 1000 - receivedAt,
    ) -
    elapsed -
    1000;
  return remaining > 0
    ? { receivedAt, expiresAt: receivedAt + remaining }
    : uncertain;
}
