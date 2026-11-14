const absoluteFormat = new Intl.DateTimeFormat("en-NG", {
  timeZone: "Africa/Lagos",
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
const relativeFormat = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

/** Use one server-supplied clock for the whole list, including its first hydration. */
export function publicationTime(publishedAt: string, now: number) {
  const timestamp = Date.parse(publishedAt);
  if (!Number.isFinite(timestamp) || !Number.isFinite(now)) return null;
  const seconds = (timestamp - now) / 1000;
  // Allow small publisher clock skew without claiming a headline is in the future.
  const relative =
    seconds > 60
      ? "Scheduled publication"
      : Math.abs(seconds) < 60
        ? "Just now"
        : Math.abs(seconds) < 3600
          ? relativeFormat.format(Math.trunc(seconds / 60), "minute")
          : Math.abs(seconds) < 86400
            ? relativeFormat.format(Math.trunc(seconds / 3600), "hour")
            : relativeFormat.format(Math.trunc(seconds / 86400), "day");
  return {
    dateTime: new Date(timestamp).toISOString(),
    relative,
    absolute: `${absoluteFormat.format(timestamp)} WAT`,
  };
}
