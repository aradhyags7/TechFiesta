/** All contract timestamps are UTC ("...Z"). Display in UTC unless the user switches. */
export function formatUtc(iso: string | null | undefined, opts: { withDate?: boolean } = {}): string {
  if (!iso) return "Unavailable";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "Invalid time";
  const time = d.toISOString().slice(11, 19);
  return opts.withDate ? `${d.toISOString().slice(0, 10)} ${time} UTC` : `${time} UTC`;
}

/** ISO strings ending in Z compare correctly as strings, but be explicit. */
export const isAtOrBefore = (iso: string, asOf: string) => Date.parse(iso) <= Date.parse(asOf);
