import Decimal from "decimal.js";

export function formatDecimal(
  value: string | null | undefined,
  maximumFractionDigits = 2,
): string {
  if (value == null) return "—";
  try {
    const parsed = new Decimal(value);
    if (!parsed.isFinite()) return "—";
    const fixed = parsed.toDecimalPlaces(maximumFractionDigits).toFixed(maximumFractionDigits);
    const [signedWhole, fixedFraction = ""] = fixed.split(".");
    const sign = signedWhole.startsWith("-") ? "-" : "";
    const whole = signedWhole.replace(/^-/, "").replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    const fraction = fixedFraction.replace(/0+$/, "");
    return `${sign}${whole}${fraction ? `.${fraction}` : ""}`;
  } catch {
    return "—";
  }
}
