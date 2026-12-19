"""Serialise a case and an argument into AnTT data (no judgement here: the checker is Nyaya.antt).

Every value is a native number. Missing is 0. Numbers are scaled to integers, strings and ids are
interned per item, booleans have their own range, so equality and order on the encoding match the
Python values.
"""
from __future__ import annotations

import calendar
from datetime import datetime
from typing import Any

from ..core.model import Argument, Case
from ..core.pack import DomainPack

SCALE = 10 ** 9
NUM_OFF = 1 << 61
STR_OFF = 1 << 60
BOOL_OFF = 1 << 59
INF = 1 << 62
OPS = {"eq": 0, "ne": 1, "gt": 2, "ge": 3, "lt": 4, "le": 5}


def ts(d: datetime) -> int:
    return calendar.timegm(d.timetuple())


class Interner:
    def __init__(self):
        self.ids: dict[str, int] = {}

    def __call__(self, s: str) -> int:
        return self.ids.setdefault(s, len(self.ids) + 1)


def lst(items: list[str]) -> str:
    out = "nil"
    for x in reversed(items):
        out = f"(cons {x} {out})"
    return out


class Encoder:
    def __init__(self, case: Case, arg: Argument, pack: DomainPack):
        self.case, self.arg, self.pack = case, arg, pack
        self.i = Interner()
        # evidence ids first, in sorted order, so numeric order is the id tie-break (REQ-F1)
        for eid in sorted(e.id for e in case.evidence):
            self.i("ev:" + eid)

    def val(self, v: Any) -> int:
        if isinstance(v, bool):
            return BOOL_OFF + int(v)
        if isinstance(v, (int, float)):
            return NUM_OFF + round(v * SCALE)
        return STR_OFF + self.i("s:" + str(v))

    def sid(self, kind: str, name: str) -> int:
        return self.i(f"{kind}:{name}")

    def evidence(self) -> list[str]:
        prec = {p: n for n, p in enumerate(self.pack.pramana_precedence)}
        out = []
        for e in self.case.evidence:
            facts = lst([f"(mk_fa {self.sid('a', a)} {self.val(v)})" for a, v in e.facts.items()])
            lo = ts(e.valid_from) if e.valid_from else 0
            hi = ts(e.valid_to) if e.valid_to else INF
            scope = lst([f"(mk_fa {self.sid('k', k)} {self.val(v)})" for k, v in e.scope.items()])
            out.append(f"(mk_ev {self.sid('ev', e.id)} {self.sid('e', e.subject)} "
                       f"{prec.get(e.pramana, len(prec))} {ts(e.observed_at)} {lo} {hi} {facts} {scope})")
        return out

    def rules(self) -> list[str]:
        out = []
        for r in self.pack.rules:
            conds = []
            for c in r.when.all:
                a = self.sid("a", c.attr)
                if c.op == "in":
                    conds.append(f"(mk_cin {a} {lst([str(self.val(x)) for x in c.value])})")
                else:
                    conds.append(f"(mk_cnd {a} {OPS[c.op]} {self.val(c.value)})")
            hi = ts(r.effective_to) if r.effective_to else INF
            out.append(f"(mk_rl {self.sid('r', r.id)} {r.version} {0 if r.kind == 'vyapti' else 1} "
                       f"{r.priority} {ts(r.effective_from)} {hi} {self.sid('p', r.conclusion.predicate)} "
                       f"{self.sid('v', r.conclusion.value)} {lst(conds)})")
        return out

    def requirements(self) -> list[str]:
        return [f"(mk_rq {self.sid('a', p)} {q.min_variants} {q.window_days * 86400} "
                f"{lst([str(self.sid('src', s)) for s in q.sources])})"
                for p, q in self.pack.absence_requirements.items()]

    def searches(self) -> list[str]:
        return [f"(mk_sr {self.sid('s', s.id)} {self.sid('a', s.pratiyogin)} {ts(s.window_from)} "
                f"{ts(s.window_to)} {s.variants_checked} {lst([str(self.sid('src', x)) for x in s.sources])})"
                for s in self.case.searches]

    def case_term(self) -> str:
        a = self.arg
        expected = self.pack.decision_for(a.pratijna.predicate, a.pratijna.value)
        ents = lst([str(self.sid("e", e.id)) for e in self.case.entities])
        return (f"mk_cs {ts(self.case.decision_time)} {ents} {lst(self.evidence())} {lst(self.rules())} "
                f"{lst(self.requirements())} {lst(self.searches())} "
                f"{self.sid('d', self.pack.escalate_decision)} "
                f"{self.sid('d', expected) if expected else 0} {self.val(True)} {lst(self.scopes())}")

    def scopes(self) -> list[str]:
        return [f"(mk_sc {self.sid('a', a)} {self.sid('k', k)} {self.val(v)})"
                for a, req in self.pack.attr_scopes.items() for k, v in req.items()]

    def arg_term(self) -> str:
        a = self.arg
        hs = [f"(mk_ht {n + 1} {self.sid('e', h.subject)} {self.sid('a', h.attr)} {self.val(h.value)} "
              f"{lst([str(self.sid('ev', r)) for r in h.evidence_refs])})" for n, h in enumerate(a.hetu)]
        cited = [f"(mk_fa {self.sid('r', r.rule_id)} {r.version})" for r in a.udaharana]
        ab = [f"(mk_ab {self.sid('a', c.pratiyogin)} {self.sid('e', c.subject)} "
              f"{self.sid('s', c.search_ref) if c.search_ref else 0})" for c in a.absence_claims]
        grounds = {"lower_priority": 1, "conditions_unmet": 2, "not_in_force": 3}
        rb = [f"(mk_rb {self.sid('r', r.rule_id)} {grounds.get(r.ground or '', 0)})" for r in a.rebuttals]
        return (f"mk_ag {self.sid('e', a.pratijna.subject)} {self.sid('p', a.pratijna.predicate)} "
                f"{self.sid('v', a.pratijna.value)} {self.sid('d', a.nigamana.decision)} "
                f"{lst(hs)} {lst(cited)} {lst(ab)} {lst(rb)}")

    def history_term(self, history) -> str:
        out = []
        for h in history:
            facts = lst([f"(mk_fa {self.sid('a', a)} {self.val(v)})" for a, v in h.facts.items()])
            out.append(f"(mk_hc {facts} {self.sid('v', h.outcome)} {self.sid('r', h.cited) if h.cited else 0})")
        return lst(out)
