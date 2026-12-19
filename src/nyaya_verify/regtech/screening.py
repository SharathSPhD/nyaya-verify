"""Sanctions / PEP / adverse-name screening service (software layer, deterministic, no ML).

    s = Screener(entries, ScreeningConfig.from_dict(cfg["screening"]))
    hits = s.screen("Muhammad Qadhafi", dob="1972-06-01", country="LY")

Pipeline: normalise+transliterate -> block (phonetic and prefix keys) -> score every candidate name and alias
with a weighted blend of Jaro-Winkler (token-sorted), token-set, greedy token alignment, bigram Jaccard,
Damerau-Levenshtein and phonetic agreement -> adjust by date of birth and country -> band (alert/review).
Every hit carries its component scores so an analyst (or the verifier) can see why it fired.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from . import textsim as T

_COMPANY_SUFFIX = {"ltd", "llc", "inc", "sa", "bv", "gmbh", "plc", "co", "corp", "ag", "nv", "limited"}


@dataclass
class WatchEntry:
    id: str
    name: str
    list_type: str = "sanctions"          # sanctions | pep | adverse | internal
    dob: str | None = None
    country: str | None = None
    aliases: list[str] = field(default_factory=list)
    source: str = ""


@dataclass
class ScreeningConfig:
    weights: dict[str, float] = field(default_factory=lambda: {
        "jaro_winkler": 0.25, "token_set": 0.20, "alignment": 0.25, "ngram": 0.10, "levenshtein": 0.10,
        "phonetic": 0.10})
    alert_threshold: float = 0.88
    review_threshold: float = 0.75
    dob_match_bonus: float = 0.05
    dob_year_tolerance: int = 1           # |gap| <= tolerance counts as a (fuzzy) match
    dob_mismatch_penalty: float = 0.15
    country_mismatch_penalty: float = 0.03
    strip_company_suffixes: bool = True
    max_hits: int = 10

    @classmethod
    def from_dict(cls, d: dict | None) -> ScreeningConfig:
        d = dict(d or {})
        base = cls()
        w = {**base.weights, **(d.pop("weights", {}) or {})}
        return cls(weights=w, **{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class Hit:
    entry_id: str
    list_type: str
    matched_name: str
    matched_alias: bool
    score: float
    name_score: float
    components: dict[str, float]
    dob_match: bool | None
    dob_gap_years: int | None
    country_match: bool | None
    band: str                              # alert | review
    source: str = ""

    def to_dict(self) -> dict:
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in self.__dict__.items()
                if k != "components"} | {"components": {k: round(v, 4) for k, v in self.components.items()}}


def _year(s: str | None) -> int | None:
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10]).year
    except ValueError:
        return int(s[:4]) if s[:4].isdigit() else None


class Screener:
    def __init__(self, entries: list[WatchEntry], config: ScreeningConfig | None = None):
        self.cfg = config or ScreeningConfig()
        self.entries = {e.id: e for e in entries}
        self._names: dict[str, list[tuple[str, bool]]] = {}
        self._index: dict[str, set[str]] = defaultdict(set)
        for e in entries:
            names = [(e.name, False)] + [(a, True) for a in e.aliases if a]
            self._names[e.id] = names
            for n, _ in names:
                for k in self._keys(n):
                    self._index[k].add(e.id)

    # ----------------------------------------------------------------- blocking
    def _norm(self, name: str) -> str:
        n = T.normalize(name)
        if self.cfg.strip_company_suffixes:
            n = " ".join(w for w in n.split() if w not in _COMPANY_SUFFIX)
        return n

    def _keys(self, name: str) -> set[str]:
        keys: set[str] = set()
        for tok in self._norm(name).split():
            keys.update({"dm:" + c for c in T.double_metaphone(tok) if c})
            keys.add("sx:" + T.soundex(tok))
            keys.add("sk:" + T.skeleton(tok))
            if len(tok) >= 3:
                keys.add("p3:" + tok[:3])
        return keys

    def candidates(self, name: str) -> set[str]:
        out: set[str] = set()
        for k in self._keys(name):
            out |= self._index.get(k, set())
        return out

    # ----------------------------------------------------------------- scoring
    def components(self, a: str, b: str) -> dict[str, float]:
        na, nb = self._norm(a), self._norm(b)
        return {
            "jaro_winkler": T.jaro_winkler(" ".join(sorted(na.split())), " ".join(sorted(nb.split()))),
            "token_set": T.token_set_sim(na, nb),
            "alignment": T.best_token_alignment(na, nb),
            "ngram": T.ngram_jaccard(na, nb),
            "levenshtein": T.levenshtein_sim(na, nb),
            "phonetic": T.phonetic_match(na, nb),
        }

    def name_score(self, a: str, b: str) -> tuple[float, dict[str, float]]:
        c = self.components(a, b)
        w = self.cfg.weights
        tot = sum(w.values()) or 1.0
        score = sum(c[k] * w.get(k, 0.0) for k in c) / tot
        if T.is_abjad(a) or T.is_abjad(b):          # vowel-less scripts: also compare consonant skeletons
            c["skeleton"] = T.skeleton_sim(a, b)
            score = max(score, 0.95 * c["skeleton"])
        return score, c

    def score_pair(self, name: str, entry: WatchEntry, dob: str | None = None,
                   country: str | None = None) -> Hit | None:
        best = None
        for n, is_alias in self._names[entry.id]:
            s, c = self.name_score(name, n)
            if best is None or s > best[0]:
                best = (s, c, n, is_alias)
        s, comps, matched, is_alias = best
        cfg = self.cfg
        dob_match = gap = None
        ya, yb = _year(dob), _year(entry.dob)
        if ya is not None and yb is not None:
            gap = abs(ya - yb)
            dob_match = gap <= cfg.dob_year_tolerance
        cmatch = None if not (country and entry.country) else country.upper() == entry.country.upper()
        score = s
        if dob_match is True:
            score = min(1.0, score + cfg.dob_match_bonus)
        elif dob_match is False:
            score -= cfg.dob_mismatch_penalty
        if cmatch is False:
            score -= cfg.country_mismatch_penalty
        band = ("alert" if score >= cfg.alert_threshold
                else "review" if score >= cfg.review_threshold else None)
        if band is None:
            return None
        return Hit(entry.id, entry.list_type, matched, is_alias, score, s, comps, dob_match, gap, cmatch,
                   band, entry.source)

    def pair_features(self, name: str, entry: WatchEntry, dob: str | None = None,
                      country: str | None = None) -> dict[str, float]:
        """Un-thresholded numeric features for the ML tier (alert-disposition model)."""
        best = None
        for n, is_alias in self._names[entry.id]:
            s, c = self.name_score(name, n)
            if best is None or s > best[0]:
                best = (s, c, is_alias)
        s, c, is_alias = best
        ya, yb = _year(dob), _year(entry.dob)
        gap = abs(ya - yb) if ya is not None and yb is not None else -1
        cm = None if not (country and entry.country) else country.upper() == entry.country.upper()
        return {**c, "name_score": s, "alias": float(is_alias), "dob_known": float(gap >= 0),
                "dob_gap": float(max(gap, 0)), "dob_match": float(0 <= gap <= self.cfg.dob_year_tolerance),
                "country_known": float(cm is not None), "country_match": float(bool(cm)),
                "list_pep": float(entry.list_type == "pep"),
                "len_ratio": min(len(name), len(entry.name)) / max(len(name), len(entry.name), 1)}

    def screen(self, name: str, dob: str | None = None, country: str | None = None) -> list[Hit]:
        hits = [h for eid in self.candidates(name)
                if (h := self.score_pair(name, self.entries[eid], dob, country))]
        hits.sort(key=lambda h: (-h.score, h.entry_id))
        return hits[: self.cfg.max_hits]

    def screen_batch(self, subjects: list[dict]) -> list[list[Hit]]:
        return [self.screen(s["name"], s.get("dob"), s.get("country")) for s in subjects]
