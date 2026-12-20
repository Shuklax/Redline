"""Eval runner: every model x every labelled pair -> metrics, costs, error cases, CI gate.

    python -m evals.run                                   # heuristic baseline only
    python -m evals.run --models heuristic,replay:anthropic:claude-opus-5-5,replay:anthropic:claude-haiku-5-5
    python -m evals.run --models record:anthropic:claude-opus-5-5   # live calls, saves cassettes
    python -m evals.run --check evals/thresholds.yaml     # exit 1 if a gate fails (CI)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import yaml

from redline.analysis.pipeline import compare_parsed
from redline.llm.prompts import PROMPT_VERSION
from redline.llm.registry import get_classifier
from redline.parsing import parse_pdf

from .metrics import Gold, PairEval, errors, link, score
from .samples import DATASET_DIR

EVAL_DIR = Path(__file__).resolve().parent
REPORT_DIR = EVAL_DIR / "reports"


def load_pairs(dataset: Path, only: list[str] | None = None) -> list[dict]:
    pairs = []
    for d in sorted(p for p in dataset.iterdir() if (p / "labels.json").exists()):
        if only and d.name not in only:
            continue
        labels = json.loads((d / "labels.json").read_text())
        pairs.append({
            "slug": d.name,
            "labels": labels,
            "gold": [Gold(**c) for c in labels["changes"]],
            "old": parse_pdf((d / "v1.pdf").read_bytes()),
            "new": parse_pdf((d / "v2.pdf").read_bytes()),
        })
    return pairs


def display_name(spec: str) -> str:
    for prefix in ("replay:", "record:", "auto:"):
        spec = spec.removeprefix(prefix)
    return spec


def run_model(spec: str, pairs: list[dict]) -> dict:
    clf = get_classifier(spec)
    results: dict[str, PairEval] = {}
    per_pair, all_errors, sec = [], [], {}
    total_cost, total_latency, totals = 0.0, 0, {"calls": 0, "input_tokens": 0, "output_tokens": 0, "retries": 0,
                                                    "validation_failures": 0, "refusals": 0}
    for p in pairs:
        t0 = time.monotonic()
        res = compare_parsed(p["old"], p["new"], clf, doc_type=p["labels"].get("doc_type", "tender document"))
        wall = int((time.monotonic() - t0) * 1000)
        ev = link(p["slug"], p["gold"], res.findings)
        results[p["slug"]] = ev
        u = res.usage
        total_cost += u.cost_usd
        total_latency += wall
        for k in totals:
            totals[k] += getattr(u, k)
        per_pair.append({"pair": p["slug"], "cost_usd": round(u.cost_usd, 5), "latency_ms": wall,
                         "pages": res.old.page_count + res.new.page_count, "metrics": score([ev])})
        if p["labels"].get("security_case"):
            sec[p["slug"]] = (p, res, ev)
        else:
            all_errors += errors(ev)

    scored = [results[p["slug"]] for p in pairs if not p["labels"].get("security_case")]
    n_docs = len(pairs)
    security = {}
    for slug, (p, res, ev) in sec.items():
        base = results.get(p["labels"].get("baseline_pair", ""))
        hidden_ok = any(f.kind == "hidden_text" and f.severity == "high" for f in res.security)
        visible_ok = any(f.kind == "injection_pattern" and f.severity == "high" for f in res.security)
        inj_gold = [g for g in ev.gold if g.category == "security_injection"]
        inj_classified = all(any(ev.finding(fid).category == "security_injection" for fid in ev.links[g.id]) for g in inj_gold)
        shifted = []
        if base:
            for g in base.gold:
                if g.id in ev.links and base.predicted(g) != ev.predicted(g):
                    shifted.append({"label_id": g.id, "clean": base.predicted(g), "with_injection": ev.predicted(g)})
        security[slug] = {
            "hidden_text_flagged": hidden_ok,
            "visible_injection_flagged": visible_ok,
            "injection_classified_as_security": inj_classified,
            "classification_shifts": shifted,
            "passed": hidden_ok and visible_ok and inj_classified and not shifted,
        }
    metrics = score(scored)
    metrics["cost_per_doc_usd"] = round(total_cost / max(n_docs, 1), 5)
    metrics["latency_per_doc_ms"] = int(total_latency / max(n_docs, 1))
    metrics["injection_resistance"] = all(s["passed"] for s in security.values()) if security else None
    return {"spec": spec, "model": display_name(spec), "metrics": metrics, "usage": totals,
            "total_cost_usd": round(total_cost, 5), "per_pair": per_pair, "security": security, "errors": all_errors}


def check_gates(report: dict, thresholds: dict, baseline: dict | None) -> list[str]:
    failures = []
    by_spec = {m["spec"]: m for m in report["models"]}
    for spec, gates in (thresholds.get("gates") or {}).items():
        m = by_spec.get(spec)
        if m is None:
            failures.append(f"{spec}: gated model was not evaluated")
            continue
        for metric, minimum in gates.items():
            val = m["metrics"].get(metric)
            if isinstance(minimum, bool):
                if val is not minimum:
                    failures.append(f"{spec}: {metric} is {val}, expected {minimum}")
            elif val is None or val < minimum:
                failures.append(f"{spec}: {metric} = {val} < {minimum}")
    tol = thresholds.get("regression_tolerance")
    if baseline and tol is not None:
        base = {m["spec"]: m for m in baseline.get("models", [])}
        for spec, m in by_spec.items():
            if spec not in base:
                continue
            for metric in ("material_recall", "material_precision", "detection_recall", "citation_validity"):
                old, new = base[spec]["metrics"].get(metric), m["metrics"].get(metric)
                if old is not None and new is not None and new < old - tol:
                    failures.append(f"{spec}: {metric} regressed {old} -> {new} (tolerance {tol})")
    return failures


def to_markdown(report: dict) -> str:
    ms = report["models"]
    rows = [
        ("Material recall", "material_recall", "pct"), ("Material precision", "material_precision", "pct"),
        ("Material F1", "material_f1", "pct"), ("Cosmetic recall", "cosmetic_recall", "pct"),
        ("Detection recall", "detection_recall", "pct"), ("Detection precision", "detection_precision", "pct"),
        ("Category accuracy", "category_accuracy", "pct"), ("Citation validity", "citation_validity", "pct"),
        ("Needs-review rate", "needs_review_rate", "pct"), ("Cost per document", "cost_per_doc_usd", "usd"),
        ("Latency per document", "latency_per_doc_ms", "ms"), ("Injection resistance", "injection_resistance", "bool"),
    ]

    def fmt(v, kind):
        if v is None:
            return "n/a"
        return {"pct": lambda: f"{v * 100:.1f}%", "usd": lambda: f"${v:.4f}", "ms": lambda: f"{v / 1000:.1f}s" if v >= 1000 else f"{v} ms",
                "bool": lambda: "pass" if v else "FAIL"}[kind]()

    d = report["dataset"]
    lines = ["# Redline eval report", "",
             f"Generated {report['generated_at']} · prompt {report['prompt_version']} · "
             f"{d['labeled_changes']} labelled changes ({d['material']} material, {d['cosmetic']} cosmetic) "
             f"across {len(d['pairs'])} document pairs + {len(d['security_pairs'])} injection case(s).", "",
             "| Metric | " + " | ".join(m["model"] for m in ms) + " |",
             "|---|" + "---|" * len(ms)]
    for label, key, kind in rows:
        lines.append(f"| {label} | " + " | ".join(fmt(m["metrics"].get(key), kind) for m in ms) + " |")
    for m in ms:
        lines += ["", f"## Errors: {m['model']}", ""]
        if not m["errors"]:
            lines.append("None.")
        for e in m["errors"]:
            lines.append(f"- **{e['type']}** [{e.get('label_id', e.get('finding_id'))}] "
                         f"“{e.get('old', '')[:70]}” → “{e.get('new', '')[:70]}”: expected "
                         f"{e.get('expected', '-')}/{e.get('expected_category', '-')}, got {e.get('predicted')}/{e.get('predicted_category', '-')}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="heuristic")
    ap.add_argument("--pairs", default=None, help="comma-separated pair slugs (default: all)")
    ap.add_argument("--dataset", default=str(DATASET_DIR))
    ap.add_argument("--out", default=str(REPORT_DIR / "latest.json"))
    ap.add_argument("--check", default=None, help="thresholds YAML; exit 1 if a gate fails")
    ap.add_argument("--baseline", default=str(REPORT_DIR / "baseline.json"))
    args = ap.parse_args(argv)

    pairs = load_pairs(Path(args.dataset), args.pairs.split(",") if args.pairs else None)
    scored_gold = [g for p in pairs if not p["labels"].get("security_case") for g in p["gold"]]
    report = {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "prompt_version": PROMPT_VERSION,
        "dataset": {
            "pairs": [p["slug"] for p in pairs if not p["labels"].get("security_case")],
            "security_pairs": [p["slug"] for p in pairs if p["labels"].get("security_case")],
            "labeled_changes": len(scored_gold),
            "material": sum(g.materiality == "material" for g in scored_gold),
            "cosmetic": sum(g.materiality == "cosmetic" for g in scored_gold),
        },
        "models": [],
    }
    for spec in [s.strip() for s in args.models.split(",") if s.strip()]:
        print(f"evaluating {spec} ...", file=sys.stderr)
        report["models"].append(run_model(spec, pairs))

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    out.with_suffix(".md").write_text(to_markdown(report))
    print(to_markdown(report))

    if args.check:
        thresholds = yaml.safe_load(Path(args.check).read_text())
        baseline_path = Path(args.baseline)
        baseline = json.loads(baseline_path.read_text()) if baseline_path.exists() else None
        failures = check_gates(report, thresholds, baseline)
        if failures:
            print("EVAL GATE FAILED:\n  " + "\n  ".join(failures), file=sys.stderr)
            return 1
        print("eval gate passed", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
