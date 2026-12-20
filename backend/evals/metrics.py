"""Match predicted findings to labelled changes and compute quality metrics.

A finding matches a labelled change when (1) it sits in the passage containing the
labelled text and (2) the words it marks as changed overlap the words that actually
changed. One finding may cover several labels (merged edits) and one label may be split
across several findings; both are handled.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher

from redline.schemas import Finding
from redline.text import loose, norm_token, words


@dataclass
class Gold:
    id: str
    clause: str
    old: str
    new: str
    materiality: str
    category: str
    note: str
    alt: list[str] = field(default_factory=list)
    insert_after: str | None = None

    def delta(self) -> tuple[set[str], set[str]]:
        """Tokens that actually changed, case and punctuation preserved (so a
        capitalisation-only label still has a non-empty delta)."""
        a, b = _raw(self.old), _raw(self.new)
        do, dn = set(), set()
        for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if tag != "equal":
                do.update(a[i1:i2])
                dn.update(b[j1:j2])
        return do, dn


def _raw(s: str) -> list[str]:
    return [norm_token(t) for t in s.split()]


def matches(f: Finding, g: Gold) -> bool:
    in_passage = (g.new and loose(g.new) in loose(f.new_context)) or (g.old and loose(g.old) in loose(f.old_context))
    if not in_passage:
        return False
    do, dn = g.delta()
    if do & set(_raw(f.old_text)) or dn & set(_raw(f.new_text)):
        return True
    # Fallback on normalised words, e.g. when a token's trailing punctuation differs.
    wo, wn = {w for t in do for w in words(t)}, {w for t in dn for w in words(t)}
    return bool(wo & set(words(f.old_text))) or bool(wn & set(words(f.new_text)))


@dataclass
class PairEval:
    pair: str
    gold: list[Gold]
    findings: list[Finding]
    links: dict[str, list[str]]  # gold id -> finding ids

    def finding(self, fid: str) -> Finding:
        return next(f for f in self.findings if f.id == fid)

    def predicted(self, g: Gold) -> str | None:
        fs = [self.finding(fid) for fid in self.links[g.id]]
        if not fs:
            return None
        return "material" if any(f.materiality == "material" for f in fs) else "cosmetic"

    def category_ok(self, g: Gold) -> bool:
        ok = {g.category, *g.alt}
        return any(self.finding(fid).category in ok for fid in self.links[g.id])


def link(pair: str, gold: list[Gold], findings: list[Finding]) -> PairEval:
    return PairEval(pair, gold, findings, {g.id: [f.id for f in findings if matches(f, g)] for g in gold})


def _ratio(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


def score(evals: list[PairEval]) -> dict:
    gold_n = material_n = detected = mat_tp = cos_tp = cosmetic_n = cat_ok = 0
    pred_n = pred_matched = pred_material = pred_material_correct = 0
    verified = needs_review = 0
    for e in evals:
        matched_ids = {fid for ids in e.links.values() for fid in ids}
        gold_by_finding: dict[str, list[Gold]] = {}
        for g in e.gold:
            for fid in e.links[g.id]:
                gold_by_finding.setdefault(fid, []).append(g)
        for g in e.gold:
            gold_n += 1
            p = e.predicted(g)
            detected += p is not None
            cat_ok += p is not None and e.category_ok(g)
            if g.materiality == "material":
                material_n += 1
                mat_tp += p == "material"
            else:
                cosmetic_n += 1
                cos_tp += p == "cosmetic"
        for f in e.findings:
            pred_n += 1
            pred_matched += f.id in matched_ids
            verified += f.grounding == "verified"
            needs_review += f.needs_review
            if f.materiality == "material":
                pred_material += 1
                pred_material_correct += any(g.materiality == "material" for g in gold_by_finding.get(f.id, []))
    mp, mr = _ratio(pred_material_correct, pred_material), _ratio(mat_tp, material_n)
    f1 = round(2 * mp * mr / (mp + mr), 4) if mp and mr else 0.0
    return {
        "labeled_changes": gold_n,
        "findings": pred_n,
        "detection_recall": _ratio(detected, gold_n),
        "detection_precision": _ratio(pred_matched, pred_n),
        "material_precision": mp,
        "material_recall": mr,
        "material_f1": f1,
        "cosmetic_recall": _ratio(cos_tp, cosmetic_n),
        "category_accuracy": _ratio(cat_ok, detected),
        "citation_validity": _ratio(verified, pred_n),
        "needs_review_rate": _ratio(needs_review, pred_n),
    }


def errors(e: PairEval) -> list[dict]:
    out = []
    matched_ids = {fid for ids in e.links.values() for fid in ids}
    for g in e.gold:
        p = e.predicted(g)
        fs = [e.finding(fid) for fid in e.links[g.id]]
        base = {"pair": e.pair, "label_id": g.id, "clause": g.clause, "old": g.old, "new": g.new,
                "expected": g.materiality, "expected_category": g.category, "note": g.note}
        if p is None:
            out.append({**base, "type": "missed", "predicted": None})
        elif p != g.materiality:
            out.append({**base, "type": "false_material" if p == "material" else "missed_material",
                        "predicted": p, "predicted_category": fs[0].category,
                        "model_title": fs[0].title, "model_explanation": fs[0].explanation})
        elif not e.category_ok(g):
            out.append({**base, "type": "wrong_category", "predicted": p, "predicted_category": fs[0].category,
                        "model_title": fs[0].title, "model_explanation": fs[0].explanation})
    for f in e.findings:
        if f.id not in matched_ids:
            out.append({"pair": e.pair, "type": "spurious", "finding_id": f.id, "old": f.old_text[:200],
                        "new": f.new_text[:200], "predicted": f.materiality, "predicted_category": f.category,
                        "model_title": f.title, "model_explanation": f.explanation})
    return out
