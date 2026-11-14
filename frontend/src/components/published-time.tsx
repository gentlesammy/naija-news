import { publicationTime } from "@/lib/publication-time";

export function PublishedTime({
  publishedAt,
  now,
}: {
  publishedAt: string;
  now: number;
}) {
  const time = publicationTime(publishedAt, now);
  if (!time) return <span>Publication time unavailable</span>;
  return (
    <time dateTime={time.dateTime} title={time.absolute}>
      <span aria-hidden="true">{time.relative}</span>
      <span className="sr-only">{time.absolute}</span>
    </time>
  );
}
