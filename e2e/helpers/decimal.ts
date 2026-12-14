// Exact decimal arithmetic for the estimate demo (S2-014 AC4, AC12). No floats and no library:
// every value is a BigInt scaled by a power of ten, and rounding is half-up like S2-003's
// `round_half_up` (backend/app/modules/estimates/pricing.py). Amounts are never negative in the
// pricing rules; negative values (only the version difference) round away from zero.

export const pow10 = (digits: number): bigint => 10n ** BigInt(digits);

/** "12.5" at scale 2 -> 1250n. More digits than the scale is an error unless they are zeros. */
export function parse(text: string, scale: number): bigint {
  const match = /^(-?)(\d+)(?:\.(\d*))?$/.exec(text.trim());
  if (!match) throw new Error(`Not a decimal number: "${text}"`);
  const sign = match[1] ?? "";
  const whole = match[2] ?? "0";
  const fraction = match[3] ?? "";
  if (/[^0]/.test(fraction.slice(scale))) {
    throw new Error(`"${text}" has more than ${String(scale)} decimal places`);
  }
  const value = BigInt(whole + fraction.slice(0, scale).padEnd(scale, "0"));
  return sign === "-" ? -value : value;
}

/** 1250n at scale 2 -> "12.50". */
export function format(value: bigint, scale: number): string {
  const negative = value < 0n;
  const digits = (negative ? -value : value).toString().padStart(scale + 1, "0");
  const whole = digits.slice(0, digits.length - scale);
  const fraction = digits.slice(digits.length - scale);
  const text = scale === 0 ? whole : `${whole}.${fraction}`;
  return negative ? `-${text}` : text;
}

/** numerator / denominator rounded half-up (half away from zero for negatives). */
export function divRoundHalfUp(numerator: bigint, denominator: bigint): bigint {
  if (denominator <= 0n) throw new Error("The denominator must be positive");
  const negative = numerator < 0n;
  const n = negative ? -numerator : numerator;
  const quotient = (2n * n + denominator) / (2n * denominator);
  return negative ? -quotient : quotient;
}

/** a x b, rounded half-up to `outScale` places. */
export function mulRoundHalfUp(
  a: bigint,
  aScale: number,
  b: bigint,
  bScale: number,
  outScale: number,
): bigint {
  const product = a * b;
  const scale = aScale + bScale;
  if (outScale >= scale) return product * pow10(outScale - scale);
  return divRoundHalfUp(product, pow10(scale - outScale));
}

/** amount x pct / 100, half-up, both at scale 2 (a line's markup, or tax on a subtotal). */
export function pctOf(amount: bigint, pct: bigint): bigint {
  return divRoundHalfUp(amount * pct, pow10(4));
}

/** numerator / denominator x 100 as a scale-2 percent; "0.00" when the denominator is 0. */
export function percentRatio(numerator: bigint, denominator: bigint): bigint {
  if (denominator === 0n) return 0n;
  return divRoundHalfUp(numerator * 10000n, denominator);
}

/** 26517000n (scale 2) -> "$265,170.00"; negative -> "-$12.30". Same shape as the app's text. */
export function usd(value: bigint): string {
  const text = format(value < 0n ? -value : value, 2);
  const [whole = "0", cents = "00"] = text.split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${value < 0n ? "-" : ""}$${grouped}.${cents}`;
}

/** Signed version difference as the app shows it: "+$4,250.00", "-$12.30", "$0.00". */
export function usdDelta(value: bigint): string {
  return value > 0n ? `+${usd(value)}` : usd(value);
}

/** A scale-2 percent as shown: 1667n -> "16.67%". */
export function percentText(value: bigint): string {
  return `${format(value, 2)}%`;
}

/** An API money string as the app shows it ("265170.00" -> "$265,170.00"). */
export function usdText(text: string): string {
  return usd(parse(text, 2));
}

/** An API percent string as the app shows it ("16.67" -> "16.67%"). */
export function percentTextOf(text: string): string {
  return percentText(parse(text, 2));
}
