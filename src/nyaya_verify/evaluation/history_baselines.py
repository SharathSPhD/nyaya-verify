"""Baselines for rule-base audits that see the same outcome history as the upadhi check.

Both ignore Nyaya's logical criterion and use ordinary statistics:
  stat_subgroup: best single-condition split of the rule's adjudicated cases by Fisher's exact test,
                 Bonferroni-corrected; flags a case on the branch where the rule mostly fails.
  tree:          depth-2 decision tree on the rule's adjudicated cases; flags a case in a leaf that
                 predicts failure with purity >= 0.8 and >= 3 cases.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import fisher_exact

from ..core.facts import resolve_record
from ..core.model import Argument, Case, HistoryCase
from ..core.pack import DomainPack
from ..core.upadhi import _candidates


def _fired(pack: DomainPack, arg: Argument, history):
    r = pack.rule_store().get(arg.udaharana[0].rule_id, arg.udaharana[0].version)
    hist = [h for h in history if h.cited == r.id] or [h for h in history if r.satisfied_by(h.facts)]
    return r, hist


def stat_subgroup(case: Case, arg: Argument, pack: DomainPack, history: list[HistoryCase],
                  alpha: float = 0.05) -> bool:
    if not arg.udaharana:
        return False
    r, hist = _fired(pack, arg, history)
    if len(hist) < 6:
        return False
    v = r.conclusion.value
    stated = r.condition_attrs()
    facts = resolve_record(case, pack).values_for(arg.pratijna.subject)
    attrs = sorted({a for h in hist for a in h.facts} - stated)
    cands = [c for a in attrs for c in _candidates(a, [h.facts.get(a) for h in hist])]
    best = None
    for c in cands:
        a = c.attr
        inn = [h.outcome == v for h in hist if c.holds(h.facts.get(a))]
        out = [h.outcome == v for h in hist if not c.holds(h.facts.get(a))]
        if len(inn) < 2 or len(out) < 2:
            continue
        tab = [[sum(inn), len(inn) - sum(inn)], [sum(out), len(out) - sum(out)]]
        p = fisher_exact(tab)[1]
        if best is None or p < best[0]:
            best = (p, c, sum(inn) / len(inn), sum(out) / len(out))
    if best is None or best[0] * len(cands) >= alpha:
        return False
    _, c, rin, rout = best
    val = facts.get(c.attr)
    if val is None:
        return False
    branch_rate = rin if c.holds(val) else rout
    return branch_rate < 0.5


def tree(case: Case, arg: Argument, pack: DomainPack, history: list[HistoryCase]) -> bool:
    from sklearn.tree import DecisionTreeClassifier
    if not arg.udaharana:
        return False
    r, hist = _fired(pack, arg, history)
    if len(hist) < 6:
        return False
    v = r.conclusion.value
    facts = resolve_record(case, pack).values_for(arg.pratijna.subject)
    attrs = sorted({a for h in hist for a in h.facts} - r.condition_attrs())
    cols, enc = [], {}
    for a in attrs:
        vals = [h.facts.get(a) for h in hist]
        if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in vals if x is not None):
            enc[a] = ("num",)
            cols.append(lambda f, a=a: float(f.get(a) if f.get(a) is not None else 0.0))
        else:
            for val in sorted(set(map(repr, vals))):
                enc[(a, val)] = ("cat",)
                cols.append(lambda f, a=a, val=val: float(repr(f.get(a)) == val))
    X = np.array([[c(h.facts) for c in cols] for h in hist])
    y = np.array([h.outcome == v for h in hist])
    if y.all() or (~y).all():
        return False
    clf = DecisionTreeClassifier(max_depth=2, min_samples_leaf=3, random_state=0).fit(X, y)
    x = np.array([[c(facts) for c in cols]])
    leaf = clf.apply(x)[0]
    leaves = clf.apply(X)
    members = y[leaves == leaf]
    return len(members) >= 3 and (~members).mean() >= 0.8
