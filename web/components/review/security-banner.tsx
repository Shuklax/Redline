"use client";

import { ChevronDown, EyeOff, ShieldAlert } from "lucide-react";
import { useState } from "react";
import type { SecurityFlag } from "@/lib/types";
import { Badge, cx } from "../ui";

const SEVERITY_TONE = { high: "red", medium: "amber", low: "zinc" } as const;

export function SecurityBanner({ flags, onShow }: { flags: SecurityFlag[]; onShow: (flag: SecurityFlag) => void }) {
  const [open, setOpen] = useState(true);
  if (!flags.length) return null;
  const hidden = flags.filter((f) => f.kind === "hidden_text").length;
  const injected = flags.length - hidden;
  const summary = [
    hidden ? `${hidden} hidden text span${hidden === 1 ? "" : "s"} excluded from analysis` : null,
    injected ? `${injected} passage${injected === 1 ? "" : "s"} addressing AI systems` : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <div className="border-b border-fuchsia-200 bg-fuchsia-50/70">
      <button
        className="flex w-full items-center gap-2 px-4 py-2 text-left text-sm text-fuchsia-900"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
      >
        <ShieldAlert className="size-4 shrink-0 text-fuchsia-700" />
        <span className="font-semibold">Security: possible prompt injection detected</span>
        <span className="hidden truncate text-fuchsia-800/80 md:inline">{summary}</span>
        <ChevronDown className={cx("ml-auto size-4 shrink-0 transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <ul className="grid gap-1.5 px-4 pb-3 xl:grid-cols-2">
          {flags.map((f) => (
            <li key={f.id} className="flex items-start gap-3 rounded-md border border-fuchsia-200 bg-white px-3 py-2 text-xs">
              {f.kind === "hidden_text" ? (
                <EyeOff className="mt-0.5 size-4 shrink-0 text-fuchsia-600" />
              ) : (
                <ShieldAlert className="mt-0.5 size-4 shrink-0 text-fuchsia-600" />
              )}
              <div className="min-w-0 flex-1">
                <div className="mb-0.5 flex flex-wrap items-center gap-1.5">
                  <span className="font-semibold text-zinc-900">
                    {f.kind === "hidden_text" ? "Hidden text detected" : "Prompt-injection pattern"}
                  </span>
                  <Badge tone={SEVERITY_TONE[f.severity]}>{f.severity}</Badge>
                  <span className="text-zinc-500">
                    {f.side === "old" ? "Original" : "Revised"} · page {f.page + 1}
                  </span>
                </div>
                <p className="text-zinc-600">{f.detail}</p>
                <p className="mt-0.5 line-clamp-1 font-mono text-[11px] text-fuchsia-900" title={f.text}>&ldquo;{f.text}&rdquo;</p>
              </div>
              <button
                className="shrink-0 rounded-md border border-fuchsia-300 px-2 py-1 font-medium text-fuchsia-800 hover:bg-fuchsia-100"
                onClick={() => onShow(f)}
              >
                Show
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
