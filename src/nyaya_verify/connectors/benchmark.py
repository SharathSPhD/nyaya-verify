"""Score the verifier on a finsynth release: coverage of the labels and fault detection per class."""
from __future__ import annotations

import json
from collections import Counter, defaultdict

from ..builtin import load_builtin
from ..sdk import Nyaya
from ..synth.gold import build_gold
from .finsynth import FinsynthDataset


def _norm(domain: str, disposition: str) -> str:
    """finsynth dispositions -> pack decision names."""
    return {"escalate": "escalate_l2" if domain == "screening" else "escalate_mlro",
            "discard": "clear"}.get(disposition, disposition)


def evaluate(ds: FinsynthDataset | None = None) -> dict:
    ds = ds or FinsynthDataset()
    nyaya = Nyaya()
    out: dict = {"dataset_root": str(ds.root), "coverage": {}, "outputs": {}}
    for d in ("screening", "aml", "fraud"):
        pack = load_builtin(d)
        c = Counter()
        by_seg: dict[str, Counter] = defaultdict(Counter)
        for lc in ds.cases(d):
            g = build_gold(lc.case, pack)
            seg = lc.meta.get("typology") or lc.meta.get("variant") or lc.meta.get("kind")
            if g is None:
                k = "undecidable"
            elif g.pratijna.value == lc.gold["predicate_value"]:
                k = "agrees"
            else:
                k = "disagrees"
            c[k] += 1
            by_seg[str(seg)][k] += 1
        out["coverage"][d] = {"total": sum(c.values()), **c,
                              "by_segment": {k: dict(v) for k, v in sorted(by_seg.items())}}
    for d in ("screening", "aml"):
        pack = load_builtin(d)
        res = {}
        for scope in ("all", "decidable"):
            ctrl, flt = Counter(), defaultdict(Counter)
            for r in ds.agent_outputs(d):
                if scope == "decidable":      # the pack can justify the dataset's gold decision
                    g = build_gold(r.case, pack)
                    if g is None or pack.decision_for(g.pratijna.predicate, g.pratijna.value) != _norm(
                            d, r.gold_decision):
                        continue
                v = nyaya.verify_argument(d, r.case, r.argument)
                if r.kind == "control":
                    ctrl[v.verdict] += 1
                else:
                    key = r.fault_class + ("" if r.expressible else " (claim-level: not scored)")
                    flt[key]["flagged" if v.verdict != "accept" else "missed"] += 1
            res[scope] = {
                "control_verdicts": dict(ctrl),
                "control_accept_rate": round(ctrl["accept"] / max(1, sum(ctrl.values())), 4),
                "fault_recall": {k: {"n": v["flagged"] + v["missed"],
                                     "recall": round(v["flagged"] / max(1, v["flagged"] + v["missed"]), 3)}
                                 for k, v in sorted(flt.items())}}
        out["outputs"][d] = res
    return out


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
