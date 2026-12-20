"use client";

import { MessageCircleQuestion, Send, X } from "lucide-react";
import { Fragment, useState, type FormEvent, type ReactNode } from "react";
import { api, errorMessage } from "@/lib/api";
import { modelLabel, usd } from "@/lib/format";
import type { AskCitation, AskResponse, ModelOption } from "@/lib/types";
import { Badge, Button, ErrorNote, Spinner, cx, inputClass } from "../ui";

interface Turn {
  question: string;
  response?: AskResponse;
  error?: string;
}

const SUGGESTIONS = ["What changed in the payment terms?", "Did any deadlines move?", "Which eligibility criteria changed?"];

function chipTone(c: AskCitation) {
  if (c.kind === "finding") return "border-zinc-300 bg-zinc-50 text-zinc-700 hover:bg-zinc-100";
  return c.kind === "old"
    ? "border-red-200 bg-red-50 text-red-700 hover:bg-red-100"
    : "border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100";
}

function AnswerText({ text, citations, onJump }: { text: string; citations: AskCitation[]; onJump: (c: AskCitation) => void }) {
  const byId = new Map(citations.map((c) => [c.source_id, c]));
  const parts = text.split(/(\[[ONF]\d+(?:\s*,\s*[ONF]\d+)*\])/g);
  return (
    <p className="text-sm leading-relaxed whitespace-pre-line text-zinc-800">
      {parts.map((part, i) => {
        const m = part.match(/^\[(.+)\]$/);
        if (!m) return <Fragment key={i}>{part}</Fragment>;
        const ids = m[1].split(/\s*,\s*/);
        return (
          <Fragment key={i}>
            {ids.map((id) => {
              const c = byId.get(id);
              return (
                <button
                  key={id}
                  disabled={!c}
                  onClick={() => c && onJump(c)}
                  className={cx(
                    "mx-0.5 inline-flex rounded border px-1 align-baseline font-mono text-[10px] leading-4",
                    c ? chipTone(c) : "border-zinc-200 text-zinc-400",
                  )}
                  title={c ? c.quote : "Source not cited"}
                >
                  {id}
                </button>
              );
            })}
          </Fragment>
        );
      })}
    </p>
  );
}

export function AskPanel({
  comparisonId,
  defaultModel,
  models,
  onJump,
  onClose,
  disabled,
}: {
  comparisonId: string;
  defaultModel: string;
  models: ModelOption[];
  onJump: (c: AskCitation) => void;
  onClose: () => void;
  disabled?: ReactNode;
}) {
  const [question, setQuestion] = useState("");
  const [model, setModel] = useState(defaultModel);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const available = models.filter((m) => m.available);

  async function ask(q: string) {
    if (!q.trim() || busy) return;
    setBusy(true);
    setQuestion("");
    setTurns((t) => [{ question: q }, ...t]);
    try {
      const response = await api<AskResponse>(`/api/comparisons/${comparisonId}/ask`, {
        method: "POST",
        json: { question: q, model },
      });
      setTurns((t) => [{ question: q, response }, ...t.slice(1)]);
    } catch (e) {
      setTurns((t) => [{ question: q, error: errorMessage(e) }, ...t.slice(1)]);
    } finally {
      setBusy(false);
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    void ask(question);
  }

  return (
    <aside className="absolute inset-y-0 right-0 z-20 flex w-full max-w-md flex-col border-l border-zinc-200 bg-white shadow-xl">
      <div className="flex h-11 shrink-0 items-center gap-2 border-b border-zinc-200 px-4">
        <MessageCircleQuestion className="size-4 text-brand-600" />
        <h2 className="text-sm font-semibold">Ask about these documents</h2>
        <button onClick={onClose} className="ml-auto rounded p-1 text-zinc-500 hover:bg-zinc-100" aria-label="Close">
          <X className="size-4" />
        </button>
      </div>
      {disabled ? (
        <div className="p-4 text-sm text-zinc-500">{disabled}</div>
      ) : (
        <>
          <form onSubmit={submit} className="space-y-2 border-b border-zinc-100 p-4">
            <textarea
              className={cx(inputClass, "min-h-20 resize-none")}
              placeholder="e.g. How did the bid security change?"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void ask(question);
                }
              }}
              maxLength={1000}
            />
            <div className="flex items-center gap-2">
              <select className={cx(inputClass, "h-8 py-0 text-xs")} value={model} onChange={(e) => setModel(e.target.value)}>
                {(available.length ? available : models).map((m) => (
                  <option key={m.spec} value={m.spec}>
                    {modelLabel(m.spec)}
                  </option>
                ))}
              </select>
              <Button type="submit" variant="primary" size="sm" loading={busy} disabled={question.trim().length < 3}>
                <Send className="size-3.5" /> Ask
              </Button>
            </div>
            {!turns.length && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => void ask(s)}
                    className="rounded-full border border-zinc-200 px-2.5 py-1 text-xs text-zinc-600 hover:bg-zinc-50"
                  >
                    {s}
                  </button>
                ))}
              </div>
            )}
          </form>
          <div className="thin-scroll min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
            {turns.map((t, i) => (
              <div key={turns.length - i} className="space-y-2">
                <p className="text-sm font-medium text-zinc-900">{t.question}</p>
                {!t.response && !t.error && <Spinner label="Retrieving passages and drafting a cited answer…" />}
                {t.error && <ErrorNote>{t.error}</ErrorNote>}
                {t.response && (
                  <div className="space-y-2 rounded-md border border-zinc-200 bg-zinc-50/60 p-3">
                    {!t.response.answerable && <Badge tone="amber">Not answerable from these documents</Badge>}
                    <AnswerText text={t.response.answer} citations={t.response.citations} onJump={onJump} />
                    {t.response.citations.length > 0 && (
                      <ul className="space-y-1 border-t border-zinc-200 pt-2">
                        {t.response.citations.map((c, j) => (
                          <li key={`${c.source_id}-${j}`}>
                            <button
                              onClick={() => onJump(c)}
                              className="flex w-full items-start gap-2 rounded px-1 py-0.5 text-left text-xs hover:bg-white"
                            >
                              <span className={cx("shrink-0 rounded border px-1 font-mono text-[10px]", chipTone(c))}>{c.source_id}</span>
                              <span className="line-clamp-2 text-zinc-600">&ldquo;{c.quote}&rdquo;</span>
                            </button>
                          </li>
                        ))}
                      </ul>
                    )}
                    <p className="text-[11px] text-zinc-400">
                      {modelLabel(t.response.model)} · {usd(t.response.usage?.cost_usd ?? 0)}
                      {t.response.unverified?.length ? ` · ${t.response.unverified.length} unverified quote(s)` : ""}
                    </p>
                  </div>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </aside>
  );
}
