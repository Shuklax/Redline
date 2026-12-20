// Display helpers.

/** The API may return naive ISO timestamps (SQLite); treat those as UTC. */
export function parseDate(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(iso);
  const d = new Date(hasZone ? iso : `${iso}Z`);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function timeAgo(iso: string | null | undefined): string {
  const d = parseDate(iso);
  if (!d) return "";
  const s = Math.round((Date.now() - d.getTime()) / 1000);
  if (s < 45) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h}h ago`;
  const days = Math.round(h / 24);
  if (days < 30) return `${days}d ago`;
  return d.toLocaleDateString();
}

export function dateTime(iso: string | null | undefined): string {
  const d = parseDate(iso);
  return d ? d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "";
}

export function usd(v: number | null | undefined, digits = 4): string {
  if (v === null || v === undefined) return "n/a";
  if (v === 0) return "$0";
  return `$${v.toFixed(v < 0.01 ? digits : 2)}`;
}

export function pct(v: number | null | undefined): string {
  return v === null || v === undefined ? "n/a" : `${(v * 100).toFixed(1)}%`;
}

export function ms(v: number | null | undefined): string {
  if (v === null || v === undefined) return "n/a";
  return v >= 1000 ? `${(v / 1000).toFixed(1)}s` : `${Math.round(v)} ms`;
}

export function num(v: number): string {
  return Number.isInteger(v) ? v.toLocaleString() : v.toLocaleString(undefined, { maximumFractionDigits: 4 });
}

export function humanize(slug: string): string {
  const s = slug.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** "anthropic:claude-opus-5-5@low" -> "claude-opus-5-5 (low)" */
export function modelLabel(spec: string): string {
  if (spec === "heuristic") return "Heuristic baseline (offline)";
  const [, rest = spec] = spec.split(":", 2);
  const [model, effort] = rest.split("@");
  return effort ? `${model} (${effort})` : model;
}

export const ROLE_RANK = { viewer: 1, reviewer: 2, owner: 3 } as const;
