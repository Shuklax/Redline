import { describe, expect, it, vi, afterEach } from "vitest";
import { parseDate, timeAgo, usd, pct, ms, num, humanize, modelLabel } from "./format";

describe("parseDate", () => {
  it("treats a naive ISO timestamp as UTC", () => {
    const d = parseDate("2024-01-02T03:04:05");
    expect(d?.toISOString()).toBe("2024-01-02T03:04:05.000Z");
  });

  it("respects an explicit zone", () => {
    const d = parseDate("2024-01-02T03:04:05+02:00");
    expect(d?.toISOString()).toBe("2024-01-02T01:04:05.000Z");
  });

  it("returns null for empty or invalid input", () => {
    expect(parseDate(null)).toBeNull();
    expect(parseDate(undefined)).toBeNull();
    expect(parseDate("not-a-date")).toBeNull();
  });
});

describe("timeAgo", () => {
  afterEach(() => vi.useRealTimers());

  it("buckets recent/minute/hour/day deltas", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2024-01-10T12:00:00Z"));
    expect(timeAgo("2024-01-10T11:59:50Z")).toBe("just now");
    expect(timeAgo("2024-01-10T11:30:00Z")).toBe("30m ago");
    expect(timeAgo("2024-01-10T09:00:00Z")).toBe("3h ago");
    expect(timeAgo("2024-01-05T12:00:00Z")).toBe("5d ago");
  });

  it("returns empty string for missing input", () => {
    expect(timeAgo(null)).toBe("");
  });
});

describe("usd", () => {
  it("formats sub-cent, normal, zero and nullish values", () => {
    expect(usd(0)).toBe("$0");
    expect(usd(null)).toBe("n/a");
    expect(usd(1.2345)).toBe("$1.23");
    expect(usd(0.0012)).toBe("$0.0012");
  });
});

describe("pct / ms / num", () => {
  it("pct scales and guards null", () => {
    expect(pct(0.1234)).toBe("12.3%");
    expect(pct(undefined)).toBe("n/a");
  });

  it("ms switches to seconds past 1000", () => {
    expect(ms(250)).toBe("250 ms");
    expect(ms(1500)).toBe("1.5s");
    expect(ms(null)).toBe("n/a");
  });

  it("num keeps integers and limits fractional digits", () => {
    expect(num(1000)).toBe((1000).toLocaleString());
    expect(num(1.23456)).toBe((1.23456).toLocaleString(undefined, { maximumFractionDigits: 4 }));
  });
});

describe("humanize / modelLabel", () => {
  it("humanize replaces underscores and capitalises", () => {
    expect(humanize("security_injection")).toBe("Security injection");
  });

  it("modelLabel strips the provider and surfaces effort", () => {
    expect(modelLabel("heuristic")).toBe("Heuristic baseline (offline)");
    expect(modelLabel("anthropic:claude-opus-5-5@low")).toBe("claude-opus-5-5 (low)");
    expect(modelLabel("anthropic:claude-opus-5-5")).toBe("claude-opus-5-5");
  });
});
