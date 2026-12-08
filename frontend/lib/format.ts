const integer = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

export const MISSING = "n/a";

export function formatValue(value: number | null | undefined, unit: string): string {
  if (value === null || value === undefined) return MISSING;
  if (unit === "usd") return usd.format(value);
  if (unit === "percent") return percent.format(value);
  if (unit === "years") return value.toFixed(1);
  if (unit === "ratio") return value.toFixed(2);
  return integer.format(value);
}

export function formatCompact(value: number, unit: string): string {
  return unit === "usd" ? `$${compact.format(value)}` : compact.format(value);
}

export const METERS_PER_MILE = 1609.344;
export const SQM_PER_SQMI = METERS_PER_MILE ** 2;

/** Class breaks at quantiles of the non-null values; fewer breaks when values repeat. */
export function quantileBreaks(values: number[], classes: number): number[] {
  const sorted = [...values].sort((a, b) => a - b);
  if (sorted.length === 0) return [];
  const breaks: number[] = [];
  for (let i = 1; i < classes; i++) {
    const value = sorted[Math.min(sorted.length - 1, Math.floor((i * sorted.length) / classes))];
    if (value > sorted[0] && value !== breaks[breaks.length - 1]) breaks.push(value);
  }
  return breaks;
}
