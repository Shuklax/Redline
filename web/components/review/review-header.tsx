"use client";

import { ArrowLeft, ArrowRight, Check, Download, Link2, MessageCircleQuestion, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { modelLabel, ms, timeAgo, usd } from "@/lib/format";
import type { ComparisonDetail, ModelOption } from "@/lib/types";
import { STAGES, StatusBadge } from "../badges";
import { Button, cx, inputClass } from "../ui";

function Stat({ label, value, tone }: { label: string; value: string | number; tone?: string }) {
  return (
    <div className="flex flex-col">
      <span className={cx("text-sm font-semibold tabular-nums", tone ?? "text-zinc-900")}>{value}</span>
      <span className="text-[10px] tracking-wide text-zinc-500 uppercase">{label}</span>
    </div>
  );
}

export function PipelineSteps({ status }: { status: ComparisonDetail["status"] }) {
  const idx = STAGES.indexOf(status);
  return (
    <ol className="flex items-center gap-1 text-[11px]">
      {STAGES.map((s, i) => (
        <li key={s} className="flex items-center gap-1">
          <span
            className={cx(
              "flex items-center gap-1 rounded-full px-2 py-0.5",
              i < idx && "bg-emerald-50 text-emerald-700",
              i === idx && "bg-sky-100 font-semibold text-sky-800",
              i > idx && "bg-zinc-100 text-zinc-400",
            )}
          >
            {i < idx && <Check className="size-3" />}
            {s}
          </span>
          {i < STAGES.length - 1 && <ArrowRight className="size-3 text-zinc-300" />}
        </li>
      ))}
    </ol>
  );
}

export function ReviewHeader({
  c,
  workspaceId,
  models,
  canReview,
  syncScroll,
  onToggleSync,
  onRerun,
  onToggleAsk,
  askOpen,
}: {
  c: ComparisonDetail;
  workspaceId: string;
  models: ModelOption[];
  canReview: boolean;
  syncScroll: boolean;
  onToggleSync: () => void;
  onRerun: (model: string) => Promise<void>;
  onToggleAsk: () => void;
  askOpen: boolean;
}) {
  const [rerunModel, setRerunModel] = useState("");
  const [busy, setBusy] = useState(false);
  const s = c.stats;
  const rp = c.review_progress;
  const finished = c.status === "done" || c.status === "failed";
  const t = s?.timings_ms ?? {};
  const timings = (
    [
      ["parse", t.parse],
      ["align", t.align_diff],
      ["classify", t.classify],
    ] as const
  ).filter(([, v]) => typeof v === "number");
  const chosen = rerunModel || c.model;

  return (
    <div className="border-b border-zinc-200 bg-white px-4 py-2.5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Link href={`/w/${workspaceId}`} className="rounded p-1 text-zinc-500 hover:bg-zinc-100" aria-label="Back to comparisons">
          <ArrowLeft className="size-4" />
        </Link>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <h1 className="truncate text-base font-semibold text-zinc-900">{c.title}</h1>
            <StatusBadge status={c.status} />
          </div>
          <p className="truncate text-xs text-zinc-500">
            {c.old_document.filename} → {c.new_document.filename} · {modelLabel(c.model)} · {timeAgo(c.created_at)}
          </p>
        </div>
        {s && (
          <div className="flex items-center gap-4 sm:gap-5 sm:border-l sm:border-zinc-200 sm:pl-4">
            <Stat label="Material" value={s.material} tone="text-brand-700" />
            <Stat label="Cosmetic" value={s.cosmetic} />
            <Stat label="Check" value={s.needs_review} tone={s.needs_review ? "text-amber-700" : undefined} />
            <Stat label="Reviewed" value={`${rp.accepted + rp.rejected}/${rp.accepted + rp.rejected + rp.pending}`} />
            <Stat label="Cost" value={usd(c.cost_usd)} />
            {timings.length > 0 && (
              <div className="hidden flex-col xl:flex" title="Pipeline stage timings">
                <span className="text-xs text-zinc-700 tabular-nums">{timings.map(([, v]) => ms(v)).join(" · ")}</span>
                <span className="text-[10px] tracking-wide text-zinc-500 uppercase">{timings.map(([k]) => k).join(" · ")}</span>
              </div>
            )}
          </div>
        )}
        <div className="flex items-center gap-1.5">
          <label className="mr-1 hidden items-center gap-1.5 text-xs text-zinc-600 lg:flex" title="Scroll both documents together">
            <input type="checkbox" checked={syncScroll} onChange={onToggleSync} className="accent-brand-600" />
            <Link2 className="size-3.5" /> Sync scroll
          </label>
          {canReview && finished && (
            <div className="flex items-center gap-1">
              <select
                className={cx(inputClass, "h-7 w-40 py-0 text-xs")}
                value={chosen}
                onChange={(e) => setRerunModel(e.target.value)}
                aria-label="Model for re-run"
              >
                {models.map((m) => (
                  <option key={m.spec} value={m.spec} disabled={!m.available}>
                    {modelLabel(m.spec)}
                    {m.available ? "" : " (no API key)"}
                  </option>
                ))}
              </select>
              <Button
                size="sm"
                loading={busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    await onRerun(chosen);
                  } finally {
                    setBusy(false);
                  }
                }}
                title="Re-run the analysis with this model"
              >
                <RefreshCw className="size-3.5" /> Re-run
              </Button>
            </div>
          )}
          <a
            href={`/api/comparisons/${c.id}/export.csv`}
            className="inline-flex h-7 items-center gap-1.5 rounded-md border border-zinc-300 bg-white px-2.5 text-xs font-medium text-zinc-800 hover:bg-zinc-50"
          >
            <Download className="size-3.5" /> CSV
          </a>
          <Button size="sm" variant={askOpen ? "primary" : "secondary"} onClick={onToggleAsk}>
            <MessageCircleQuestion className="size-3.5" /> Ask
          </Button>
        </div>
      </div>
      {!finished && (
        <div className="mt-2">
          <PipelineSteps status={c.status} />
        </div>
      )}
      {c.status === "failed" && c.error && (
        <p className="mt-2 rounded-md border border-red-200 bg-red-50 px-3 py-1.5 text-xs text-red-800">Analysis failed: {c.error}</p>
      )}
    </div>
  );
}
