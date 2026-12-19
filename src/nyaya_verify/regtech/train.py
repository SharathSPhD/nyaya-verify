"""Train + evaluate the ML tier per module on a finsynth release; compare against the rule tier alone."""
from __future__ import annotations

import json
from pathlib import Path

from . import data as D
from .ml import MLTier, auc, split
from .screening import Screener


def _prf(pred: list[int], y: list[int]) -> dict:
    tp = sum(p and t for p, t in zip(pred, y))
    fp = sum(p and not t for p, t in zip(pred, y))
    fn = sum((not p) and t for p, t in zip(pred, y))
    return {"precision": round(tp / (tp + fp), 4) if tp + fp else 0.0,
            "recall": round(tp / (tp + fn), 4) if tp + fn else 0.0, "flagged": tp + fp}


def train_all(release: str | Path | None = None, out_dir: str | Path | None = None, kinds: dict | None = None,
              seed: int = 0, max_neg: int = 6000, heldout: str | Path | None = None) -> dict:
    root = Path(release) if release else D.default_release()
    kinds = {"screening": "gbt", "aml": "gbt", "fraud": "gbt", "aml_case": "gbt", **(kinds or {})}
    rep: dict = {"release": str(root), "seed": seed, "modules": {}}
    sc = Screener(D.load_watchlist(root))
    sets = {"screening": D.screening_training(root, sc)[:2], "aml": D.aml_training(root)[:2],
            "fraud": D.fraud_training(root)[:2],
            "aml_case": D.aml_case_training(root)[:2]}
    for name, (rows, y) in sets.items():
        if y.count(0) > max_neg:        # keep every positive, cap negatives (deterministic stride)
            step = y.count(0) / max_neg
            keep, seen = [], 0.0
            for i, t in enumerate(y):
                if t:
                    keep.append(i)
                else:
                    seen += 1
                    if int(seen / step) != int((seen - 1) / step):
                        keep.append(i)
            rows, y = [rows[i] for i in keep], [y[i] for i in keep]
            rep.setdefault("negatives_capped", {})[name] = max_neg
        a, b, c, d = split(rows, y, 0.3, seed)
        tier = MLTier.train(a, b, kind=kinds[name])
        ev = tier.evaluate(c, d)
        scores = [tier.score(r) for r in c]
        ml = _prf([s >= 0.5 for s in scores], d)
        if name == "screening":
            rule = [r["name_score"] + 0.05 * r["dob_match"] - 0.15 * (r["dob_known"] and not r["dob_match"]) >= sc.cfg.review_threshold for r in c]
        elif name == "aml_case":
            from .typology import LAUNDERING, typology_scores
            rule = [(lambda sc: next(iter(sc)) in LAUNDERING)(typology_scores(r)) for r in c]
        elif name == "aml":
            rule = [any(r[k] for k in r if k.startswith("rule_")) for r in c]
        else:
            rule = [r["travel_kmh"] >= 1000 or r["amount_ratio"] >= 5 or r["velocity_1h"] >= 5 for r in c]
        rep["modules"][name] = {"kind": kinds[name], "n_train": len(a), "n_test": len(c), "pos_rate_test":
                                round(sum(d) / len(d), 4), "ml": {**ev, **ml}, "rules": _prf(rule, d),
                                "rule_auc": round(auc([float(x) for x in rule], d), 4),
                                "top_features": list(getattr(tier.model, "importances", dict)().items())[:5]}
        if out_dir:
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            tier.meta |= {"release": root.name, "seed": seed}
            tier.save(Path(out_dir) / f"{name}.json")
        if heldout:                     # fresh release (different seed): the honest number
            h = {"screening": lambda r: D.screening_training(r)[:2], "aml": lambda r: D.aml_training(r)[:2],
                 "fraud": lambda r: D.fraud_training(r)[:2], "aml_case": lambda r: D.aml_case_training(r)[:2]}[name](Path(heldout))
            hs = [tier.score(r) for r in h[0]]
            rep["modules"][name]["heldout"] = {**tier.evaluate(*h), **_prf([x >= 0.5 for x in hs], h[1]),
                                                 "pos_rate": round(sum(h[1]) / len(h[1]), 4)}
    if out_dir:
        (Path(out_dir) / "metrics.json").write_text(json.dumps(rep, indent=1, sort_keys=True))
    return rep
