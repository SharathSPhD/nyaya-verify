"""Is a model score the argument rests on the score the pack approved, for this record, made from what it had to be made from?

Checks the score evidence the argument cites (a correct case often carries another record's score as
well). The pack holds each model's approved use and lines; nothing is taken from the case that could widen them. It assumes the
evidence and `case.meta` are written by the bank's own systems: a made-up value with an approved version would pass.
"""
from __future__ import annotations

import math
from datetime import timedelta

from ..context import VerificationContext
from ..findings import Finding
from ..score_record import approved_line, gaps, records_of, required_inputs, routine
from .base import register

ROUNDING = 1e-6                 # producers record values and lines to six places
_SCORE_FACTS = ("card_score", "scam_score")
_ACTS = ("release", "allow", "block")     # decisions a score may only ground in its approved use; a hold or review may cite any
_FLAGS = (("_below_release_line", "release_below"), ("_above_block_line", "block_above"))


def _is_score_item(e) -> bool:
    return e.score is not None or any(k in _SCORE_FACTS or k.endswith(("_release_line", "_block_line")) for k in e.facts)


@register
class ScoreProvenance:
    name = "score_provenance"

    def detect(self, ctx: VerificationContext):
        pack, case, arg = ctx.pack, ctx.case, ctx.argument
        if not pack.models:
            return
        cited = {ref for h in arg.hetu for ref in h.evidence_refs}
        items = [e for e in case.evidence if e.id in cited and _is_score_item(e)]

        def fault(hetvabhasa, kind, message, *refs):
            return Finding(hetvabhasa, kind, "hetu", message, refs)

        def uncheckable(kind, message, ref):
            return Finding("vyapyatva_asiddha", kind, "hetu", message, (ref,), severity="uncheckable")

        rules = {(r.id, r.version): r for r in pack.rules}
        for ref in arg.udaharana:
            rule = rules.get((ref.rule_id, ref.version))
            if rule and rule.model and not any(e.score is None or e.score.model == rule.model for e in items) or (
                    rule and rule.model and not items):
                yield fault("vyapyatva_asiddha", "score_without_provenance",
                            f"{rule.id} reads the {rule.model} score and no cited evidence says where one came from", rule.id)
        records = records_of(case)
        row = (records or {}).get(case.meta.get("record_id"))
        for e in items:
            s = e.score
            if s is None:
                yield uncheckable("score_without_provenance", f"{e.id} holds a score and no score record", e.id)
                continue
            use = pack.models.get(s.model)
            if use is None:
                yield fault("vyapyatva_asiddha", "score_model_not_approved", f"no approved use of model {s.model}", e.id)
                continue
            if s.model_version not in use.versions:
                yield fault("vyapyatva_asiddha", "score_version_not_approved", f"{s.model} {s.model_version} is not approved", e.id)
            if arg.nigamana.decision.startswith(_ACTS) and arg.nigamana.decision not in use.decisions:
                yield fault("vyapyatva_asiddha", "score_outside_approved_use",
                            f"{s.model} may not ground '{arg.nigamana.decision}'", e.id)
            if case.meta.get("record_id") is not None and s.made_for != case.meta["record_id"]:
                yield fault("ashraya_asiddha", "score_for_another_record",
                            f"the score in {e.id} was made for {s.made_for}, not for what is being decided", e.id)
            age = case.decision_time - e.observed_at
            if age < timedelta(0) or (use.max_age_days is not None and age > timedelta(days=use.max_age_days)):
                yield fault("kalatita", "score_out_of_date", f"the score in {e.id} is dated {e.observed_at.date()}", e.id)
            missing = gaps(case, use, e)
            for kind, message in missing:
                yield uncheckable(kind, f"{e.id}: {message}", e.id)
            kinds = {k for k, _ in missing}
            if "score_record_incomplete" not in kinds:
                yield from self._inputs(e, use, records, row, fault)
            yield from self._values(e, use, fault)
            if not kinds & {"score_record_incomplete", "score_value_unknown", "score_value_missing"}:
                yield from self._sides(e, use, case, records, row, fault)

    @staticmethod
    def _inputs(e, use, records, row, fault):
        beyond = [i for i in e.score.inputs if i not in records or records[i]["at"] > row["at"]] if row else []
        if beyond:
            yield fault("vyapyatva_asiddha", "score_inputs_not_in_record",
                        f"the score read {len(beyond)} record(s) the case does not hold, or later than the one decided", e.id)
        for name in use.inputs_must_include:
            need = required_inputs(name, records, row)
            if need - set(e.score.inputs):
                yield fault("vyapyatva_asiddha", "score_inputs_incomplete",
                            f"the score left out {len(need - set(e.score.inputs))} record(s) of {name}", e.id)

    @staticmethod
    def _values(e, use, fault):
        s = e.score
        if use.features_fixed_at and (set(s.features_fixed_at) != set(use.features_fixed_at) or any(
                not math.isclose(s.features_fixed_at[k], v, abs_tol=ROUNDING) for k, v in use.features_fixed_at.items())):
            yield fault("vyapyatva_asiddha", "score_features_not_fixed", "the reference score was not made as the pack says", e.id)
        for fact, value in e.facts.items():
            if fact in _SCORE_FACTS and not any(math.isclose(value, v.value, abs_tol=ROUNDING) for v in s.values):
                yield fault("svarupa_asiddha", "score_value_wrong", f"{fact} is not one of the scores the model gave", e.id)

    @staticmethod
    def _sides(e, use, case, records, row, fault):
        """A flag the decision can rest on, checked against the pack's own lines, whatever line the record states."""
        values = {v.name: v.value for v in e.score.values}
        lines = {n: approved_line(use, n, case, records, row) for n in values}
        for fact, value in e.facts.items():
            for suffix, key in _FLAGS:
                if not (fact.endswith(suffix) and value is True):
                    continue
                over = key == "block_above"
                held = [n for n in values if (use.value_lines[n] == "block") == over]
                ok = bool(held) and all(values[n] >= lines[n] - ROUNDING if over else values[n] < lines[n] + ROUNDING
                                        for n in held)
                if not ok:
                    yield fault("svarupa_asiddha", "score_side_wrong", f"{fact} is not borne out by the scores and lines", e.id)
                elif key == "release_below" and row is not None and "irregular_payments_180d" in use.inputs_must_include:
                    counted = required_inputs("irregular_payments_180d", records, row)
                    if routine(row, records):          # the score reads it, but it is not money outside a pattern
                        counted -= {row["id"]}
                    sent = sum(float(records[i]["amount"]) for i in counted)
                    if sent <= float(case.meta["ledger"].get("monthly_income") or 0) + ROUNDING:
                        continue
                    if any(records[i].get("payee") is None for i in counted):    # it may have been regular: cannot tell
                        yield Finding("vyapyatva_asiddha", "score_record_incomplete", "hetu",
                                      f"{e.id}: missing 'payee' on ledger records, so whether more than a month's income went "
                                      "outside a regular pattern cannot be told", (e.id,), severity="uncheckable")
                    else:
                        yield fault("svarupa_asiddha", "score_side_wrong",
                                    f"{fact} says release, but more than a month's income was sent outside a regular pattern", e.id)
