"use client";

import { ArrowRight, FileText, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { modelLabel, timeAgo, usd } from "@/lib/format";
import type { ComparisonSummary } from "@/lib/types";
import { StatusBadge } from "./badges";
import { Badge, Card, ProgressBar } from "./ui";

export function ComparisonRow({ c, workspaceId }: { c: ComparisonSummary; workspaceId: string }) {
  const s = c.stats;
  const rp = c.review_progress;
  const reviewed = rp.accepted + rp.rejected;
  const total = reviewed + rp.pending;
  return (
    <Link
      href={`/w/${workspaceId}/c/${c.id}`}
      className="group grid grid-cols-1 gap-x-6 gap-y-2.5 px-4 py-3 hover:bg-zinc-50 sm:grid-cols-[minmax(0,1fr)_11rem]"
    >
      <div className="min-w-0 space-y-1.5">
        <div className="flex items-start gap-2">
          <span className="min-w-0 text-sm leading-5 font-medium text-zinc-900 group-hover:text-brand-700">{c.title}</span>
          <span className="shrink-0">
            <StatusBadge status={c.status} />
          </span>
        </div>
        <div className="flex min-w-0 items-center gap-1.5 text-xs text-zinc-500">
          <FileText className="size-3 shrink-0" />
          <span className="truncate" title={c.old_filename}>
            {c.old_filename}
          </span>
          <ArrowRight className="size-3 shrink-0" />
          <span className="truncate" title={c.new_filename}>
            {c.new_filename}
          </span>
          <span className="text-zinc-300">·</span>
          <span className="shrink-0">{timeAgo(c.created_at)}</span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {s ? (
            <>
              <Badge tone="red">{s.material} material</Badge>
              <Badge tone="zinc">{s.cosmetic} cosmetic</Badge>
              {s.needs_review > 0 && <Badge tone="amber">{s.needs_review} to check</Badge>}
              {s.security_flags > 0 && (
                <Badge tone="violet" title="Security flags (hidden text or prompt injection)">
                  <ShieldAlert className="size-3" /> {s.security_flags} security
                </Badge>
              )}
            </>
          ) : (
            <span className="text-xs text-zinc-400">Analysing…</span>
          )}
        </div>
      </div>
      <div className="flex flex-col justify-center gap-2">
        <div>
          <div className="mb-1 flex justify-between text-[11px] text-zinc-500">
            <span>Reviewed</span>
            <span className="tabular-nums">
              {reviewed}/{total}
            </span>
          </div>
          <ProgressBar
            parts={[
              { value: rp.accepted, className: "bg-emerald-500", label: "Accepted" },
              { value: rp.rejected, className: "bg-zinc-400", label: "Rejected" },
              { value: rp.pending, className: "bg-transparent", label: "Pending" },
            ]}
          />
        </div>
        <div className="flex justify-between gap-2 text-[11px] text-zinc-500">
          <span className="truncate" title={c.model}>
            {modelLabel(c.model)}
          </span>
          <span className="shrink-0 tabular-nums">{usd(c.cost_usd)}</span>
        </div>
      </div>
    </Link>
  );
}

export function ComparisonList({ items, workspaceId }: { items: ComparisonSummary[]; workspaceId: string }) {
  if (!items.length)
    return (
      <Card className="flex flex-col items-center gap-2 p-10 text-center">
        <FileText className="size-8 text-zinc-300" />
        <p className="text-sm font-medium text-zinc-700">No comparisons yet</p>
        <p className="max-w-xs text-xs text-zinc-500">
          Upload an original and a revised PDF. Redline aligns the sections, finds every change and explains the material ones.
        </p>
      </Card>
    );
  return (
    <Card className="divide-y divide-zinc-100 overflow-hidden">
      {items.map((c) => (
        <ComparisonRow key={c.id} c={c} workspaceId={workspaceId} />
      ))}
    </Card>
  );
}
