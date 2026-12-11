import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const inr = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

/** Format Indian rupees. Display only — all arithmetic happens on the backend. */
export function formatINR(value: number) {
  return inr.format(value);
}

const num = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });

export function formatNum(value: number) {
  return num.format(value);
}

export function formatPct(value: number | null, digits = 1) {
  if (value === null || Number.isNaN(value)) return "—";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(digits)}%`;
}
