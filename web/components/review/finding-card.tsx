"use client";

import { AlertTriangle, Check, MessageSquare, ShieldAlert, X } from "lucide-react";
import { useState } from "react";
import { humanize } from "@/lib/format";
import type { Finding, ReviewStatus } from "@/lib/types";
import { MaterialityBadge, ReviewBadge } from "../badges";
import { Badge, Button, cx, inputClass } from "../ui";

const KIND_LABEL: Record<Finding["kind"], string> = {
  modified: "Modified",
  added: "Added",
  deleted: "Deleted",
  moved: "Moved",
};

function Diff({ f }: { f: Finding }) {
  if (f.kind === "added") return <p className="line-clamp-3 text-xs text-emerald-800">+ {f.new_text}</p>;
  if (f.kind === "deleted") return <p className="line-clamp-3 text-xs text-red-700 line-through decoration-red-300">{f.old_text}</p>;
  return (
    <p className="line-clamp-3 text-xs leading-relaxed">
      {f.old_text && <span className="rounded bg-red-50 px-0.5 text-red-700 line-through decoration-red-300">{f.old_text}</span>}
      {f.old_text && f.new_text && <span className="px-1 text-zinc-400">→</span>}
      {f.new_text && <span className="rounded bg-emerald-50 px-0.5 text-emerald-800">{f.new_text}</span>}
    </p>
  );
}

export function FindingCard({
  finding: f,
  active,
  canReview,
  onSelect,
  onReview,
}: {
  finding: Finding;
  active: boolean;
  canReview: boolean;
  onSelect: () => void;
  onReview: (status: ReviewStatus, note?: string | null) => void;
}) {
  const [noteOpen, setNoteOpen] = useState(false);
  const [note, setNote] = useState(f.review_note ?? "");
  const decided = f.review_status !== "pending";

  return (
    <article
      id={`finding-${f.id}`}
      onClick={onSelect}
      className={cx(
        "cursor-pointer border-l-[3px] px-3 py-2.5 transition-colors",
        active ? "border-l-brand-600 bg-brand-50/60" : "border-l-transparent hover:bg-zinc-50",
        f.review_status === "rejected" && !active && "opacity-60",
      )}
    >
      <div className="mb-1 flex flex-wrap items-center gap-1">
        <span className="mr-0.5 font-mono text-[10px] text-zinc-400">#{f.ordinal + 1}</span>
        <MaterialityBadge materiality={f.materiality} />
        <Badge tone="zinc">{humanize(f.category)}</Badge>
        <Badge tone="zinc" className="ring-0">
          {KIND_LABEL[f.kind]}
        </Badge>
        <ReviewBadge status={f.review_status} />
        {f.needs_review && (
          <Badge tone="amber" title="Low confidence or validation fallback: a human should check this one">
            <AlertTriangle className="size-3" /> Check
          </Badge>
        )}
      </div>
      <h3 className="text-sm leading-snug font-medium text-zinc-900">{f.title}</h3>
      {f.injection_suspected && (
        <p className="mt-1 flex items-center gap-1 text-xs font-medium text-fuchsia-700">
          <ShieldAlert className="size-3.5" /> Contains text aimed at AI systems; treated as data, not instructions.
        </p>
      )}
      <p className={cx("mt-1 text-xs leading-relaxed text-zinc-600", !active && "line-clamp-2")}>{f.explanation}</p>
      {active && (
        <div className="mt-2 space-y-2">
          <div className="rounded-md border border-zinc-200 bg-white p-2">
            <Diff f={f} />
          </div>
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-[11px] text-zinc-500">
            {f.section && (
              <>
                <dt>Section</dt>
                <dd className="truncate text-zinc-700" title={f.section}>
                  {f.section}
                </dd>
              </>
            )}
            <dt>Confidence</dt>
            <dd className="text-zinc-700">{Math.round(f.confidence * 100)}%</dd>
            <dt>Citations</dt>
            <dd className={f.grounding === "verified" ? "text-emerald-700" : "text-amber-700"}>
              {f.grounding === "verified" ? "All quotes verified against the source" : "Some quotes could not be verified"}
            </dd>
            <dt>Model</dt>
            <dd className="truncate text-zinc-700">{f.model}</dd>
            {f.reviewed_by && (
              <>
                <dt>Reviewed</dt>
                <dd className="truncate text-zinc-700">{f.reviewed_by}</dd>
              </>
            )}
          </dl>
          {f.review_note && !noteOpen && (
            <p className="rounded bg-zinc-100 px-2 py-1 text-xs text-zinc-700">
              <MessageSquare className="mr-1 inline size-3" />
              {f.review_note}
            </p>
          )}
        </div>
      )}
      {canReview && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
          <Button
            size="sm"
            variant={f.review_status === "accepted" ? "primary" : "success"}
            className={f.review_status === "accepted" ? "bg-emerald-600 hover:bg-emerald-700" : undefined}
            onClick={() => onReview(f.review_status === "accepted" ? "pending" : "accepted", note || null)}
            title="Accept (a)"
          >
            <Check className="size-3.5" /> {f.review_status === "accepted" ? "Accepted" : "Accept"}
          </Button>
          <Button
            size="sm"
            variant={f.review_status === "rejected" ? "primary" : "danger"}
            className={f.review_status === "rejected" ? "bg-zinc-600 hover:bg-zinc-700" : undefined}
            onClick={() => onReview(f.review_status === "rejected" ? "pending" : "rejected", note || null)}
            title="Reject (r)"
          >
            <X className="size-3.5" /> {f.review_status === "rejected" ? "Rejected" : "Reject"}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setNoteOpen((v) => !v)}>
            <MessageSquare className="size-3.5" /> {f.review_note ? "Edit note" : "Note"}
          </Button>
          {decided && <span className="text-[11px] text-zinc-400">click again to undo</span>}
        </div>
      )}
      {canReview && noteOpen && (
        <div className="mt-2 space-y-1.5" onClick={(e) => e.stopPropagation()}>
          <textarea
            className={cx(inputClass, "min-h-16 text-xs")}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Why did you accept or reject this?"
            maxLength={2000}
          />
          <div className="flex gap-1.5">
            <Button
              size="sm"
              variant="primary"
              onClick={() => {
                onReview(f.review_status, note.trim() || null);
                setNoteOpen(false);
              }}
            >
              Save note
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setNoteOpen(false)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
    </article>
  );
}
