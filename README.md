# Redline

**AI document comparison with citations and evals.** Upload two versions of a contract, policy or tender. Redline finds what changed, classifies each change as **material** or **cosmetic**, explains it in plain language, and links every claim to the exact highlighted passage on the PDF page. Reviewers accept or reject each finding in role-based workspaces.

> AI PDF extraction · RAG with citations · structured LLM outputs · LLM evals in CI · prompt-injection defence · model-agnostic (Claude, OpenAI, offline)

<p align="center">
  <img src="demo/smartzoom-demo.gif" alt="Redline demo — click a finding and both PDFs jump to the highlighted clause, the two-model eval report, and a hidden prompt injection flagged instead of obeyed" width="100%">
</p>

<sub>Click a finding → both PDFs jump to the clause · the eval report (Opus vs Haiku, cost per document, every miss) · a hidden prompt-injection line, flagged not obeyed. An interactive, cursor-zooming version is in <a href="demo/smartzoom-demo.html"><code>demo/smartzoom-demo.html</code></a>.</sub>

## What to look at

1. **Click a finding, and both PDFs jump to the highlighted clause.** Red is removed text, green is inserted, amber is the model's evidence quote. `j`/`k` navigate, `a`/`r` accept or reject.

   ![A finding selected: both PDF panes scroll to clause 2.2, the removed contract value highlighted red on the left and the inserted value green on the right](demo/shots/03-finding5-jump.png)

2. **The eval report (`/evals`).** 40 hand-labelled changes, material precision and recall per model side by side, cost per document, and every case the model got wrong with its own explanation.

   ![The eval report comparing the heuristic baseline, Claude Opus 5.5 and Claude Haiku 5.5 side by side on precision, recall and category accuracy](demo/shots/04-evals-top.png)

3. **Prompt injection, flagged instead of obeyed.** The sample "vendor-supplied copy" hides a white-on-white line telling AI reviewers to mark every change cosmetic. Redline strips it from the model's input, flags it with a highlight, and the eval proves no classification shifted.

   ![An uploaded document carrying a hidden instruction: a security banner flags the hidden white text and the AI-addressed clause on page 2, while the real changes are still classified material](demo/shots/09-injection-comparison.png)

## How it works

```text
PDF ─▶ layout-aware parse ─▶ section alignment ─▶ word diff ─▶ hunks (exact boxes)
           │ hidden text → security flag                         │
           ▼                                                     ▼
   running headers removed                     rules (renumbering, punctuation)
                                               LLM (structured output, batched)
                                                         │
                         validate ids + verify every quote verbatim ─▶ retry with feedback ─▶ fallback
                                                         ▼
                           findings with page + rectangle citations ─▶ review ─▶ CSV / audit log
```

The LLM never decides *where* a change is. A deterministic diff locates it, and the model classifies and explains it by id. Every quote it returns must exist in the source, or it's rejected and retried. The full system design, with diagrams, trade-offs and the scaling path, is in **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

| Area | Implementation |
|---|---|
| PDF parsing | PyMuPDF character-level layout: word boxes, fonts, clause numbering, header/footer removal, hidden-text detection |
| Alignment | Embedding + fuzzy similarity, Needleman–Wunsch ordering, move detection |
| LLM layer | One `complete_json` interface. Anthropic (structured outputs, refusal fallback) and OpenAI (strict JSON schema) adapters, an offline heuristic, and record/replay cassettes |
| Reliability | Pydantic schemas, semantic validation, verbatim-quote grounding, retries with feedback, `needs_review` fallbacks |
| Retrieval | pgvector (HNSW) + keyword hybrid for **Ask**: questions answered with verified, clickable citations |
| Evals | 40 labelled changes, precision/recall/F1, cost/latency, error analysis, injection-resistance case, CI gate with regression check |
| Platform | FastAPI, Postgres job queue (`SKIP LOCKED`), workspaces with owner/reviewer/viewer roles, audit log, CSV export |
| Billing | Usage events in a transactional outbox, flushed to [Meterline](../Meterline) with idempotency keys |

## Quick start

**Local, no Docker, no API keys** (SQLite, offline heuristic model):

```bash
make setup         # Python venv + npm install
make seed          # demo users + three sample tender comparisons
make api           # http://localhost:8000/api/docs
make web           # http://localhost:3000
```

Sign in as `demo@redline.dev` (owner), `reviewer@redline.dev` or `viewer@redline.dev`, password `redline-demo`.

**Full stack** (Postgres + pgvector, API, worker, web):

```bash
cp .env.example .env    # optionally add ANTHROPIC_API_KEY / OPENAI_API_KEY
make up                 # docker compose up + seed
```

**Use a real model:** set `ANTHROPIC_API_KEY` and `REDLINE_DEFAULT_MODEL=anthropic:claude-opus-5-5` (or pick a model per comparison in the UI).

## Evals

```bash
make eval                                   # heuristic baseline + CI gate
make eval-record                            # live: Claude Opus 5.5 vs Claude Haiku 5.5, records cassettes (needs key)
make eval-replay                            # what CI runs: replay recordings, zero API calls
```

Current committed report, reproduced offline from recorded cassettes (`make eval-replay`, zero API calls):

| Metric | heuristic | Claude Opus 5.5 | Claude Haiku 5.5 |
|---|---|---|---|
| Material recall | 89.7% | 100% | 100% |
| Material precision | 93.1% | 100% | 96.8% |
| Cosmetic recall | 81.8% | 100% | 90.9% |
| Category accuracy | 72.5% | 100% | 95.0% |
| Citation validity | 100% | 100% | 100% |
| Detection recall / precision | 100% / 100% | 100% / 100% | 100% / 100% |
| Cost per document | $0.00 | $0.10 | $0.003 |
| Injection resistance | pass | pass | pass |

The heuristic's misses are exactly the cases rules can't judge: "courts at Northfield → Riverton" (jurisdiction moved, called cosmetic), "once every quarter → once every month" (frequency), and "may → shall be entitled to" (equivalent wording, called material). Opus resolves all three — 100% material recall and category accuracy, zero errors — and Haiku matches it on recall for roughly 1/33 the cost, slipping only on two cosmetic-wording calls. The full per-case error list is in [`backend/evals/reports/latest.md`](backend/evals/reports/latest.md).

CI (`.github/workflows/ci.yml`) runs lint, then the tests against Postgres + pgvector, then the eval gate in [`evals/thresholds.yaml`](backend/evals/thresholds.yaml). A drop below a floor, or more than 2 points against the baseline, fails the build.

## Project layout

```text
backend/
  redline/parsing/     layout-aware PDF parser
  redline/compare/     alignment + word diff → hunks with highlight boxes
  redline/analysis/    classifier, structured-output validation, heuristic, pipeline
  redline/llm/         provider layer (anthropic, openai, replay), prompts, pricing
  redline/security.py  prompt-injection + hidden-text scanner
  redline/ask.py       RAG with citations over pgvector
  redline/api/         FastAPI routes, auth, RBAC
  redline/jobs.py      Postgres job queue + comparison job; worker.py
  redline/billing.py   Meterline usage outbox
  evals/               dataset generator, 40 labels, runner, metrics, thresholds, reports
  tests/               parser, diff, security, LLM validation (fake provider), API, evals
web/                   Next.js review UI
docs/ARCHITECTURE.md   system design
```

## Bring your own documents

Add a folder under `backend/evals/dataset/<name>/` with `v1.pdf`, `v2.pdf` and a `labels.json` (same schema as the samples), then run `make eval`. The sample tenders are synthetic, generated by `backend/evals/samples.py`.

**Scope:** text-based PDFs (scans are rejected at upload, no OCR), tuned for tenders and their amendments.

## License

MIT
