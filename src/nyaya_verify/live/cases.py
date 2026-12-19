"""Build the AML investigation case a bank hands to its agent, from the bank's own view of one account.
Only information a bank has: its own transactions, KYC fields and SAR history. No ground truth."""
from __future__ import annotations

from datetime import datetime, timedelta

from ..core.model import Case, Entity, SearchRecord
from ..regtech.aml import Txn
from ..regtech.pipeline import AMLOutcome, enrich_case


def build_aml_case(fs, case_id: str, acct: str, txs: list[Txn], now: datetime, opened: datetime, country: str, income: float,
                   prior_sars: list[datetime], out: AMLOutcome, with_regtech: bool = True) -> Case:
    types = []
    for t in txs:
        inbound = t.dst == acct
        if t.fmt == "cash_deposit":
            typ = "cash_in"
        elif t.fmt == "cash_withdrawal":
            typ = "cash_out"
        else:
            typ = "wire_in" if inbound else "wire_out"
        types.append({"ts": t.ts.isoformat(), "amount": t.amount, "type": typ, "counterparty": t.src if inbound else t.dst})
    attrs = {"opened": opened.date().isoformat(), "country": country, "declared_monthly_income": income, "transactions": types,
             "sof_documented": False, "media_hits": [], "prior_sars": [{"ts": d.isoformat()} for d in prior_sars]}
    A = Entity(id="A", kind="account", attributes=attrs)
    ev = fs.materialise(["account_age_days", "documented_source_of_funds", "high_risk_jurisdiction"], subject=A, t=now,
                        observed_at=now - timedelta(days=1))
    ev += fs.materialise(["cash_near_threshold_30d", "pass_through_ratio", "distinct_senders_7d", "activity_matches_profile",
                          "adverse_media", "prior_sar"], subject=A, t=now, observed_at=now - timedelta(hours=2))
    s = [SearchRecord(id="S-AM", pratiyogin="adverse_media", subject="A", sources=["news_api", "gov_db"], variants_checked=2,
                      window_from=now - timedelta(days=365), window_to=now),
         SearchRecord(id="S-PS", pratiyogin="prior_sar", subject="A", sources=["case_mgmt"], variants_checked=1,
                      window_from=now - timedelta(days=1825), window_to=now)]
    case = Case(id=case_id, domain="aml", decision_time=now, entities=[A], evidence=ev, searches=s,
                meta={"subject": "A", "predicate": "suspicion", "source": "live-arena"})
    return enrich_case(case, out.evidence("A", now)) if with_regtech else case
