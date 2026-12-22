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


def _full_dates(v) -> list[str]:
    """The complete YYYY-MM-DD dates in a date of birth, which may be one value or a list; year-only or partial ones are left out."""
    out = []
    for x in v if isinstance(v, (list, tuple)) else [v]:
        if isinstance(x, datetime):
            out.append(x.date().isoformat())
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(x or "").strip()[:10]):
            out.append(str(x).strip()[:10])
    return out


def dob_gap_years(s, c, p, t):
    """Smallest year gap over the listed full dates; missing or partial dates give no gap, so no rule rests on them."""
    a, b = _full_dates(s.get("dob")), _full_dates((c or {}).get("dob"))
    if not a or not b:
        return None
    return min(abs(int(x[:4]) - int(y[:4])) for x in a for y in b)


def dob_exact(s, c, p, t):
    """True when a full date of birth equals one of the listed full dates; None when either side has no full date."""
    a, b = _full_dates(s.get("dob")), _full_dates((c or {}).get("dob"))
    return bool(set(a) & set(b)) if a and b else None


def dob_unconfirmed_same_year(s, c, p, t):
    """True when the birth years agree on a full date but no full date is equal. Always answers, so a clearing rule can
    require False and a caller that does not send the fact clears nothing."""
    return dob_gap_years(s, c, p, t) == 0 and dob_exact(s, c, p, t) is False


def alias_evidence(s, c, p, t):
    if not (comparable_name(s.get("name") or "") and normalise_name(s.get("name") or "")):
        return None                  # unknown, not "no alias": rules that need "no alias" must not fire either
    n = normalise_name(s["name"])
    return any(jaro_winkler(n, normalise_name(a)) >= p.get("threshold", 0.95)
               for a in (c or {}).get("aliases", []))


_LINEAGE_AR = {"بن", "ابن", "بنت", "ولد"}
_PART = 0.85                         # Jaro-Winkler at or above this: the same name part (absorbs a one-letter slip)


def arabic_name_parts(name: str) -> list[str]:
    """The name chain of an Arabic-script name (given, father, ..., family): vowel marks and lineage words dropped,
    hamza, alef-maqsura and ta-marbuta spellings folded, `عبد X` and `ابو X` kept as one part."""
    n = re.sub("[\u064B-\u065F\u0640\u0670]", "", name or "")
    n = re.sub("[أإآٱ]", "ا", n).replace("ى", "ي").replace("ة", "ه")
    words, out, i = [w for w in re.findall("[\u0621-\u064A]+", n)], [], 0
    while i < len(words):
        w = words[i]
        if w not in _LINEAGE_AR:
            if w in ("عبد", "ابو") and i + 1 < len(words):
                w, i = w + words[i + 1], i + 1
            out.append(w)
        i += 1
    return out


def _same(a: str, b: str) -> bool:
    """Same name part: close by Jaro-Winkler, or, for parts of four letters or more, one swap or one wrong letter apart."""
    if jaro_winkler(a, b) >= _PART:
        return True
    if len(a) != len(b) or len(a) < 4:
        return False
    d = [i for i in range(len(a)) if a[i] != b[i]]
    return len(d) == 1 or (len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]])


def _kind(x) -> str:
    return str((x or {}).get("entity_type") or "").lower()


def name_chain_conflict(s, c, p, t):
    """True when the two Arabic-script names state a different given name, or a different father's name that appears
    nowhere else in the other chain. None unless both sides say they are a person and carry an Arabic-script name of at
    least two parts."""
    if _kind(s) != "person" or _kind(c) != "person":
        return None
    a, b = arabic_name_parts(s.get("name_ar")), arabic_name_parts((c or {}).get("name_ar"))
    if len(a) < 2 or len(b) < 2:
        return None
    if not _same(a[0], b[0]):
        return True
    return len(a) >= 3 and len(b) >= 3 and not any(_same(a[1], x) for x in b[1:]) and not any(_same(b[1], x) for x in a[1:])


def name_chain_match(s, c, p, t):
    """True when given name, father's name and family name agree in Arabic script. None unless both sides are a person with a chain that long."""
    if _kind(s) != "person" or _kind(c) != "person":
        return None
    a, b = arabic_name_parts(s.get("name_ar")), arabic_name_parts((c or {}).get("name_ar"))
    if len(a) < 3 or len(b) < 3:
        return None
    return _same(a[0], b[0]) and _same(a[1], b[1]) and _same(a[-1], b[-1])


_LEGAL = frozenset("llc sal sarl wll pjsc psc fze fzc fzco co company ltd limited est inc plc saoc saog bsc kscc jsc "
                   "the and al el group".split())
# Words that say what a firm does or where it is, not which firm it is. They never make a conflict on their own.
_TRADE_WORDS = frozenset("trading traders contracting construction logistics shipping transport exchange foodstuff foods "
                         "real estate general investment holding bank jewellery jewelry gold technology services "
                         "industrial industries marine maritime travel tourism petroleum energy national gulf "
                         "international middle east medical pharma textiles motors auto".split())
_ORGS = frozenset({"company", "bank", "organisation", "organization"})


def org_brand_conflict(s, c, p, t):
    """True when two organisations' names each carry a distinguishing word the other lacks. Legal forms and trade words
    are ignored, and a word of three letters or fewer (likely an abbreviation) stops the answer being True. None unless
    both sides say they are organisations and both names are Latin with a distinguishing word."""
    if not all(_kind(x) in _ORGS for x in (s, c)):
        return None
    words = []
    for x in (s, c):
        name = x.get("name") or ""
        if not comparable_name(name):
            return None
        words.append([w for w in normalise_name(name).split() if w not in _LEGAL and w not in _TRADE_WORDS])
    a, b = words
    if not a or not b:
        return None
    ua = [w for w in a if not any(jaro_winkler(w, x) >= 0.84 for x in b)]
    ub = [w for w in b if not any(jaro_winkler(w, x) >= 0.84 for x in a)]
    return bool(ua and ub) and all(len(w) > 3 for w in ua + ub)


def attr_equal(s, c, p, t):
    a, b = s.get(p["attr"]), (c or {}).get(p["attr"])
    if a is None or b is None:
        return None if p.get("none_if_missing") else False
    return str(a).strip().upper() == str(b).strip().upper()
