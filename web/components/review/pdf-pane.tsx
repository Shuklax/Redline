"use client";

// Loaded with next/dynamic({ ssr: false }): pdf.js needs the browser.
import { useEffect, useImperativeHandle, useMemo, useRef, useState, type RefObject } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import type { PageSize } from "@/lib/types";
import { cx } from "../ui";
import type { FocusRequest, Overlay, PaneController } from "./overlays";

// Must be set in the same module that renders <Document>/<Page> (see react-pdf README).
pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();

const GAP = 12; // px between pages
const PAD = 12; // px padding around the page column
const FALLBACK_PAGE: PageSize = { width: 595, height: 842 }; // A4 in points

const VARIANT_CLASS: Record<Overlay["variant"], { active: string; idle: string }> = {
  removed: {
    active: "bg-red-500/25 ring-2 ring-red-500 mix-blend-multiply",
    idle: "bg-red-400/12 hover:bg-red-400/30 mix-blend-multiply",
  },
  inserted: {
    active: "bg-emerald-500/25 ring-2 ring-emerald-600 mix-blend-multiply",
    idle: "bg-emerald-400/12 hover:bg-emerald-400/30 mix-blend-multiply",
  },
  evidence: { active: "ring-2 ring-amber-500 bg-amber-200/10", idle: "hidden" },
  focus: { active: "bg-amber-300/35 ring-2 ring-amber-500 mix-blend-multiply", idle: "bg-amber-300/20" },
  security: {
    active: "bg-fuchsia-500/15 outline-2 outline-dashed outline-fuchsia-600",
    idle: "bg-fuchsia-500/10 outline-1 outline-dashed outline-fuchsia-500",
  },
};

export interface PdfPaneProps {
  label: string;
  filename: string;
  fileUrl: string;
  pages: PageSize[];
  overlays: Overlay[];
  focus: FocusRequest | null;
  controller?: RefObject<PaneController | null>;
  onUserScroll?: (ratio: number) => void;
  onOverlayClick?: (findingId: string) => void;
  tone: "old" | "new";
}

export default function PdfPane({
  label,
  filename,
  fileUrl,
  pages,
  overlays,
  focus,
  controller,
  onUserScroll,
  onOverlayClick,
  tone,
}: PdfPaneProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const suppressUntil = useRef(0);
  const [width, setWidth] = useState(0);
  const [numPages, setNumPages] = useState<number | null>(null);
  const [visible, setVisible] = useState<Set<number>>(() => new Set([0, 1]));
  const [loadError, setLoadError] = useState<string | null>(null);

  const renderWidth = Math.max(200, Math.min(width - PAD * 2, 1100));
  const count = numPages ?? pages.length;
  const sizes = useMemo(() => Array.from({ length: count }, (_, i) => pages[i] ?? pages[0] ?? FALLBACK_PAGE), [count, pages]);
  const scales = useMemo(() => sizes.map((s) => renderWidth / s.width), [sizes, renderWidth]);
  const offsets = useMemo(() => {
    const out: number[] = [];
    let y = PAD;
    sizes.forEach((s, i) => {
      out.push(y);
      y += s.height * scales[i] + GAP;
    });
    return out;
  }, [sizes, scales]);

  // Track the pane width so pages fit the column.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Only rasterise pages near the viewport.
  useEffect(() => {
    const root = scrollRef.current;
    if (!root || !count) return;
    const io = new IntersectionObserver(
      (entries) => {
        setVisible((prev) => {
          const next = new Set(prev);
          for (const e of entries) {
            const i = Number((e.target as HTMLElement).dataset.page);
            if (e.isIntersecting) next.add(i);
          }
          return next;
        });
      },
      { root, rootMargin: "800px 0px" },
    );
    root.querySelectorAll("[data-page]").forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, [count, renderWidth]);

  // Jump to a requested location (finding, flag or citation).
  useEffect(() => {
    const el = scrollRef.current;
    if (!focus || !el || !scales.length) return;
    const page = Math.min(focus.page, count - 1);
    const top = offsets[page] + focus.y * scales[page] - el.clientHeight * 0.3;
    suppressUntil.current = Date.now() + 900;
    el.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
  }, [focus, offsets, scales, count]);

  useImperativeHandle(
    controller,
    () => ({
      scrollToRatio(ratio: number) {
        const el = scrollRef.current;
        if (!el) return;
        suppressUntil.current = Date.now() + 120;
        el.scrollTop = ratio * (el.scrollHeight - el.clientHeight);
      },
    }),
    [],
  );

  function handleScroll() {
    const el = scrollRef.current;
    if (!el || !onUserScroll || Date.now() < suppressUntil.current) return;
    const max = el.scrollHeight - el.clientHeight;
    if (max > 0) onUserScroll(el.scrollTop / max);
  }

  const byPage = useMemo(() => {
    const m = new Map<number, Overlay[]>();
    for (const o of overlays) {
      const list = m.get(o.page) ?? [];
      list.push(o);
      m.set(o.page, list);
    }
    // Draw idle overlays first so active ones sit on top.
    for (const list of m.values()) list.sort((a, b) => Number(a.active) - Number(b.active));
    return m;
  }, [overlays]);

  const totalHeight = offsets.length ? offsets[offsets.length - 1] + sizes[sizes.length - 1].height * scales[scales.length - 1] + PAD : 0;

  return (
    <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-zinc-100">
      <div className="flex h-9 shrink-0 items-center gap-2 border-b border-zinc-200 bg-white px-3 text-xs">
        <span className={cx("size-2 rounded-full", tone === "old" ? "bg-red-500" : "bg-emerald-500")} />
        <span className="font-semibold text-zinc-800">{label}</span>
        <span className="truncate text-zinc-500" title={filename}>
          {filename}
        </span>
        <span className="ml-auto shrink-0 text-zinc-400">{count ? `${count} page${count === 1 ? "" : "s"}` : ""}</span>
      </div>
      <div ref={scrollRef} onScroll={handleScroll} className="thin-scroll relative min-h-0 flex-1 overflow-auto">
        {loadError ? (
          <div className="m-4 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">Couldn&apos;t load the PDF: {loadError}</div>
        ) : (
          width > 0 && (
            <Document
              file={fileUrl}
              onLoadSuccess={(pdf) => setNumPages(pdf.numPages)}
              onLoadError={(e) => setLoadError(e.message)}
              loading={<div className="p-6 text-sm text-zinc-500">Loading PDF…</div>}
            >
              <div className="relative" style={{ height: totalHeight }}>
                {sizes.map((size, i) => {
                  const scale = scales[i];
                  return (
                    <div
                      key={i}
                      data-page={i}
                      className="absolute overflow-hidden bg-white shadow-sm ring-1 ring-zinc-200"
                      style={{ top: offsets[i], left: PAD, width: renderWidth, height: size.height * scale }}
                    >
                      {visible.has(i) && (
                        <Page
                          pageNumber={i + 1}
                          width={renderWidth}
                          renderTextLayer={false}
                          renderAnnotationLayer={false}
                          loading={null}
                        />
                      )}
                      {byPage.get(i)?.map((o) => {
                        const pad = 1.5;
                        const style = {
                          left: o.x0 * scale - pad,
                          top: o.y0 * scale - pad,
                          width: Math.max((o.x1 - o.x0) * scale, 2) + pad * 2,
                          height: (o.y1 - o.y0) * scale + pad * 2,
                        };
                        const cls = o.active ? VARIANT_CLASS[o.variant].active : VARIANT_CLASS[o.variant].idle;
                        const clickable = Boolean(o.findingId && onOverlayClick);
                        return (
                          <div
                            key={o.key}
                            title={o.title}
                            onClick={clickable ? () => onOverlayClick?.(o.findingId!) : undefined}
                            className={cx(
                              "absolute rounded-[2px] transition-colors",
                              cls,
                              o.active && "hl-pulse",
                              clickable ? "cursor-pointer" : "pointer-events-none",
                            )}
                            style={style}
                          />
                        );
                      })}
                      <span className="pointer-events-none absolute right-1.5 bottom-1 text-[10px] text-zinc-300">{i + 1}</span>
                    </div>
                  );
                })}
              </div>
            </Document>
          )
        )}
      </div>
    </section>
  );
}
