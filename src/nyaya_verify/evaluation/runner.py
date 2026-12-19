"""Benchmark runner: verify every item, compute metrics, objectives, pivots, comparisons."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from ..core.findings import HETVABHASA
from ..core.verifier import Verifier, VerifierConfig
from ..synth.dataset import Item
from .baselines import BASELINES
from .stats import (
    bootstrap_diff_ci,
    cluster_bootstrap_mean,
    cluster_wilson,
    mcnemar_exact,
    n_for_halfwidth,
    wilson,
)


@dataclass
class Row:
    item: Item
    classes: set[str]
    verdict: str
    baselines: dict[str, bool] = field(default_factory=dict)

    @property
    def flagged(self) -> bool:
        return bool(self.classes)

    @property
    def hit(self) -> bool:
        return self.item.hetvabhasa in self.classes


def run_items(items: list[Item], verifiers: dict[str, Verifier], baselines: bool = True
              ) -> list[Row]:
    rows = []
    for it in items:
        v = verifiers[it.domain]
        tr = v.verify(it.case, it.argument)
        b = {n: f(it.case, it.argument, v.pack) for n, f in BASELINES.items()} if baselines else {}
        rows.append(Row(it, tr.fault_classes, tr.verdict, b))
    return rows


def _prop(k, n, conf):
    lo, hi = wilson(k, n, conf)
    return {"k": k, "n": n, "p": round(k / n, 4) if n else None, "lo": round(lo, 4),
            "hi": round(hi, 4)}


def metrics(rows: list[Row], conf: float = 0.95) -> dict:
    faults = [r for r in rows if r.item.kind == "fault"]
    clean = [r for r in rows if r.item.kind in ("control", "decoy")]
    out: dict = {"n_items": len(rows), "n_faults": len(faults), "n_clean": len(clean)}
    # per class pooled + per domain
    per_class, per_dom_class = {}, {}
    for cls in HETVABHASA:
        rs = [r for r in faults if r.item.hetvabhasa == cls]
        if rs:
            per_class[cls] = _prop(sum(r.hit for r in rs), len(rs), conf)
            per_class[cls]["exact_attribution"] = round(
                sum(r.classes == {cls} for r in rs) / len(rs), 4)
        for d in sorted({r.item.domain for r in rs}):
            rd = [r for r in rs if r.item.domain == d]
            per_dom_class[f"{d}/{cls}"] = _prop(sum(r.hit for r in rd), len(rd), conf)
    out["recall_per_class"] = per_class
    out["recall_per_domain_class"] = per_dom_class
    out["clustered_recall"] = clustered(faults, conf)
    out["recall_overall"] = _prop(sum(r.hit for r in faults), len(faults), conf)
    out["detection_any_overall"] = _prop(sum(r.flagged for r in faults), len(faults), conf)
    out["by_difficulty"] = {d: _prop(sum(r.hit for r in faults if r.item.difficulty == d),
                                     sum(1 for r in faults if r.item.difficulty == d), conf)
                            for d in ("obvious", "subtle")}
    out["by_operator"] = {}
    for op in sorted({r.item.operator for r in faults}):
        rs = [r for r in faults if r.item.operator == op]
        out["by_operator"][op] = _prop(sum(r.hit for r in rs), len(rs), conf)
    for kind in ("control", "decoy"):
        rs = [r for r in clean if r.item.kind == kind]
        out[f"false_alarm_{kind}"] = _prop(sum(r.flagged for r in rs), len(rs), conf)
    out["false_alarm_clean"] = _prop(sum(r.flagged for r in clean), len(clean), conf)
    out["escalation_inflation"] = _prop(
        sum(r.verdict in ("escalate", "reject") for r in clean), len(clean), conf)
    conf_m: dict[str, Counter] = defaultdict(Counter)
    for r in faults:
        for c in (r.classes or {"<none>"}):
            conf_m[r.item.hetvabhasa][c] += 1
    out["confusion"] = {k: dict(v) for k, v in conf_m.items()}
    out["verdicts_on_faults"] = dict(Counter(r.verdict for r in faults))
    return out


def clustered(faults: list[Row], conf: float = 0.95, resamples: int = 1000) -> dict:
    """Recall per class with dependence accounted for (review B2): clusters are worlds (the case
    id a fault was mutated from) and scenario templates (domain/scenario)."""
    out = {}
    for cls in HETVABHASA:
        rs = [r for r in faults if r.item.hetvabhasa == cls]
        if not rs:
            continue
        v = [int(r.hit) for r in rs]
        worlds = [r.item.case.id for r in rs]
        tmpl = [f"{r.item.domain}/{r.item.scenario}" for r in rs]
        lo, hi = cluster_bootstrap_mean(v, worlds, resamples, conf)
        out[cls] = {"n_items": len(rs), "n_worlds": len(set(worlds)),
                    "world_bootstrap": [round(lo, 4), round(hi, 4)],
                    "template_level": cluster_wilson(v, tmpl, conf)}
    return out


def compare_baselines(rows: list[Row], resamples: int = 2000, conf: float = 0.95) -> dict:
    faults = [r for r in rows if r.item.kind == "fault"]
    clean = [r for r in rows if r.item.kind != "fault"]
    res = {}
    for name in BASELINES:
        a = [int(r.flagged) for r in faults]
        b = [int(r.baselines[name]) for r in faults]
        only_v = sum(1 for x, y in zip(a, b) if x and not y)
        only_b = sum(1 for x, y in zip(a, b) if y and not x)
        lo, hi = bootstrap_diff_ci(a, b, resamples=resamples, conf=conf)
        per_class = {}
        for cls in HETVABHASA:
            rs = [r for r in faults if r.item.hetvabhasa == cls]
            if rs:
                per_class[cls] = _prop(sum(r.baselines[name] for r in rs), len(rs), conf)
        res[name] = {
            "baseline_detection": _prop(sum(b), len(b), conf),
            "verifier_detection": _prop(sum(a), len(a), conf),
            "diff": round((sum(a) - sum(b)) / len(a), 4), "diff_ci": [round(lo, 4), round(hi, 4)],
            "mcnemar_b_c": [only_v, only_b], "mcnemar_p": mcnemar_exact(only_v, only_b),
            "baseline_false_alarm": _prop(sum(r.baselines[name] for r in clean), len(clean), conf),
            "baseline_recall_per_class": per_class,
        }
    return res


def ablation(items: list[Item], verifiers: dict[str, Verifier], conf: float = 0.95) -> dict:
    """Drop one detector at a time: which classes lose recall (is each detector necessary?)."""
    faults = [i for i in items if i.kind == "fault"]
    out = {}
    for det in HETVABHASA:
        vs = {d: Verifier(v.pack, VerifierConfig(**{**v.config.model_dump(),
                                                    "tier1": [x for x in v.config.tier1 if x != det]}))
              for d, v in verifiers.items()}
        rows = run_items(faults, vs, baselines=False)
        out[det] = {cls: _prop(sum(r.hit for r in rows if r.item.hetvabhasa == cls),
                               sum(1 for r in rows if r.item.hetvabhasa == cls), conf)["p"]
                    for cls in HETVABHASA if any(r.item.hetvabhasa == cls for r in rows)}
    return out


def objectives(m: dict, obj: dict, conf: float = 0.95, halfwidth: float = 0.015) -> list[dict]:
    """REQ-E4. Status per objective. A miss never stops work: it carries a pivot diagnosis."""
    target = obj["recall_per_class"]
    res = []

    def status_hi(p, lo, hi, t):
        if p >= t and lo >= t:
            return "met (confirmed)"
        if p >= t:
            return "met (point), CI straddles target"
        if hi >= t:
            return "inconclusive: below target, CI reaches it"
        return "not met"

    for key, scope in (("recall_per_class", "pooled"), ("recall_per_domain_class", "domain")):
        for name, s in m[key].items():
            st = status_hi(s["p"], s["lo"], s["hi"], target)
            r = {"objective": f"recall[{name}] >= {target}", "scope": scope, **s, "status": st}
            if not st.startswith("met (confirmed)"):
                r["n_needed_for_halfwidth"] = n_for_halfwidth(max(min(s["p"], 0.999), 0.5),
                                                              halfwidth, conf)
            res.append(r)
    fa_max = obj["false_alarm_max"]
    for key in ("false_alarm_control", "false_alarm_decoy", "escalation_inflation"):
        s = m[key]
        lim = obj.get("escalation_inflation_max", fa_max) if key == "escalation_inflation" else fa_max
        st = ("met (confirmed)" if s["hi"] <= lim else "met (point), CI straddles limit"
              if s["p"] <= lim else "not met")
        res.append({"objective": f"{key} <= {lim}", "scope": "pooled", **s, "status": st})
    return res


def pivots(rows: list[Row], m: dict, obj: dict) -> list[dict]:
    """Diagnose every class below target: where misses sit and which lever to move."""
    target = obj["recall_per_class"]
    out = []
    faults = [r for r in rows if r.item.kind == "fault"]
    for cls, s in m["recall_per_class"].items():
        if s["p"] >= target and s["lo"] >= target - 0.02:
            continue
        miss = [r for r in faults if r.item.hetvabhasa == cls and not r.hit]
        if not miss:
            continue
        by_op = Counter(r.item.operator for r in miss)
        by_dom = Counter(r.item.domain for r in miss)
        instead = Counter(c for r in miss for c in (r.classes or {"<none>"}))
        if instead.get("<none>", 0) >= len(miss) / 2:
            lever = ("detector gap: misses raise no finding. Extend the detector to cover "
                     f"operator(s) {dict(by_op)} or check that the operator really instantiates {cls}.")
        else:
            lever = ("attribution: misses are caught under other classes "
                     f"{dict(instead)}. Refine detector precedence or the taxonomy boundary.")
        out.append({"class": cls, "recall": s["p"], "misses": len(miss), "by_operator": dict(by_op),
                    "by_domain": dict(by_dom), "detected_instead": dict(instead), "lever": lever,
                    "examples": [r.item.id for r in miss[:5]]})
    return out
