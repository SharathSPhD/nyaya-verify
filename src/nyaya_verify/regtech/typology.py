"""Case-level view of AML alerts: scheme features, typology candidates with scores, benign look-alikes.

A "case" is a cluster of related transactions (an alert group, a scheme, an investigator's selection). The
account-level scenarios in `aml.py` say *that* something looks odd; this module says *what it most resembles*
and how regular/recurring it is (the thing that separates payroll, rent and cash-intensive businesses from
layering). Scores are transparent rule blends in [0,1], thresholds in `TypologyConfig`; no labels are used.
Candidates include benign patterns so an agent can cite "looks like payroll" as well as "looks like structuring".
"""
from __future__ import annotations

import itertools
import statistics
from dataclasses import dataclass, field

from .aml import CASH_IN, Alert, Txn

LAUNDERING = ("structuring", "smurfing_fan_in", "fan_out_layering", "cycle", "rapid_pass_through",
              "trade_over_invoicing")
BENIGN = ("payroll_fan_out", "rent_fan_in", "cash_intensive_business", "reimbursement_round_trip")
# labels used by external releases (fintwin adds four laundering typologies and three more decoys)
LAUNDERING_ALL = (*LAUNDERING, "shell_layering", "mule_app_scam", "sanctions_evasion", "cash_commingling")
BENIGN_ALL = (*BENIGN, "charity_fan_in", "seasonal_cash_peak", "genuine_trade_payment")


@dataclass
class TypologyConfig:
    report_threshold: float = 10000.0
    near_band: float = 0.15
    hub_min: int = 5
    regular_gap_cv: float = 0.5          # inter-arrival CV at or below this counts as regular
    equal_amount_cv: float = 0.35
    outlier_factor: float = 8.0

    @classmethod
    def from_dict(cls, d: dict | None) -> TypologyConfig:
        return cls(**{k: v for k, v in (d or {}).items() if k in cls.__dataclass_fields__})


def _cv(x: list[float]) -> float:
    return statistics.pstdev(x) / statistics.mean(x) if len(x) > 1 and statistics.mean(x) else 0.0


def case_features(txns: list[Txn], cfg: TypologyConfig | None = None,
                  ref_median: dict[str, float] | None = None) -> dict[str, float]:
    """Scheme-level features (no identifiers, no payment-format one-hot beyond cash share)."""
    cfg = cfg or TypologyConfig()
    tx = sorted(txns, key=lambda t: t.ts)
    if not tx:
        return {}
    am = [t.amount for t in tx]
    gaps = [(b.ts - a.ts).total_seconds() / 3600 for a, b in itertools.pairwise(tx)]
    src, dst = {t.src for t in tx}, {t.dst for t in tx}
    cash = [t for t in tx if t.fmt in CASH_IN]
    lo = cfg.report_threshold * (1 - cfg.near_band)
    near = [t for t in cash if lo <= t.amount < cfg.report_threshold]
    # circularity: does money return to an origin?
    edges = {(t.src, t.dst) for t in tx}
    back = sum(1 for a, b in edges if (b, a) in edges)
    # onward flow: share of amount received by an account that is re-sent by it (layering depth proxy)
    recv, sent = {}, {}
    for t in tx:
        if t.src == t.dst:
            continue                       # self-flows are not onward movement
        recv[t.dst] = recv.get(t.dst, 0.0) + t.amount
        sent[t.src] = sent.get(t.src, 0.0) + t.amount
    mids = [a for a in recv if a in sent]
    onward = sum(min(recv[a], sent[a]) for a in mids) / (sum(recv.values()) or 1.0)
    nodes = {t.src for t in tx} | {t.dst for t in tx}
    outs_ = {t.src for t in tx if t.src != t.dst}
    ins_ = {t.dst for t in tx if t.src != t.dst}
    closed = sum(1 for n_ in nodes if n_ in outs_ and n_ in ins_) / len(nodes)
    cnt_src = {}
    for t in tx:
        cnt_src[t.src] = cnt_src.get(t.src, 0) + 1
    med = ref_median or {}
    ratios = [t.amount / med[t.fmt] for t in tx if med.get(t.fmt)]
    return {
        "n_txn": float(len(tx)), "n_src": float(len(src)), "n_dst": float(len(dst)),
        "amount_cv": _cv(am), "gap_cv": _cv(gaps) if gaps else 0.0,
        "span_days": (tx[-1].ts - tx[0].ts).total_seconds() / 86400,
        "cash_share": len(cash) / len(tx), "near_threshold": float(len(near)),
        "back_edges": float(back), "closed": closed, "onward_share": onward, "n_middle": float(len(mids)),
        "round_share": sum(1 for a in am if a % 100 == 0) / len(am),
        "max_over_ref": max(ratios) if ratios else 0.0,
        "min_over_ref": min(ratios) if ratios else 0.0,
        "mean_amount": statistics.mean(am),
        "recurring_src": max(cnt_src.values()) / len(tx),
    }


def _c(x: float) -> float:
    return max(0.0, min(1.0, x))


def typology_scores(f: dict[str, float], alerts: list[Alert] | None = None,
                    cfg: TypologyConfig | None = None) -> dict[str, float]:
    """Score every candidate typology in [0,1] from case features and fired scenarios."""
    cfg = cfg or TypologyConfig()
    if not f:
        return {}
    fired = {a.scenario for a in alerts or [] if not a.details.get("extended")}  # slow-horizon rules do not drive typology
    regular = _c(1 - f["gap_cv"] / (2 * cfg.regular_gap_cv))
    equal = _c(1 - f["amount_cv"] / (2 * cfg.equal_amount_cv))
    hub_in = f["n_src"] >= cfg.hub_min and f["n_dst"] <= 3
    hub_out = f["n_dst"] >= cfg.hub_min and f["n_src"] <= 3
    layered = f["n_middle"] >= 2 or (f["n_src"] >= cfg.hub_min and f["n_dst"] >= cfg.hub_min)
    s = {
        "structuring": _c(0.5 * f["cash_share"] + 0.1 * min(f["near_threshold"], 4) + 0.2 * ("structuring" in fired)
                          + (0.1 if f["n_src"] <= 2 else 0)),
        "smurfing_fan_in": _c(0.45 * hub_in + 0.2 * ("fan_in" in fired) + 0.2 * (1 - regular) * hub_in
                              - 0.4 * f["cash_share"] - 0.5 * equal),
        "fan_out_layering": _c(0.45 * layered + 0.2 * ("fan_out" in fired or "layering_chain" in fired)
                               + 0.2 * f["onward_share"] + 0.15 * (1 - regular) * layered
                               - 0.45 * (f["closed"] >= 0.99 and f["n_src"] >= 3) * equal),
        "cycle": _c(0.3 * (f["n_src"] >= 3 and f["closed"] >= 0.99) + 0.3 * equal * (f["closed"] >= 0.99)
                    + 0.3 * ("round_trip" in fired) + 0.25 * min(f["n_src"], 6) / 6 * ("round_trip" in fired)),
        "rapid_pass_through": _c(0.4 * ("pass_through" in fired) + 0.3 * (f["n_src"] <= 3 and f["n_txn"] >= 4)
                                 + 0.3 * f["onward_share"] * (f["n_dst"] <= 3)),
        "trade_over_invoicing": _c(0.5 * min(max(f["max_over_ref"] / cfg.outlier_factor,
                                                              1.0 * ("over_invoicing" in fired)), 1.0)
                                   + 0.2 * (f["n_txn"] <= 6) + 0.2 * equal + 0.1 * (f["n_src"] == 1)
                                   - 0.5 * (f["n_src"] >= 3) if (f["max_over_ref"] or "over_invoicing" in fired) else 0.0),
        "payroll_fan_out": _c(0.5 * hub_out * (f["n_src"] == 1) + 0.3 * regular + 0.2 * (1 - f["cash_share"])
                              - 0.4 * layered * (f["n_src"] > 1)),
        "rent_fan_in": _c(0.3 * hub_in + 0.5 * equal + 0.2 * regular - 0.5 * (f["cash_share"] > 0.3)),
        "cash_intensive_business": _c(0.55 * f["cash_share"] + 0.3 * regular + 0.15 * (f["n_src"] <= 2)
                                      - 0.4 * (f["near_threshold"] >= 3)),
        "charity_fan_in": _c(0.4 * hub_in + 0.3 * (0 < f["max_over_ref"] < 2) + 0.2 * (f["mean_amount"] < 1000)
                             + 0.1 * (1 - f["cash_share"]) - 0.4 * (f["onward_share"] > 0.2)),
        "mule_app_scam": _c(0.35 * hub_in + 0.3 * (f["onward_share"] > 0.2) + 0.15 * (f["mean_amount"] < 8000)
                            + 0.2 * (1 - equal)),
        "shell_layering": _c(0.3 * (f["n_middle"] >= 3) + 0.25 * equal + 0.3 * (f["max_over_ref"] >= 120)
                             + 0.15 * (f["closed"] >= 0.5) - 0.3 * (f["n_src"] >= 8)),
        "sanctions_evasion": _c(0.3 * (f["max_over_ref"] >= 120) + 0.25 * equal + 0.2 * (f["n_txn"] <= 4)
                                + 0.15 * (f["n_middle"] == 2) + 0.1 * (f["closed"] < 0.99)),
        "cash_commingling": _c(0.4 * f["cash_share"] + 0.2 * (f["n_dst"] >= 2) + 0.2 * (f["amount_cv"] > 0.6)
                               + 0.2 * (f["n_src"] <= 2) - 0.3 * (f["near_threshold"] >= 3)
                               - 0.2 * (f["near_threshold"] >= 1 and f["near_threshold"] / f["n_txn"] > 0.4)),
        "seasonal_cash_peak": _c(0.4 * f["cash_share"] + 0.3 * equal + 0.2 * regular + 0.1 * (f["span_days"] > 14)
                                 - 0.3 * (f["amount_cv"] > 0.2)),
        "genuine_trade_payment": _c(0.3 * equal + 0.3 * (f["n_src"] == 1 and f["n_dst"] == 1) + 0.2 * (f["n_txn"] <= 4)
                                    + 0.2 * (3 <= f["max_over_ref"] <= 40) - 0.5 * ("over_invoicing" in fired)),
        "reimbursement_round_trip": _c(0.5 * (f["n_txn"] <= 3 and f["back_edges"] >= 2) + 0.3 * equal
                                       + 0.2 * (f["n_src"] <= 2 and f["span_days"] < 30)),
    }
    return {k: round(v, 4) for k, v in sorted(s.items(), key=lambda kv: -kv[1])}


@dataclass
class CaseAssessment:
    features: dict[str, float]
    typologies: dict[str, float]
    laundering_score: float
    benign_score: float
    top: str
    ml_score: float | None = None
    alerts: list = field(default_factory=list)
    clear_margin: float = 0.2

    @property
    def disposition(self) -> str:
        ml_ok = self.ml_score is None or self.ml_score >= 0.5
        if self.top in LAUNDERING_ALL and ml_ok and self.laundering_score >= 0.5:
            return "alert"
        # clear only when a benign pattern clearly beats every laundering candidate (ambiguity -> human review)
        if self.top in BENIGN_ALL and (self.ml_score is None or self.ml_score < 0.5) \
                and self.benign_score - self.laundering_score >= self.clear_margin:
            return "clear"
        return "review"

    def to_dict(self) -> dict:
        return {"top_typology": self.top, "typologies": self.typologies,
                "laundering_score": round(self.laundering_score, 4), "benign_score": round(self.benign_score, 4),
                "ml_score": self.ml_score, "disposition": self.disposition,
                "features": {k: round(v, 4) for k, v in self.features.items()}}


def assess_case(txns: list[Txn], alerts: list[Alert] | None = None, cfg: TypologyConfig | None = None,
                ref_median: dict[str, float] | None = None, ml=None) -> CaseAssessment:
    f = case_features(txns, cfg, ref_median)
    sc = typology_scores(f, alerts, cfg)
    lau = max((v for k, v in sc.items() if k in LAUNDERING_ALL), default=0.0)
    ben = max((v for k, v in sc.items() if k in BENIGN_ALL), default=0.0)
    top = next(iter(sc), "")
    mls = ml.score(f) if ml is not None and f else None
    return CaseAssessment(f, sc, lau, ben, top, mls, alerts or [])
