/** Original, asset-free NaijaNews identity, reusable on the later handoff page. */
export function BrandMark({ decorative = true }: { decorative?: boolean }) {
  return (
    <span
      className="brand-mark"
      role={decorative ? undefined : "img"}
      aria-label={decorative ? undefined : "NaijaNews"}
      aria-hidden={decorative ? true : undefined}
    >
      NN
    </span>
  );
}
export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <span className={`brand-lockup${compact ? " brand-lockup--compact" : ""}`}>
      <BrandMark />
      <span className="brand-type">
        <span className="brand-name">
          Naija<span>News</span>
        </span>
        {!compact && (
          <span className="brand-tagline">Every angle. One place.</span>
        )}
      </span>
    </span>
  );
}
