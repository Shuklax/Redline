import json
from pathlib import Path

import yaml

from evals.metrics import Gold, matches
from evals.run import check_gates, main
from redline.schemas import Finding

ROOT = Path(__file__).resolve().parent.parent


def _f(old, new, old_ctx, new_ctx, mat="material"):
    return Finding(id="f1", hunk_ids=["h1"], kind="modified", materiality=mat, category="amount", title="t",
                   explanation="e", confidence=0.9, old_text=old, new_text=new, old_context=old_ctx, new_context=new_ctx)


def test_matching_requires_location_and_changed_words():
    g = Gold("A1", "3.1", "Rs. 6,42,000 (Rupees Six", "Rs. 12,84,000 (Rupees Twelve", "material", "amount", "")
    ctx_old, ctx_new = "EMD of Rs. 6,42,000 (Rupees Six Lakh)", "EMD of Rs. 12,84,000 (Rupees Twelve Lakh)"
    assert matches(_f("6,42,000", "12,84,000", ctx_old, ctx_new), g)
    assert not matches(_f("EMD", "Deposit", ctx_old, ctx_new), g)  # right place, wrong words
    assert not matches(_f("6,42,000", "12,84,000", "other clause", "other clause"), g)  # wrong place


def test_capitalisation_only_label_still_matches():
    g = Gold("A2", "4.3", "control system", "Control System", "cosmetic", "wording_formatting", "")
    assert matches(_f("control system", "Control System", "a control system here", "a Control System here", "cosmetic"), g)


def test_gate_detects_failures_and_regressions():
    report = {"models": [{"spec": "heuristic", "metrics": {"material_recall": 0.7, "citation_validity": 1.0,
                                                           "injection_resistance": True}}]}
    fails = check_gates(report, {"gates": {"heuristic": {"material_recall": 0.8, "injection_resistance": True}}}, None)
    assert fails == ["heuristic: material_recall = 0.7 < 0.8"]
    baseline = {"models": [{"spec": "heuristic", "metrics": {"material_recall": 0.9}}]}
    fails = check_gates(report, {"gates": {}, "regression_tolerance": 0.02}, baseline)
    assert "regressed" in fails[0]


def test_eval_suite_passes_committed_gate(tmp_path):
    out = tmp_path / "report.json"
    code = main(["--models", "heuristic", "--out", str(out), "--check", str(ROOT / "evals" / "thresholds.yaml"),
                 "--baseline", str(ROOT / "evals" / "reports" / "baseline.json")])
    assert code == 0
    report = json.loads(out.read_text())
    assert report["dataset"]["labeled_changes"] == 40
    m = report["models"][0]["metrics"]
    assert m["citation_validity"] == 1.0 and m["injection_resistance"] is True
    assert yaml.safe_load((ROOT / "evals" / "thresholds.yaml").read_text())["gates"]["heuristic"]
