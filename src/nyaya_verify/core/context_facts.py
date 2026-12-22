"""Facts from the optional context blocks of an AML record: the customer profile, relationships on file, money other
parties received and adverse-media hits (docs/INTEGRATE.md). Pure functions, used by the feature store to make the
facts and by the verifier to recompute them.

Every block is `{"source": ..., "as_of": ..., ...}`; amounts are EUR; records dated after the decision are ignored. None means unknown, never "nothing wrong": a block or field that
is missing, a block with no source, or one dated after the decision gives no fact. No rule of the default `aml` pack
reads any of them.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from .model import to_naive_utc

BLOCKS = ("kyc_profile", "relationships", "counterparty_inflows", "adverse_media")
MONEY_IN = ("cash_in", "wire_in")
DAYS = 30               # the subject's activity
PRIOR_DAYS = 45         # how far back another party's inflows count


def _when(v) -> datetime:
    return to_naive_utc(v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00")))


def block(attributes: dict, name: str, t: datetime) -> dict | None:
    """The block if it says where it came from and existed at decision time."""
    b = attributes.get(name)
    if not isinstance(b, dict) or not str(b.get("source") or "").strip() or not b.get("as_of"):
        return None
    return b if _when(b["as_of"]) <= t else None


def _records(b: dict | None) -> list | None:
    r = None if b is None else b.get("records")
    return r if isinstance(r, list) else None


def _recent(attributes: dict, t: datetime, types=None) -> list[dict] | None:
    txs = attributes.get("transactions")
    if not isinstance(txs, list):
        return None
    lo = t - timedelta(days=DAYS)
    return [x for x in txs if lo <= _when(x["ts"]) <= t and (types is None or x["type"] in types)]


def _share(part: float, whole: float) -> float | None:
    return round(part / whole, 4) if whole > 0 else None


def _over_expected(attributes: dict, t: datetime, field: str) -> float | None:
    b, txs = block(attributes, "kyc_profile", t), _recent(attributes, t, MONEY_IN)
    expected = None if b is None else b.get(field)
    if txs is None or not isinstance(expected, (int, float)) or isinstance(expected, bool) or expected <= 0:
        return None
    return round(sum(x["amount"] for x in txs) / expected, 4)


def turnover_over_expected_ratio(attributes: dict, t: datetime) -> float | None:
    return _over_expected(attributes, t, "expected_monthly_turnover_eur")


def month_over_expected_ratio(attributes: dict, t: datetime) -> float | None:
    return _over_expected(attributes, t, "expected_busiest_month_eur")


def related_counterparty_share(attributes: dict, t: datetime) -> float | None:
    records, txs = _records(block(attributes, "relationships", t)), _recent(attributes, t)
    if records is None or txs is None:
        return None
    named = [x for x in txs if x.get("counterparty")]
    on_file = {r["counterparty"] for r in records}
    return _share(sum(x["amount"] for x in named if x["counterparty"] in on_file), sum(x["amount"] for x in named))


def payer_concentration(attributes: dict, t: datetime) -> float | None:
    """From the ledger alone; unknown if any money in has no named payer other than cash."""
    txs = _recent(attributes, t, ("wire_in",))
    if not txs or any(not x.get("counterparty") for x in txs):
        return None
    by: dict[str, float] = {}
    for x in txs:
        by[x["counterparty"]] = by.get(x["counterparty"], 0) + x["amount"]
    return _share(max(by.values()), sum(by.values()))


def shared_payer_share(attributes: dict, t: datetime, subject: str) -> float | None:
    """`subject` is the account decided about: a payment to it is not a payment to another party, even if it is covered."""
    b, txs = block(attributes, "counterparty_inflows", t), _recent(attributes, t, ("wire_in",))
    records = _records(b)
    if records is None or not txs or not b.get("parties_covered") or any(not x.get("counterparty") for x in txs):
        return None
    covered = set(b["parties_covered"]) - {subject}
    if not covered:
        return None
    paid: dict[str, list[datetime]] = {}
    for r in records:
        if r["party"] in covered:
            if _when(r["date"]) <= t:
                paid.setdefault(r["from_party"], []).append(_when(r["date"]))
    shared = sum(x["amount"] for x in txs
                 if any(_when(x["ts"]) - timedelta(days=PRIOR_DAYS) <= d <= _when(x["ts"])
                        for d in paid.get(x["counterparty"], [])))
    return _share(shared, sum(x["amount"] for x in txs))


def media_identity_matched(attributes: dict, t: datetime) -> bool | None:
    """True if any hit is matched to this customer; False if every hit was looked at and none is; else unknown."""
    records = _records(block(attributes, "adverse_media", t))
    if records is None:
        return None
    seen = [r.get("identity_match") for r in records if not r.get("date") or _when(r["date"]) <= t]
    if any(v is True for v in seen):
        return True
    return False if all(v is False for v in seen) else None


# fact -> (function, the blocks it rests on; payer_concentration rests on the ledger)
CONTEXT_FACTS = {
    "turnover_over_expected_ratio": (turnover_over_expected_ratio, ("kyc_profile",)),
    "month_over_expected_ratio": (month_over_expected_ratio, ("kyc_profile",)),
    "related_counterparty_share": (related_counterparty_share, ("relationships",)),
    "payer_concentration": (payer_concentration, ()),
    "shared_payer_share": (shared_payer_share, ("counterparty_inflows",)),
    "media_identity_matched": (media_identity_matched, ("adverse_media",)),
}


def compute(name: str, attributes: dict, t: datetime, subject: str):
    """Unknown, not an error, when a record is malformed; and nothing at all for a record that carries no block."""
    if not any(attributes.get(b) is not None for b in BLOCKS):
        return None
    try:
        fn = CONTEXT_FACTS[name][0]
        return fn(attributes, t, subject) if fn is shared_payer_share else fn(attributes, t)
    except (KeyError, ValueError, TypeError, AttributeError):
        return None


def origin(name: str, attributes: dict, t: datetime) -> tuple[list[str], datetime | None]:
    """Where a fact came from: the sources of its blocks and the oldest date among them (None: the ledger)."""
    used = [b for b in (block(attributes, n, t) for n in CONTEXT_FACTS[name][1]) if b is not None]
    return sorted(str(b["source"]) for b in used), min((_when(b["as_of"]) for b in used), default=None)
