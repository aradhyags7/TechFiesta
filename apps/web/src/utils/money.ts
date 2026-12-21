/**
 * Display-only money formatting. Input is ALWAYS integer minor units from the
 * contract. Never do arithmetic on the formatted string, and never sum amounts
 * across currencies or across alternative hypotheses.
 */
const MINOR_DIGITS: Record<string, number> = { INR: 2, USD: 2, EUR: 2, GBP: 2, JPY: 0 };

export function minorDigits(currency: string): number {
  return MINOR_DIGITS[currency] ?? 2;
}

export function formatMinor(
  amountMinor: number | null | undefined,
  currency: string | null | undefined,
  opts: { compact?: boolean } = {},
): string {
  if (amountMinor == null || !currency) return "Unavailable";
  if (!Number.isSafeInteger(amountMinor)) return "Invalid amount";
  const digits = minorDigits(currency);
  const major = amountMinor / 10 ** digits;
  const locale = currency === "INR" ? "en-IN" : "en-US";
  return new Intl.NumberFormat(locale, {
    style: "currency",
    currency,
    minimumFractionDigits: opts.compact ? 0 : digits,
    maximumFractionDigits: opts.compact ? 1 : digits,
    notation: opts.compact ? "compact" : "standard",
  }).format(major);
}

/** Reads an amount typed in major units ("2500.50") as integer minor units. Null if it is not one. */
export function parseMajor(text: string, currency: string): number | null {
  const [, whole, fraction = ""] = text.replace(/[,\s]/g, "").match(/^(\d+)(?:\.(\d*))?$/) ?? [];
  const digits = minorDigits(currency);
  if (whole === undefined || fraction.length > digits) return null;
  const minor = Number(whole + fraction.padEnd(digits, "0"));
  return Number.isSafeInteger(minor) ? minor : null;
}

/** Exact value for tooltips: never rounded or compacted. */
export const formatMinorExact = (amountMinor: number | null | undefined, currency: string | null | undefined) =>
  formatMinor(amountMinor, currency);
