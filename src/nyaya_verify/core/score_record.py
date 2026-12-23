"""Does a score record follow the input spec (docs/SCORE_INPUT_SPEC.md)? Runs before the checks.

A gap here means "cannot check, and here is what is missing", never "this decision is wrong". A score record that states a line
other than the approved one is a gap too; the checks then use the pack's line.
"""
from __future__ import annotations

import math
import statistics
from datetime import datetime, timedelta

PAYEE_WINDOW_DAYS = 30          # as the score is built
CAP_DAYS = 180                  # money outside a regular pattern is added up over this time
ROUTINE = (3, 150, 20, 400, 1.2)  # earlier payments and months, days since the first and last, look-back, times the median
ROUNDING = 1e-6                 # producers record values and lines to six places
_LINE_OF = {"release": "release_below", "release_moved": "release_below", "block": "block_above"}
_INPUT_SETS = {"card_history": (), "payee_payments_30d": ("same_payee",), "irregular_payments_180d": ()}       # no payee number only counts against release


def records_of(case) -> dict[str, dict] | None:
    """The ledger by record id, or None when it is absent or a record lacks its id or a readable time."""
    try:
        raw = case.meta["ledger"]["records"]
        return {r["id"]: r | {"at": datetime.fromisoformat(str(r["ts"]))} for r in raw}
    except (KeyError, TypeError, ValueError):
        return None


def required_inputs(name: str, records: dict[str, dict], row: dict) -> set[str] | None:
    """Ids in the ledger that the named set holds for the record `row`; None for a set this checker does not know."""
    upto = {i: r for i, r in records.items() if r["at"] <= row["at"]}
    if name == "card_history":
        return set(upto)
    if name == "payee_payments_30d":
        since = row["at"] - timedelta(days=PAYEE_WINDOW_DAYS)
        return {i for i, r in upto.items() if r.get("same_payee") and r["at"] >= since} | {row["id"]}
    if name == "irregular_payments_180d":
        return {row["id"]} | {i for i, r in upto.items()
                              if (row["at"] - r["at"]).total_seconds() <= CAP_DAYS * 86400 and not routine(r, upto)}
    return None


def routine(r: dict, records: dict[str, dict]) -> bool:
    """Was `r` part of a regular pattern to its payee? A record with no payee number never is."""
    count, span, gap, lookback, size = ROUTINE
    prior = sorted((x["at"], float(x["amount"])) for x in records.values()
                   if x["id"] != r["id"] and r.get("payee") is not None and x.get("payee") == r["payee"]
                   and x["at"] <= r["at"] and (r["at"] - x["at"]).days <= lookback)
    return (len(prior) >= count and len({(t.year, t.month) for t, _ in prior}) >= count
            and (r["at"] - prior[0][0]).days >= span and (r["at"] - prior[-1][0]).days >= gap
            and float(r["amount"]) <= size * statistics.median(a for _, a in prior))


def approved_line(use, name: str, case, records, row) -> float:
    """The line the named value is held to, from the pack. Call only for a record without gaps in its ledger or names."""
    kind = use.value_lines[name]
    base = use.lines[_LINE_OF[kind]]
    if kind != "release_moved":
        return base
    earlier = required_inputs("payee_payments_30d", records, row) - {row["id"]}
    sent = sum(float(records[i]["amount"]) for i in earlier)
    return base / (1 + sent / max(float(case.meta["ledger"]["monthly_income"]), 1.0))


def _ledger_gaps(case, use) -> list[str]:
    if case.meta.get("record_id") is None:
        return ["case.meta.record_id, the id of what is being decided"]
    needs_ledger = use.inputs_must_include or "release_moved" in use.value_lines.values()
    if not needs_ledger:
        return []
    records = records_of(case)
    if records is None:
        return ["case.meta.ledger.records, each with an id and an ISO time `ts`"]
    out = []
    if case.meta["record_id"] not in records:
        out.append("the record being decided in case.meta.ledger.records")
    fields = {"amount"} if "release_moved" in use.value_lines.values() else set()
    for name in use.inputs_must_include:
        fields |= set(_INPUT_SETS.get(name, ()))
        if name not in _INPUT_SETS:
            out.append(f"a checker for the input set '{name}'")
    out += [f"'{f}' on every ledger record" for f in sorted(fields) if any(f not in r for r in records.values())]
    if "release_moved" in use.value_lines.values() and not isinstance(case.meta["ledger"].get("monthly_income"), int | float):
        out.append("case.meta.ledger.monthly_income")
    return out


def gaps(case, use, e) -> list[tuple[str, str]]:
    """(kind, what is missing or not as specified) for one score record under the pack's approved use."""
    out = [("score_record_incomplete", f"missing {m}") for m in _ledger_gaps(case, use)]
    names = [v.name for v in e.score.values]
    unknown = sorted(set(names) - set(use.value_lines))
    if unknown:
        out.append(("score_value_unknown", f"value name(s) {', '.join(unknown)}; this model's are {', '.join(use.value_lines)}"))
    missing = [n for n in use.values_required if n not in names]
    if missing or not names:
        out.append(("score_value_missing", f"no {', '.join(missing) or 'value'}"))
    if not out:
        records = records_of(case)
        row = (records or {}).get(case.meta["record_id"])
        for v in e.score.values:
            line = approved_line(use, v.name, case, records, row)
            if not math.isclose(v.line, line, abs_tol=ROUNDING):
                out.append(("score_line_wrong", f"{v.name} states line {v.line}; the approved line here is {round(line, 6)}"))
    return out
