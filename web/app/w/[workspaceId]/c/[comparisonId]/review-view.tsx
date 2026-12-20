"use client";

import { Keyboard } from "lucide-react";
import dynamic from "next/dynamic";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from "react";
import { AskPanel } from "@/components/review/ask-panel";
import { FindingCard } from "@/components/review/finding-card";
import { firstBox, type FocusRequest, type Overlay, type PaneController } from "@/components/review/overlays";
import { ReviewHeader } from "@/components/review/review-header";
import { SecurityBanner } from "@/components/review/security-banner";
import { ErrorNote, PageLoading, Spinner, cx } from "@/components/ui";
import { useWorkspace } from "@/components/workspace-shell";
import { api, errorMessage } from "@/lib/api";
import { ROLE_RANK } from "@/lib/format";
import { useResource } from "@/lib/hooks";
import type { AskCitation, ComparisonDetail, Finding, HighlightBox, ModelOption, ReviewStatus, SecurityFlag, Side } from "@/lib/types";

const PdfPane = dynamic(() => import("@/components/review/pdf-pane"), {
  ssr: false,
  loading: () => (
    <div className="flex flex-1 items-center justify-center bg-zinc-100">
      <Spinner label="Loading viewer…" />
    </div>
  ),
});

type Filter = "all" | "material" | "cosmetic" | "needs_review" | "pending" | "accepted" | "rejected";

const FILTERS: { key: Filter; label: string; test: (f: Finding) => boolean }[] = [
  { key: "all", label: "All", test: () => true },
  { key: "material", label: "Material", test: (f) => f.materiality === "material" },
  { key: "cosmetic", label: "Cosmetic", test: (f) => f.materiality === "cosmetic" },
  { key: "needs_review", label: "Needs review", test: (f) => f.needs_review },
  { key: "pending", label: "Pending", test: (f) => f.review_status === "pending" },
  { key: "accepted", label: "Accepted", test: (f) => f.review_status === "accepted" },
  { key: "rejected", label: "Rejected", test: (f) => f.review_status === "rejected" },
];

const isRunning = (c: ComparisonDetail) => c.status !== "done" && c.status !== "failed";

interface Extra {
  side: Side;
  boxes: HighlightBox[];
  variant: "focus" | "security";
  title: string;
}

export function ReviewView() {
  const ws = useWorkspace();
  const { comparisonId } = useParams<{ comparisonId: string }>();
  const { data, error, setData, reload } = useResource<ComparisonDetail>(`/api/comparisons/${comparisonId}`, {
    pollMs: 1500,
    shouldPoll: isRunning,
  });
  const models = useResource<ModelOption[]>("/api/models");

  const [overrides, setOverrides] = useState<Record<string, Partial<Finding>>>({});
  const [activeId, setActiveId] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [focus, setFocus] = useState<{ old: FocusRequest | null; new: FocusRequest | null }>({ old: null, new: null });
  const [extra, setExtra] = useState<Extra | null>(null);
  const [selectNonce, setSelectNonce] = useState(0);
  const [askOpen, setAskOpen] = useState(false);
  const [syncScroll, setSyncScroll] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const oldPane = useRef<PaneController | null>(null);
  const newPane = useRef<PaneController | null>(null);

  const role = data?.your_role ?? ws.role;
  const canReview = ROLE_RANK[role] >= ROLE_RANK.reviewer;

  const findings = useMemo(
    () => (data?.findings ?? []).map((f) => (overrides[f.id] ? { ...f, ...overrides[f.id] } : f)),
    [data, overrides],
  );
  const visible = useMemo(() => findings.filter(FILTERS.find((x) => x.key === filter)!.test), [findings, filter]);
  const counts = useMemo(
    () => Object.fromEntries(FILTERS.map((x) => [x.key, findings.filter(x.test).length])) as Record<Filter, number>,
    [findings],
  );
  const active = findings.find((f) => f.id === activeId) ?? null;

  const jump = useCallback((side: Side, boxes: HighlightBox[]) => {
    const b = firstBox(boxes);
    if (!b) return;
    setFocus((prev) => ({ ...prev, [side]: { page: b.page, y: b.y0, nonce: Date.now() + (side === "old" ? 0 : 1) } }));
  }, []);

  const select = useCallback(
    (f: Finding) => {
      setActiveId(f.id);
      setExtra(null);
      setSelectNonce((n) => n + 1);
      const next: { old: FocusRequest | null; new: FocusRequest | null } = { old: null, new: null };
      for (const side of ["old", "new"] as const) {
        const cites = f.citations.filter((c) => c.side === side);
        const change = cites.filter((c) => c.role === "change").flatMap((c) => c.highlights);
        const b = firstBox(change.length ? change : cites.flatMap((c) => c.highlights));
        if (b) next[side] = { page: b.page, y: b.y0, nonce: Date.now() };
      }
      setFocus((prev) => ({ old: next.old ?? prev.old, new: next.new ?? prev.new }));
      requestAnimationFrame(() => document.getElementById(`finding-${f.id}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" }));
    },
    [],
  );

  const review = useCallback(
    async (f: Finding, status: ReviewStatus, note?: string | null) => {
      const prev = overrides[f.id];
      setOverrides((o) => ({ ...o, [f.id]: { ...o[f.id], review_status: status, review_note: note ?? f.review_note } }));
      try {
        const saved = await api<Finding>(`/api/findings/${f.id}`, {
          method: "PATCH",
          json: { review_status: status, note: note === undefined ? f.review_note : note },
        });
        setOverrides((o) => ({ ...o, [f.id]: saved }));
      } catch (e) {
        setOverrides((o) => {
          const copy = { ...o };
          if (prev) copy[f.id] = prev;
          else delete copy[f.id];
          return copy;
        });
        setToast(errorMessage(e));
      }
    },
    [overrides],
  );

  async function rerun(model: string) {
    try {
      const summary = await api<ComparisonDetail>(`/api/comparisons/${comparisonId}/rerun`, { method: "POST", json: { model } });
      setOverrides({});
      setActiveId(null);
      if (data) setData({ ...data, ...summary, findings: [], security_flags: [] });
      reload();
    } catch (e) {
      setToast(errorMessage(e));
    }
  }

  function showFlag(flag: SecurityFlag) {
    setActiveId(null);
    setExtra({ side: flag.side, boxes: flag.highlights, variant: "security", title: flag.detail });
    setSelectNonce((n) => n + 1);
    jump(flag.side, flag.highlights);
  }

  function jumpToCitation(c: AskCitation) {
    if (c.kind === "finding" && c.finding_id) {
      const f = findings.find((x) => x.id === c.finding_id);
      if (f) {
        if (!visible.includes(f)) setFilter("all");
        select(f);
      }
      return;
    }
    if (c.side && c.highlights.length) {
      setActiveId(null);
      setExtra({ side: c.side, boxes: c.highlights, variant: "focus", title: c.quote });
      setSelectNonce((n) => n + 1);
      jump(c.side, c.highlights);
    }
  }

  // Keyboard review: j/k to move, a/r to accept/reject.
  const onKey = useEffectEvent((e: KeyboardEvent) => {
    const t = e.target as HTMLElement | null;
    if (e.metaKey || e.ctrlKey || e.altKey || (t && (t.closest("input, textarea, select, [contenteditable=true]") !== null))) return;
    if (!visible.length) return;
    const idx = active ? visible.findIndex((f) => f.id === active.id) : -1;
    if (e.key === "j" || e.key === "ArrowDown") {
      e.preventDefault();
      select(visible[Math.min(idx + 1, visible.length - 1)]);
    } else if (e.key === "k" || e.key === "ArrowUp") {
      e.preventDefault();
      select(visible[Math.max(idx - 1, 0)]);
    } else if ((e.key === "a" || e.key === "r") && active && canReview) {
      e.preventDefault();
      const status: ReviewStatus = e.key === "a" ? "accepted" : "rejected";
      void review(active, active.review_status === status ? "pending" : status);
    } else if (e.key === "Escape") {
      setAskOpen(false);
    }
  });
  useEffect(() => {
    const h = (e: KeyboardEvent) => onKey(e);
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => setToast(null), 4000);
    return () => clearTimeout(id);
  }, [toast]);

  const overlays = useMemo(() => {
    const out: Record<Side, Overlay[]> = { old: [], new: [] };
    for (const f of visible) {
      const isActive = f.id === activeId;
      for (const [ci, c] of f.citations.entries()) {
        if (c.role === "evidence" && !isActive) continue;
        const variant = c.role === "evidence" ? "evidence" : c.side === "old" ? "removed" : "inserted";
        c.highlights.forEach((h, hi) => {
          out[c.side].push({
            ...h,
            key: `${f.id}-${ci}-${hi}${isActive ? `-a${selectNonce}` : ""}`,
            variant,
            active: isActive,
            findingId: f.id,
            title: `#${f.ordinal + 1} ${f.title}`,
          });
        });
      }
    }
    for (const flag of data?.security_flags ?? []) {
      flag.highlights.forEach((h, hi) =>
        out[flag.side].push({ ...h, key: `flag-${flag.id}-${hi}`, variant: "security", active: false, title: flag.detail }),
      );
    }
    if (extra) {
      extra.boxes.forEach((h, hi) =>
        out[extra.side].push({ ...h, key: `extra-${selectNonce}-${hi}`, variant: extra.variant, active: true, title: extra.title }),
      );
    }
    return out;
  }, [visible, activeId, data?.security_flags, extra, selectNonce]);

  const selectById = useCallback(
    (id: string) => {
      const f = findings.find((x) => x.id === id);
      if (f) select(f);
    },
    [findings, select],
  );

  if (error && !data) return <ErrorNote className="m-6">{error}</ErrorNote>;
  if (!data) return <PageLoading label="Loading comparison…" />;

  const running = isRunning(data);

  return (
    <div className="flex h-[calc(100dvh-3rem)] min-h-[32rem] flex-col">
      <ReviewHeader
        c={{ ...data, findings }}
        workspaceId={ws.id}
        models={models.data ?? []}
        canReview={canReview}
        syncScroll={syncScroll}
        onToggleSync={() => setSyncScroll((v) => !v)}
        onRerun={rerun}
        onToggleAsk={() => setAskOpen((v) => !v)}
        askOpen={askOpen}
      />
      <SecurityBanner flags={data.security_flags} onShow={showFlag} />
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        {/* Findings */}
        <div className="flex max-h-[45vh] min-h-0 w-full shrink-0 flex-col border-b border-zinc-200 bg-white lg:max-h-none lg:w-[24rem] lg:border-r lg:border-b-0 xl:w-[27rem]">
          <div className="flex flex-wrap gap-1 border-b border-zinc-100 px-3 py-2">
            {FILTERS.map((x) => (
              <button
                key={x.key}
                onClick={() => setFilter(x.key)}
                className={cx(
                  "rounded-full px-2.5 py-1 text-xs font-medium",
                  filter === x.key ? "bg-zinc-900 text-white" : "bg-zinc-100 text-zinc-600 hover:bg-zinc-200",
                )}
              >
                {x.label} <span className={filter === x.key ? "text-zinc-300" : "text-zinc-400"}>{counts[x.key]}</span>
              </button>
            ))}
          </div>
          <div className="thin-scroll min-h-0 flex-1 divide-y divide-zinc-100 overflow-y-auto">
            {running && !findings.length ? (
              <div className="p-6">
                <Spinner label={`${data.status === "queued" ? "Waiting for a worker" : `Stage: ${data.status}`}…`} />
                <p className="mt-2 text-xs text-zinc-500">Findings appear here as soon as the analysis finishes.</p>
              </div>
            ) : visible.length ? (
              visible.map((f) => (
                <FindingCard
                  key={f.id}
                  finding={f}
                  active={f.id === activeId}
                  canReview={canReview}
                  onSelect={() => select(f)}
                  onReview={(status, note) => void review(f, status, note)}
                />
              ))
            ) : (
              <p className="p-6 text-sm text-zinc-500">{findings.length ? "No findings match this filter." : "No differences found."}</p>
            )}
          </div>
          <div className="hidden items-center gap-2 border-t border-zinc-100 px-3 py-1.5 text-[11px] text-zinc-400 lg:flex">
            <Keyboard className="size-3.5" />
            <span>
              <kbd className="font-mono">j</kbd>/<kbd className="font-mono">k</kbd> move
              {canReview && (
                <>
                  {" · "}
                  <kbd className="font-mono">a</kbd> accept · <kbd className="font-mono">r</kbd> reject
                </>
              )}
            </span>
          </div>
        </div>
        {/* Documents */}
        <div className="relative flex min-h-[60vh] min-w-0 flex-1 flex-col md:flex-row lg:min-h-0">
          <PdfPane
            label="Original"
            tone="old"
            filename={data.old_document.filename}
            fileUrl={`/api/documents/${data.old_document.id}/file`}
            pages={data.old_document.pages}
            overlays={overlays.old}
            focus={focus.old}
            controller={oldPane}
            onUserScroll={syncScroll ? (r) => newPane.current?.scrollToRatio(r) : undefined}
            onOverlayClick={selectById}
          />
          <div className="w-px shrink-0 bg-zinc-300" />
          <PdfPane
            label="Revised"
            tone="new"
            filename={data.new_document.filename}
            fileUrl={`/api/documents/${data.new_document.id}/file`}
            pages={data.new_document.pages}
            overlays={overlays.new}
            focus={focus.new}
            controller={newPane}
            onUserScroll={syncScroll ? (r) => oldPane.current?.scrollToRatio(r) : undefined}
            onOverlayClick={selectById}
          />
          {askOpen && (
            <AskPanel
              comparisonId={data.id}
              defaultModel={data.model}
              models={models.data ?? []}
              onJump={jumpToCitation}
              onClose={() => setAskOpen(false)}
              disabled={running ? "Ask becomes available when the analysis finishes." : undefined}
            />
          )}
        </div>
      </div>
      {toast && (
        <div className="fixed bottom-4 left-1/2 z-50 -translate-x-1/2 rounded-md bg-zinc-900 px-4 py-2 text-sm text-white shadow-lg">{toast}</div>
      )}
    </div>
  );
}
