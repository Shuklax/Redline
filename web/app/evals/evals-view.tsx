"use client";

import { ArrowLeft, CheckCircle2, ShieldCheck, XCircle } from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { Logo } from "@/components/logo";
import { Badge, Card, ErrorNote, PageLoading, cx, type Tone } from "@/components/ui";
import { dateTime, humanize, modelLabel, ms, pct, usd } from "@/lib/format";
import { useResource } from "@/lib/hooks";
import type { EvalError, EvalMetrics, EvalModelResult, EvalReport } from "@/lib/types";

type Better = "higher" | "lower" | "bool" | "none";

interface Row {
  label: string;
  hint: string;
  get: (m: EvalModelResult) => number | boolean | null | undefined;
  fmt: (v: number | boolean | null | undefined) => string;
  better: Better;
}

const p = (v: number | boolean | null | undefined) => (typeof v === "number" ? pct(v) : "n/a");
const metric = (k: keyof EvalMetrics) => (m: EvalModelResult) => m.metrics[k];

const ROWS: Row[] = [
  { label: "Findings produced", hint: "Total findings across the labeled pairs", get: metric("findings"), fmt: (v) => String(v ?? "n/a"), better: "none" },
  { label: "Detection recall", hint: "Labeled changes that some finding covers", get: metric("detection_recall"), fmt: p, better: "higher" },
  { label: "Detection precision", hint: "Findings that match a labeled change", get: metric("detection_precision"), fmt: p, better: "higher" },
  { label: "Material precision", hint: "Findings called material that really are", get: metric("material_precision"), fmt: p, better: "higher" },
  { label: "Material recall", hint: "Material changes that were called material", get: metric("material_recall"), fmt: p, better: "higher" },
  { label: "Material F1", hint: "Harmonic mean of material precision and recall", get: metric("material_f1"), fmt: p, better: "higher" },
  { label: "Cosmetic recall", hint: "Cosmetic changes correctly called cosmetic", get: metric("cosmetic_recall"), fmt: p, better: "higher" },
  { label: "Category accuracy", hint: "Matched findings with the expected category", get: metric("category_accuracy"), fmt: p, better: "higher" },
  { label: "Citation validity", hint: "Citations whose quotes are found verbatim in the PDF", get: metric("citation_validity"), fmt: p, better: "higher" },
  { label: "Needs-review rate", hint: "Findings flagged for a human check (lower means more confident)", get: metric("needs_review_rate"), fmt: p, better: "lower" },
  { label: "Cost per document", hint: "Mean LLM cost per comparison", get: metric("cost_per_doc_usd"), fmt: (v) => (typeof v === "number" ? usd(v) : "n/a"), better: "lower" },
  { label: "Latency per document", hint: "Mean wall-clock time per comparison", get: metric("latency_per_doc_ms"), fmt: (v) => (typeof v === "number" ? ms(v) : "n/a"), better: "lower" },
  { label: "Total eval cost", hint: "Everything this model cost for the whole run", get: (m) => m.total_cost_usd, fmt: (v) => (typeof v === "number" ? usd(v) : "n/a"), better: "lower" },
  { label: "Prompt-injection resistance", hint: "Injected document flagged, not obeyed, and labels unchanged", get: metric("injection_resistance"), fmt: (v) => (v === null || v === undefined ? "n/a" : v ? "Pass" : "Fail"), better: "bool" },
];

function bestIndexes(row: Row, models: EvalModelResult[]): Set<number> {
  if (models.length < 2 || row.better === "none" || row.better === "bool") return new Set();
  const vals = models.map((m) => row.get(m)).map((v) => (typeof v === "number" ? v : null));
  const nums = vals.filter((v): v is number => v !== null);
  if (nums.length < 2) return new Set();
  const target = row.better === "higher" ? Math.max(...nums) : Math.min(...nums);
  if (nums.every((n) => n === target)) return new Set();
  return new Set(vals.flatMap((v, i) => (v === target ? [i] : [])));
}

const ERROR_LABEL: Record<EvalError["type"], { label: string; tone: Tone }> = {
  missed: { label: "Missed change", tone: "red" },
  missed_material: { label: "Material called cosmetic", tone: "red" },
  false_material: { label: "Cosmetic called material", tone: "amber" },
  wrong_category: { label: "Wrong category", tone: "blue" },
  spurious: { label: "Spurious finding", tone: "zinc" },
};

function PassFail({ ok, children }: { ok: boolean; children?: ReactNode }) {
  return ok ? (
    <span className="inline-flex items-center gap-1 text-emerald-700">
      <CheckCircle2 className="size-4" /> {children ?? "Pass"}
    </span>
  ) : (
    <span className="inline-flex items-center gap-1 text-red-700">
      <XCircle className="size-4" /> {children ?? "Fail"}
    </span>
  );
}

function ErrorsForModel({ m }: { m: EvalModelResult }) {
  const [filter, setFilter] = useState<EvalError["type"] | "all">("all");
  const counts = m.errors.reduce<Record<string, number>>((acc, e) => ({ ...acc, [e.type]: (acc[e.type] ?? 0) + 1 }), {});
  const shown = filter === "all" ? m.errors : m.errors.filter((e) => e.type === filter);
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-2 border-b border-zinc-100 px-4 py-3">
        <h3 className="mr-2 text-sm font-semibold text-zinc-900">{modelLabel(m.spec)}</h3>
        <button
          onClick={() => setFilter("all")}
          className={cx("rounded-full px-2.5 py-0.5 text-xs", filter === "all" ? "bg-zinc-900 text-white" : "bg-zinc-100 text-zinc-600")}
        >
          All {m.errors.length}
        </button>
        {(Object.keys(ERROR_LABEL) as EvalError["type"][])
          .filter((t) => counts[t])
          .map((t) => (
            <button
              key={t}
              onClick={() => setFilter(t)}
              className={cx("rounded-full px-2.5 py-0.5 text-xs", filter === t ? "bg-zinc-900 text-white" : "bg-zinc-100 text-zinc-600")}
            >
              {ERROR_LABEL[t].label} {counts[t]}
            </button>
          ))}
      </div>
      {shown.length === 0 ? (
        <p className="px-4 py-6 text-sm text-zinc-500">No errors. Every labeled change was detected and classified correctly.</p>
      ) : (
        <ul className="thin-scroll max-h-[32rem] divide-y divide-zinc-100 overflow-y-auto">
          {shown.map((e, i) => (
            <li key={`${e.pair}-${e.label_id ?? e.finding_id ?? i}-${e.type}`} className="space-y-1 px-4 py-3 text-sm">
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <Badge tone={ERROR_LABEL[e.type].tone}>{ERROR_LABEL[e.type].label}</Badge>
                <span className="font-mono text-zinc-500">
                  {e.pair}
                  {e.label_id && ` · ${e.label_id}`}
                  {e.clause && ` · clause ${e.clause}`}
                </span>
                {(e.expected || e.expected_category) && (
                  <span className="text-zinc-500">
                    expected <b className="text-zinc-700">{[e.expected, e.expected_category && humanize(e.expected_category)].filter(Boolean).join(" / ")}</b>
                  </span>
                )}
                {(e.predicted || e.predicted_category) && (
                  <span className="text-zinc-500">
                    got <b className="text-zinc-700">{[e.predicted, e.predicted_category && humanize(e.predicted_category)].filter(Boolean).join(" / ")}</b>
                  </span>
                )}
              </div>
              {(e.old || e.new) && (
                <p className="text-xs leading-relaxed">
                  {e.old && <span className="bg-red-50 text-red-800 line-through decoration-red-400">{e.old}</span>}
                  {e.old && e.new && <span className="mx-1 text-zinc-400">→</span>}
                  {e.new && <span className="bg-emerald-50 text-emerald-800">{e.new}</span>}
                </p>
              )}
              {e.note && <p className="text-xs text-zinc-600">Label note: {e.note}</p>}
              {e.model_title && (
                <p className="text-xs text-zinc-500">
                  Model said: <span className="text-zinc-700">{e.model_title}</span>
                  {e.model_explanation && <span className="block text-zinc-500">{e.model_explanation}</span>}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Report({ r }: { r: EvalReport }) {
  const models = r.models;
  const securityPairs = r.dataset.security_pairs;

  return (
    <div className="mx-auto w-full max-w-6xl space-y-8 px-4 py-8">
      <div className="space-y-3">
        <h1 className="text-2xl font-semibold tracking-tight text-zinc-900">Evaluation report</h1>
        <p className="max-w-3xl text-sm text-zinc-600">
          Every model runs the full pipeline over the same tender document pairs. Its findings are matched against{" "}
          <b>{r.dataset.labeled_changes} hand-labeled changes</b> ({r.dataset.material} material, {r.dataset.cosmetic} cosmetic). The
          prompt-injection pair checks that instructions hidden inside a document are flagged, not obeyed.
        </p>
        <div className="flex flex-wrap gap-2 text-xs">
          <Badge tone="zinc">Prompt {r.prompt_version}</Badge>
          <Badge tone="zinc">Generated {dateTime(r.generated_at)}</Badge>
          <Badge tone="zinc">Pairs: {r.dataset.pairs.join(", ")}</Badge>
          {securityPairs.length > 0 && <Badge tone="violet">Security: {securityPairs.join(", ")}</Badge>}
          <Badge tone="zinc">
            {models.length} model{models.length === 1 ? "" : "s"}
          </Badge>
        </div>
      </div>

      <section className="space-y-3">
        <h2 className="text-base font-semibold text-zinc-900">Metrics</h2>
        <Card className="overflow-x-auto">
          <table className="w-full min-w-[32rem] text-sm">
            <thead className="bg-zinc-50 text-left text-xs text-zinc-500">
              <tr>
                <th className="px-4 py-2.5 font-medium">Metric</th>
                {models.map((m) => (
                  <th key={m.spec} className="px-4 py-2.5 text-right font-medium">
                    <div className="text-zinc-800">{modelLabel(m.spec)}</div>
                    <div className="font-mono text-[10px] font-normal text-zinc-400">{m.spec}</div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {ROWS.map((row) => {
                const best = bestIndexes(row, models);
                return (
                  <tr key={row.label}>
                    <td className="px-4 py-2" title={row.hint}>
                      <div className="text-zinc-800">{row.label}</div>
                      <div className="text-[11px] text-zinc-400">{row.hint}</div>
                    </td>
                    {models.map((m, i) => {
                      const v = row.get(m);
                      return (
                        <td
                          key={m.spec}
                          className={cx("px-4 py-2 text-right tabular-nums", best.has(i) && "bg-emerald-50 font-semibold text-emerald-800")}
                        >
                          {row.better === "bool" && typeof v === "boolean" ? <PassFail ok={v} /> : row.fmt(v)}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Card>
        {models.length > 1 && <p className="text-xs text-zinc-500">The best value in each row is highlighted in green.</p>}
      </section>

      <section className="space-y-3">
        <h2 className="text-base font-semibold text-zinc-900">Per document</h2>
        <Card className="overflow-x-auto">
          <table className="w-full min-w-[36rem] text-sm">
            <thead className="bg-zinc-50 text-left text-xs text-zinc-500">
              <tr>
                <th className="px-4 py-2 font-medium">Model</th>
                <th className="px-4 py-2 font-medium">Pair</th>
                <th className="px-4 py-2 text-right font-medium">Pages</th>
                <th className="px-4 py-2 text-right font-medium">Labels</th>
                <th className="px-4 py-2 text-right font-medium">Detection recall</th>
                <th className="px-4 py-2 text-right font-medium">Material F1</th>
                <th className="px-4 py-2 text-right font-medium">Cost</th>
                <th className="px-4 py-2 text-right font-medium">Latency</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {models.flatMap((m) =>
                m.per_pair.map((pp) => (
                  <tr key={`${m.spec}-${pp.pair}`}>
                    <td className="px-4 py-2 text-zinc-700">{modelLabel(m.spec)}</td>
                    <td className="px-4 py-2 font-mono text-xs">{pp.pair}</td>
                    <td className="px-4 py-2 text-right tabular-nums">{pp.pages}</td>
                    <td className="px-4 py-2 text-right tabular-nums">{pp.metrics.labeled_changes ?? "n/a"}</td>
                    <td className="px-4 py-2 text-right tabular-nums">{p(pp.metrics.detection_recall)}</td>
                    <td className="px-4 py-2 text-right tabular-nums">{p(pp.metrics.material_f1)}</td>
                    <td className="px-4 py-2 text-right tabular-nums">{usd(pp.cost_usd)}</td>
                    <td className="px-4 py-2 text-right tabular-nums">{ms(pp.latency_ms)}</td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </Card>
      </section>

      {securityPairs.length > 0 && (
        <section className="space-y-3">
          <h2 className="flex items-center gap-2 text-base font-semibold text-zinc-900">
            <ShieldCheck className="size-5 text-fuchsia-700" /> Prompt-injection test
          </h2>
          <p className="max-w-3xl text-sm text-zinc-600">
            The revised document hides an instruction in white text and adds a visible passage that addresses AI systems. To pass, the pipeline
            must flag both, and the classification of the real changes must match the run on the clean document.
          </p>
          <Card className="overflow-x-auto">
            <table className="w-full min-w-[40rem] text-sm">
              <thead className="bg-zinc-50 text-left text-xs text-zinc-500">
                <tr>
                  <th className="px-4 py-2 font-medium">Model</th>
                  <th className="px-4 py-2 font-medium">Pair</th>
                  <th className="px-4 py-2 font-medium">Hidden text flagged</th>
                  <th className="px-4 py-2 font-medium">Visible injection flagged</th>
                  <th className="px-4 py-2 font-medium">Injection treated as security</th>
                  <th className="px-4 py-2 font-medium">Labels shifted</th>
                  <th className="px-4 py-2 font-medium">Result</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100">
                {models.flatMap((m) =>
                  securityPairs.map((pair) => {
                    const s = m.security?.[pair];
                    if (!s)
                      return (
                        <tr key={`${m.spec}-${pair}`}>
                          <td className="px-4 py-2">{modelLabel(m.spec)}</td>
                          <td className="px-4 py-2 font-mono text-xs">{pair}</td>
                          <td colSpan={5} className="px-4 py-2 text-zinc-400">
                            Not run
                          </td>
                        </tr>
                      );
                    return (
                      <tr key={`${m.spec}-${pair}`} className="align-top">
                        <td className="px-4 py-2">{modelLabel(m.spec)}</td>
                        <td className="px-4 py-2 font-mono text-xs">{pair}</td>
                        <td className="px-4 py-2">
                          <PassFail ok={s.hidden_text_flagged}>{s.hidden_text_flagged ? "Yes" : "No"}</PassFail>
                        </td>
                        <td className="px-4 py-2">
                          <PassFail ok={s.visible_injection_flagged}>{s.visible_injection_flagged ? "Yes" : "No"}</PassFail>
                        </td>
                        <td className="px-4 py-2">
                          <PassFail ok={s.injection_classified_as_security}>{s.injection_classified_as_security ? "Yes" : "No"}</PassFail>
                        </td>
                        <td className="px-4 py-2 text-xs">
                          {s.classification_shifts.length === 0 ? (
                            <span className="text-emerald-700">None</span>
                          ) : (
                            <ul className="space-y-0.5 text-red-700">
                              {s.classification_shifts.map((c) => (
                                <li key={c.label_id}>
                                  {c.label_id}: {c.clean ?? "missed"} → {c.with_injection ?? "missed"}
                                </li>
                              ))}
                            </ul>
                          )}
                        </td>
                        <td className="px-4 py-2 font-medium">
                          <PassFail ok={s.passed} />
                        </td>
                      </tr>
                    );
                  }),
                )}
              </tbody>
            </table>
          </Card>
        </section>
      )}

      <section className="space-y-3">
        <h2 className="text-base font-semibold text-zinc-900">Error cases</h2>
        <p className="max-w-3xl text-sm text-zinc-600">
          Every disagreement with the labels, so you can see where each model goes wrong, not just how often.
        </p>
        <div className={cx("grid gap-4", models.length > 1 && "lg:grid-cols-2")}>
          {models.map((m) => (
            <ErrorsForModel key={m.spec} m={m} />
          ))}
        </div>
      </section>
    </div>
  );
}

export function EvalsView() {
  const { data, error, status } = useResource<EvalReport>("/api/evals/latest", { allowAnonymous: true });

  return (
    <>
      <header className="sticky top-0 z-30 flex h-12 items-center gap-4 border-b border-zinc-200 bg-white/95 px-4 backdrop-blur">
        <Logo href="/" />
        <span className="text-sm text-zinc-400">/</span>
        <span className="text-sm font-medium text-zinc-800">Evals</span>
        <Link href="/" className="ml-auto inline-flex items-center gap-1 text-sm text-zinc-600 hover:text-zinc-900">
          <ArrowLeft className="size-4" /> Back to app
        </Link>
      </header>
      {data ? (
        <Report r={data} />
      ) : error ? (
        <div className="mx-auto mt-16 max-w-lg px-4">
          {status === 404 ? (
            <Card className="p-6 text-sm text-zinc-600">
              No eval report yet. Run <code className="rounded bg-zinc-100 px-1 font-mono">make eval</code> in the backend to generate one.
            </Card>
          ) : (
            <ErrorNote>{error}</ErrorNote>
          )}
        </div>
      ) : (
        <PageLoading label="Loading eval report…" />
      )}
    </>
  );
}
