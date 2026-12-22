"""How two identity records compare. Pure functions, used by the feature store to make facts and by the verifier to
recompute them before it lets an alert be cleared."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime

def jaro_winkler(a: str, b: str, p: float = 0.1) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    md = max(len(a), len(b)) // 2 - 1
    am, bm = [False] * len(a), [False] * len(b)
    m = 0
    for i, ca in enumerate(a):
        for j in range(max(0, i - md), min(i + md + 1, len(b))):
            if not bm[j] and b[j] == ca:
                am[i] = bm[j] = True
                m += 1
                break
    if m == 0:
        return 0.0
    k = t = 0
    for i in range(len(a)):
        if am[i]:
            while not bm[k]:
                k += 1
            if a[i] != b[k]:
                t += 1
            k += 1
    jaro = (m / len(a) + m / len(b) + (m - t / 2) / m) / 3
    pref = 0
    for ca, cb in zip(a[:4], b[:4]):
        if ca != cb:
            break
        pref += 1
    return jaro + pref * p * (1 - jaro)


_HONORIFICS = {"mr", "mrs", "ms", "dr", "sheikh", "haji", "hajji", "prof", "sir", "mme", "mlle"}
_FOLD = str.maketrans({"ı": "i", "İ": "I", "ş": "s", "Ş": "S", "ğ": "g", "Ğ": "G", "ø": "o",
                       "æ": "ae", "ß": "ss", "đ": "d",
                       "Đ": "D", "ð": "d", "Ð": "D", "ł": "l", "Ł": "L", "þ": "th", "Þ": "Th", "ħ": "h", "Ħ": "H", "œ": "oe",
                       "Œ": "OE", "Æ": "AE", "Ø": "O", "ẞ": "SS"})


def normalise_name(name: str) -> str:
    s = name.translate(_FOLD)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    if "," in s:
        last, _, first = s.partition(",")
        s = f"{first} {last}"
    toks = [t for t in re.split(r"[^a-z]+", s) if t and t not in _HONORIFICS]
    return " ".join(sorted(toks))


def _date(v) -> datetime:
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v))


def comparable_name(name: str) -> bool:
    """False when `normalise_name` would drop a letter, or would leave nothing: a score on what is left means nothing
    (an Arabic-script name scored 0.0 against its own Latin listing and was cleared as a weak name)."""
    letters = unicodedata.normalize("NFKD", name.translate(_FOLD))
    kept = all(ch.isascii() or unicodedata.category(ch) == "Lm" for ch in letters if ch.isalpha())  # Lm: ʿ ʾ marks
    return kept and bool(normalise_name(name))


def name_similarity(s, c, p, t):
    """None (no fact, so no rule rests on the name and a person decides) when either name cannot be compared."""
    if not all(comparable_name(x) and normalise_name(x) for x in (s.get("name") or "", c.get("name") or "")):
        return None                  # also a name that is empty, or only titles, digits or punctuation
    return round(jaro_winkler(normalise_name(s["name"]), normalise_name(c["name"])), 4)


def dob_gap_years(s, c, p, t):
    if len(str(s.get("dob") or "")) < 10 or len(str(c.get("dob") or "")) < 10:
        return None                  # missing or year only: no gap, so no rule rests on it (it used to raise)
    return abs(_date(s["dob"]).year - _date(c["dob"]).year)


def alias_evidence(s, c, p, t):
    if not (comparable_name(s.get("name") or "") and normalise_name(s.get("name") or "")):
        return None                  # unknown, not "no alias": rules that need "no alias" must not fire either
    n = normalise_name(s["name"])
    return any(jaro_winkler(n, normalise_name(a)) >= p.get("threshold", 0.95)
               for a in (c or {}).get("aliases", []))


def attr_equal(s, c, p, t):
    a, b = s.get(p["attr"]), (c or {}).get(p["attr"])
    if a is None or b is None:
        return None if p.get("none_if_missing") else False
    return str(a).strip().upper() == str(b).strip().upper()
