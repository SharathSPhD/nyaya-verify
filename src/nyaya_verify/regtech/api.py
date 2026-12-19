"""Transport-neutral JSON operations for the RegTech modules (shared by REST, MCP and the CLI).

    screen  {name, dob?, country?, watchlist?[{id,name,list_type,dob,country,aliases}], subject?, decision_time?}
    aml     {account, transactions[{id,ts,src,dst,amount,fmt}], monthly_income?, subject?, decision_time?}
    fraud   {event{id,ts,card,amount,country,device,channel,mcc}, history[event], avg_ticket?, subject?}
Each returns the module outcome plus `evidence`: Evidence documents an agent can attach to its case.
"""
from __future__ import annotations

from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from .aml import Txn
from .fraud import Event
from .pipeline import RegTech
from .screening import WatchEntry

OPS = ("screen", "aml", "fraud")


@lru_cache(maxsize=1)
def default_regtech() -> RegTech:
    for cfg in (Path(__file__).parent / "regtech.yaml", Path(__file__).parents[3] / "configs" / "regtech.yaml"):
        if cfg.exists():
            return RegTech.from_config(cfg)
    return RegTech.from_config(None)


def _t(body: dict) -> datetime:
    v = body.get("decision_time")
    return datetime.fromisoformat(v) if v else datetime.now(UTC).replace(tzinfo=None)


def _out(outcome, subject: str, t: datetime) -> dict:
    d = outcome.to_dict()
    d["evidence"] = [e.model_dump(mode="json") for e in outcome.evidence(subject, t)]
    return d


def run(op: str, body: dict, rt: RegTech | None = None) -> dict:
    rt = rt or default_regtech()
    t = _t(body)
    if op == "screen":
        if body.get("watchlist") is not None:
            ents = [WatchEntry(**{**w, "aliases": list(w.get("aliases") or [])}) for w in body["watchlist"]]
            rt = RegTech(type(rt.screener)(ents, rt.screener.cfg), rt.monitor, rt.fraud, rt.models,
                         rt.combine, rt.review_at)
        return _out(rt.screen(body["name"], body.get("dob"), body.get("country")), body.get("subject", "C"), t)
    if op == "aml":
        txns = [Txn.from_dict(x) for x in body["transactions"]]
        return _out(rt.monitor_account(body["account"], txns, body.get("monthly_income")),
                    body.get("subject", "A"), t)
    if op == "fraud":
        ev = Event.from_dict(body["event"])
        hist = [Event.from_dict(x) for x in body.get("history", [])]
        dev: dict[str, set[str]] = {}
        for h in hist:
            dev.setdefault(h.device, set()).add(h.card)
        return _out(rt.score_event(ev, hist, body.get("avg_ticket"), dev), body.get("subject", "A"), ev.ts)
    raise KeyError(f"unknown regtech op {op!r}; use one of {OPS}")
