"""RegTech facade: software layer -> ML layer -> evidence for the AI layer and the verification layer.

    rt = RegTech.from_config("configs/regtech.yaml")          # watchlist optional, models optional
    out = rt.screen(name="...", dob="...", country="XX")      # ScreeningOutcome
    ev  = out.evidence("C", decision_time)                    # list[Evidence], source "regtech.screening"
    case = enrich_case(case, ev)                              # attach before the agent / verifier see it

Evidence facts use an `rt_` prefix so they never collide with the shared feature catalogue (the verifier's
packs); an agent may cite them as reasons, and policy packs can adopt them explicitly.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from ..core.model import Case, Evidence
from .aml import AMLConfig, AMLMonitor, Txn
from .fraud import Event, FraudConfig, FraudEngine
from .ml import MLTier
from .screening import Hit, Screener, ScreeningConfig, WatchEntry
from .typology import CaseAssessment, TypologyConfig, assess_case


def _combine(rule: float, ml: float | None, how: str) -> float:
    if ml is None:
        return rule
    return (rule + ml) / 2 if how == "mean" else max(rule, ml)


def _ev(eid: str, subject: str, source: str, facts: dict, t: datetime, pramana: str = "anumana") -> Evidence:
    return Evidence(id=eid, subject=subject, pramana=pramana, source=source, facts=facts, observed_at=t)


@dataclass
class ScreeningOutcome:
    query: dict
    hits: list[Hit]
    ml_score: float | None = None
    score: float = 0.0
    disposition: str = "clear"          # clear | review | alert

    def to_dict(self) -> dict:
        return {"query": self.query, "hits": [h.to_dict() for h in self.hits], "ml_score": self.ml_score,
                "score": round(self.score, 4), "disposition": self.disposition}

    def evidence(self, subject: str, t: datetime) -> list[Evidence]:
        top = self.hits[0] if self.hits else None
        facts: dict[str, Any] = {"rt_screen_score": round(self.score, 4), "rt_screen_disposition": self.disposition,
                                 "rt_screen_hits": len(self.hits)}
        if top:
            facts |= {"rt_screen_entry": top.entry_id, "rt_screen_list": top.list_type,
                      "rt_name_score": round(top.name_score, 4), "rt_alias_match": top.matched_alias,
                      "rt_dob_match": top.dob_match, "rt_country_match": top.country_match}
        if self.ml_score is not None:
            facts["rt_screen_ml"] = round(self.ml_score, 4)
        return [_ev("RT-SCR", subject, "regtech.screening", facts, t)]


@dataclass
class AMLOutcome:
    account: str
    alerts: list
    features: dict
    ml_score: float | None = None
    score: float = 0.0
    disposition: str = "clear"
    case: CaseAssessment | None = None

    def to_dict(self) -> dict:
        return {"account": self.account, "case": self.case.to_dict() if self.case else None, "alerts": [a.to_dict() for a in self.alerts],
                "features": {k: round(v, 4) for k, v in self.features.items()},
                "ml_score": self.ml_score, "score": round(self.score, 4), "disposition": self.disposition}

    def evidence(self, subject: str, t: datetime) -> list[Evidence]:
        scen = sorted({a.scenario for a in self.alerts})
        facts: dict[str, Any] = {"rt_aml_score": round(self.score, 4), "rt_aml_disposition": self.disposition,
                                 "rt_aml_scenarios": scen,
                                 "rt_aml_txn_ids": sorted({i for a in self.alerts for i in a.txn_ids})[:50],
                                 "rt_pass_ratio": round(self.features.get("pass_ratio", 0.0), 4),
                                 "rt_distinct_senders": int(self.features.get("distinct_senders", 0)),
                                 "rt_near_threshold_cash": int(self.features.get("near_threshold_cash", 0))}
        if self.ml_score is not None:
            facts["rt_aml_ml"] = round(self.ml_score, 4)
        if self.case is not None:
            facts |= {"rt_aml_typologies": [{"typology": k, "score": v} for k, v in
                                            list(self.case.typologies.items())[:4]],
                      "rt_aml_top_typology": self.case.top, "rt_aml_case_disposition": self.case.disposition,
                      "rt_aml_laundering_score": round(self.case.laundering_score, 4),
                      "rt_aml_benign_score": round(self.case.benign_score, 4)}
            if self.case.ml_score is not None:
                facts["rt_aml_case_ml"] = round(self.case.ml_score, 4)
        return [_ev("RT-AML", subject, "regtech.aml", facts, t, "pratyaksha" if scen else "anumana")]


@dataclass
class FraudOutcome:
    result: Any
    ml_score: float | None = None
    score: float = 0.0
    disposition: str = "allow"          # allow | review | block

    def to_dict(self) -> dict:
        return {**self.result.to_dict(), "ml_score": self.ml_score, "score": round(self.score, 4),
                "disposition": self.disposition}

    def evidence(self, subject: str, t: datetime) -> list[Evidence]:
        facts = {"rt_fraud_score": round(self.score, 4), "rt_fraud_disposition": self.disposition,
                 "rt_fraud_rules": self.result.rules}
        if self.ml_score is not None:
            facts["rt_fraud_ml"] = round(self.ml_score, 4)
        return [_ev("RT-FRD", subject, "regtech.fraud", facts, t)]


def enrich_case(case: Case, evidence: list[Evidence]) -> Case:
    """Return a copy of the case with regtech evidence appended (replacing same-id evidence)."""
    ids = {e.id for e in evidence}
    kept = [e for e in case.evidence if e.id not in ids]
    return case.model_copy(update={"evidence": [*kept, *evidence]})


@dataclass
class RegTech:
    screener: Screener
    monitor: AMLMonitor
    fraud: FraudEngine
    models: dict[str, MLTier] = field(default_factory=dict)
    combine: str = "max"
    review_at: float = 0.5
    typology: TypologyConfig = field(default_factory=TypologyConfig)
    ref_median: dict[str, float] = field(default_factory=dict)

    # ------------------------------------------------------------------ construction
    @classmethod
    def from_config(cls, cfg: str | Path | dict | None = None, entries: list[WatchEntry] | None = None,
                    models_dir: str | Path | None = None) -> RegTech:
        if isinstance(cfg, (str, Path)):
            cfg = yaml.safe_load(Path(cfg).read_text())
        cfg = cfg or {}
        ml = cfg.get("ml", {})
        rt = cls(Screener(entries or [], ScreeningConfig.from_dict(cfg.get("screening"))),
                 AMLMonitor(AMLConfig.from_dict(cfg.get("aml"))), FraudEngine(FraudConfig.from_dict(cfg.get("fraud"))),
                 combine=ml.get("combine", "max"), review_at=float(ml.get("review_at", 0.5)),
                 typology=TypologyConfig.from_dict(cfg.get("typology")),
                 ref_median={k: float(v) for k, v in (cfg.get("reference_median") or {}).items()})
        d = Path(models_dir or ml.get("models_dir", "")) if (models_dir or ml.get("models_dir")) else None
        if d and d.is_dir():
            for name in ("screening", "aml", "fraud", "aml_case"):
                if (d / f"{name}.json").exists():
                    rt.models[name] = MLTier.load(d / f"{name}.json")
        return rt

    def set_watchlist(self, entries: list[WatchEntry]) -> None:
        self.screener = Screener(entries, self.screener.cfg)

    # ------------------------------------------------------------------ modules + ML tier
    def screen(self, name: str, dob: str | None = None, country: str | None = None) -> ScreeningOutcome:
        hits = self.screener.screen(name, dob, country)
        rule = hits[0].score if hits else 0.0
        ml = None
        if hits and "screening" in self.models:
            ml = self.models["screening"].score(self.screener.pair_features(
                name, self.screener.entries[hits[0].entry_id], dob, country))
        score = _combine(rule, ml, self.combine) if hits else 0.0
        disp = "clear"
        if hits:
            disp = "alert" if hits[0].band == "alert" or (ml or 0) >= 0.9 else "review"
            if ml is not None and ml < 0.1 and hits[0].band == "review":
                disp = "clear"                      # ML tier suppresses a weak review-band hit
        return ScreeningOutcome({"name": name, "dob": dob, "country": country}, hits, ml, score, disp)

    def monitor_account(self, account: str, txns: list[Txn], monthly_income: float | None = None) -> AMLOutcome:
        inc = {account: monthly_income} if monthly_income else {}
        alerts = [a for a in self.monitor.analyze(txns, inc)
                  if a.account == account or account in a.details.get("accounts", [])]
        feats = self.monitor.account_features(txns, account, monthly_income)
        rule = max((a.score for a in alerts), default=0.0)
        ml = self.models["aml"].score(feats) if "aml" in self.models else None
        score = _combine(rule, ml, self.combine)
        disp = "alert" if score >= max(self.review_at, 0.8) else "review" if score >= self.review_at else "clear"
        case = self.assess_case(txns, alerts)
        return AMLOutcome(account, alerts, feats, ml, score, disp, case)

    def fit_reference(self, txns: list[Txn]) -> None:
        """Per-format median amount of a reference ledger; enables the over-invoicing/outlier signal."""
        import statistics
        self.ref_median = {f: statistics.median(t.amount for t in txns if t.fmt == f) for f in {t.fmt for t in txns}}

    def assess_case(self, txns: list[Txn], alerts: list | None = None) -> CaseAssessment:
        """Case-level typology candidates (laundering and benign look-alikes) with scores."""
        if alerts is None:
            alerts = self.monitor.analyze(txns)
        return assess_case(txns, alerts, self.typology, self.ref_median or None, self.models.get("aml_case"))

    def score_event(self, ev: Event, history: list[Event], avg_ticket: float | None = None,
                    device_cards: dict[str, set[str]] | None = None) -> FraudOutcome:
        r = self.fraud.score(ev, history, avg_ticket, device_cards)
        ml = None
        if "fraud" in self.models:
            ml = self.models["fraud"].score(self.fraud.features(ev, history, avg_ticket, device_cards))
        score = _combine(r.rule_score, ml, self.combine)
        disp = "block" if r.block or score >= 0.8 else "review" if score >= self.review_at else "allow"
        return FraudOutcome(r, ml, score, disp)
