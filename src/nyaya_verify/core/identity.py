"""How two identity records compare. Pure functions, used by the feature store to make facts and by the verifier to
recompute them before it lets an alert be cleared."""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime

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


def name_script(name: str) -> str:
    """`latin`, `arabic` or `cyrillic` when every letter of the name is in that script, else `other` (mixed, another
    script, or no letters). For audit records and monitoring only: no rule may read it."""
    found = set()
    for ch in unicodedata.normalize("NFKD", name):
        if ch.isalpha() and unicodedata.category(ch) != "Lm":
            u = unicodedata.name(ch, "")
            found.add(next((s.lower() for s in ("LATIN", "ARABIC", "CYRILLIC") if s in u), "other"))
    return found.pop() if len(found) == 1 else "other"


def _arabic_name(x) -> str:
    """The Arabic-script form a record carries: `name_ar` (say from the identity document), else `name` if it is Arabic."""
    for v in ((x or {}).get("name_ar"), (x or {}).get("name")):
        if v and re.search("[\\u0600-\\u06FF]", str(v)):
            return str(v)
    return ""


def same_arabic_name(s, c) -> bool:
    """True only when the two Arabic-script names have exactly the same parts after `arabic_name_parts` folding (at least
    two). No tolerance: one letter separates different given names (Hasan/Husayn, Amin/Amina), so a slip goes to a person.
    It can support a confirmation, which also needs the date, and it is never a partial score that could clear anything."""
    a, b = arabic_name_parts(_arabic_name(s)), arabic_name_parts(_arabic_name(c))
    return len(a) >= 2 and a == b


def name_similarity(s, c, p, t):
    """Jaro-Winkler on the Latin names, or 1.0 when the two Arabic-script names fully match, whichever is higher. None (no
    fact, so no rule rests on the name and a person decides) when neither comparison is possible."""
    arabic = 1.0 if same_arabic_name(s, c or {}) else None
    if not all(comparable_name(x) and normalise_name(x) for x in (s.get("name") or "", (c or {}).get("name") or "")):
        return arabic                # also a name that is empty, or only titles, digits or punctuation
    return arabic or round(jaro_winkler(normalise_name(s["name"]), normalise_name(c["name"])), 4)


_TIME = r"(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?"


def full_date(x) -> str | None:
    """YYYY-MM-DD when the whole value is one real calendar date after 1900, optionally with an ISO time; else None.
    A year of 1900 or earlier is a filler (1900-00-00, the spreadsheet epoch) or a calendar not converted (Hijri)."""
    if isinstance(x, datetime):
        x = x.date()
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})" + _TIME, str(x or "").strip())
    if not m:
        return None
    try:
        return m.group(1) if date.fromisoformat(m.group(1)).year > 1900 else None
    except ValueError:
        return None


def _full_dates(v) -> list[str]:
    """The complete dates in a date of birth, which may be one value or a list; anything `full_date` refuses is left out."""
    return [d for x in (v if isinstance(v, (list, tuple)) else [v]) if (d := full_date(x))]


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


def _written_years(v) -> set[str]:
    """Years of everything written like a date, real or not: enough to hold a hit, never to confirm or clear one."""
    return {y for x in (v if isinstance(v, (list, tuple)) else [v]) for y in re.findall(r"(\d{4})-\d{2}-\d{2}", str(x or ""))}


def dob_unconfirmed_same_year(s, c, p, t):
    """True when a birth year written on one side is written on the other but no full date is equal, also where one is not
    a real date (month 19). Always answers, so a clearing rule can require False and a caller that does not send the fact
    clears nothing."""
    return bool(_written_years(s.get("dob")) & _written_years((c or {}).get("dob"))) and dob_exact(s, c, p, t) is not True


def date_explained(a: str, b: str) -> bool:
    """Two full dates (`full_date`) that one ordinary recording error would reconcile: a 1 January or 31 December
    placeholder, day and month swapped, or a single wrong or mistyped component."""
    x, y = (tuple(int(n) for n in v.split("-")) for v in (a, b))
    if {(1, 1), (12, 31)} & {x[1:], y[1:]} or x == (y[0], y[2], y[1]):
        return True
    return sum(i == j for i, j in zip(x, y)) >= 2


def dob_conflict(s, c, p, t):
    """True only when both sides hold full dates of birth and no pair of them can be put down to a recording error. A
    partial date beside the full ones could be the right one, so it gives False; no full date gives no fact."""
    a, b = _full_dates(s.get("dob")), _full_dates((c or {}).get("dob"))
    if not a or not b:
        return None
    given = [v for side in (s, c) for v in (side["dob"] if isinstance(side["dob"], (list, tuple)) else [side["dob"]])]
    if len(a) + len(b) < len(given):
        return False
    return not any(x == y or date_explained(x, y) for x in a for y in b)


def dob_far_apart(s, c, p, t):
    """True when the dates conflict and every listed pair also differs in day, month and year and by 20 years or more: no
    one slip of a single field, and no two, gives that. No full date gives no fact."""
    a, b = _full_dates(s.get("dob")), _full_dates((c or {}).get("dob"))
    if not a or not b:
        return None
    if not dob_conflict(s, c, p, t):
        return False
    return all(abs(int(x[:4]) - int(y[:4])) >= 20 and x[5:7] != y[5:7] and x[8:10] != y[8:10] for x in a for y in b)


# Document kinds whose number stays with the holder. A passport or residence permit gets a new number when renewed, and
# the records carry no issue date or issuing country to rule that out, so their numbers never count.
LIFELONG_ID = {"national_id"}
IDENTITY_DOCUMENTS = LIFELONG_ID | {"passport"}


def _slip_apart(a: str, b: str) -> bool:
    """True when two numbers are within two single-character errors (wrong, missing, extra, or two neighbours swapped)."""
    two, one = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            best = min(one[j] + 1, row[j - 1] + 1, one[j - 1] + (x != y))
            if two and j > 1 and x == b[j - 2] and a[i - 2] == y:
                best = min(best, two[j - 2] + 1)
            row.append(best)
        two, one = one, row
    return one[-1] <= 2


def id_number_other(s, c, p, t):
    """True when both sides hold a lifelong ID number of the same kind and the two differ by more than a typing slip; None
    for any other kind of document or a missing number."""
    c = c or {}
    kind = str(s.get("id_type") or "").strip().lower()
    a, b = (_number(x.get("id_number")) for x in (s, c))     # "N/A" or 000000 is no number, never a different one
    if kind not in LIFELONG_ID or str(c.get("id_type") or "").strip().lower() != kind or not a or not b:
        return None
    if len(a) != len(b):
        return None                  # one may be a part of the other, or written in another format
    return not _slip_apart(a, b)


def id_number_conflict(s, c, p, t):
    """True when both sides hold a number of the same identity document (national ID or passport), of the same length and
    more than a typing slip apart. A renewed passport reads as a conflict, so it may only hold a match back for a person,
    never clear one. None for other or differing kinds of document, or a missing number."""
    c = c or {}
    kind = str(s.get("id_type") or "").strip().lower()
    a, b = (_number(x.get("id_number")) for x in (s, c))     # "N/A" or 000000 is no number, never a different one
    if kind not in IDENTITY_DOCUMENTS or str(c.get("id_type") or "").strip().lower() != kind or not a or not b or len(a) != len(b):
        return None
    return not _slip_apart(a, b)


def _country(v) -> str | None:
    """One two-letter country code, or None: a country name, a list or an empty value says nothing."""
    code = str(v or "").strip().upper()
    return {"UK": "GB"}.get(code, code) if re.fullmatch(r"[A-Z]{2}", code) else None


def nationality_equal(s, c, p, t):
    """True or False only when both records hold one country code; None otherwise, so nothing rests on it."""
    a, b = _country(s.get("nationality")), _country((c or {}).get("nationality"))
    return None if a is None or b is None else a == b


def dob_slips(a: str, b: str) -> list[str]:
    """The ordinary recording errors that could turn one of two different full dates into the other, in words, for the
    person who checks them. Empty when none does. A year not converted from another calendar is not a full date here."""
    x, y = (tuple(int(n) for n in v.split("-")) for v in (a, b))
    out = []
    if {(1, 1), (12, 31)} & {x[1:], y[1:]}:
        out.append("one date may be a placeholder (1 January or 31 December)")
    if x == (y[0], y[2], y[1]):
        out.append("day and month swapped")
    u, v = a.replace("-", ""), b.replace("-", "")
    at = [i for i in range(8) if u[i] != v[i]]
    if len(at) == 1:
        out.append("one digit differs")
    if len(at) == 2 and at[1] == at[0] + 1 and u[at[0]] == v[at[1]] and u[at[1]] == v[at[0]]:
        out.append("two neighbouring digits swapped")
    if x[1:] == y[1:] and abs(x[0] - y[0]) == 1:
        out.append("year off by one")
    if not out and sum(i == j for i, j in zip(x, y)) == 2:
        out.append("only the " + ("year" if x[0] != y[0] else "month" if x[1] != y[1] else "day") + " differs")
    return out


def dob_check(own: dict, listed: dict) -> dict | None:
    """What a person is shown when two full dates of birth differ: both dates, the slips that could explain it, and which
    way it leans. It is a note, not a decision, and clears nothing."""
    a, b = _full_dates(own.get("dob")), _full_dates(listed.get("dob"))
    if not a or not b or set(a) & set(b):
        return None
    conflict = dob_conflict(own, listed, {}, None)
    return {"customer": a[0], "listed": b[0], "slips": dob_slips(a[0], b[0]),
            "reading": "probably someone else, check the date of birth" if conflict
            else "may be the same person, one date looks mistyped"}


def alias_evidence(s, c, p, t):
    if not (comparable_name(s.get("name") or "") and normalise_name(s.get("name") or "")):
        return None                  # unknown, not "no alias": rules that need "no alias" must not fire either
    if (c or {}).get("aliases") is None:
        return None                  # the entry's aliases were not supplied: unknown, not "none match"
    n = normalise_name(s["name"])
    return any(jaro_winkler(n, normalise_name(a)) >= p.get("threshold", 0.95)
               for a in c["aliases"])


_LINEAGE_AR = {"بن", "ابن", "بنت", "ولد"}
# Persian and Urdu keyboards type these for the Arabic letters; vowel and other marks and joiners carry no identity.
_AR_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "\u06cc": "ي", "\u06a9": "ك",
                          "\u06c1": "ه", "\u06be": "ه", "\u0640": None})


def arabic_name_parts(name: str) -> list[str]:
    """The name chain of an Arabic-script name (given, father, ..., family): marks and lineage words dropped, hamza,
    alef-maqsura, ta-marbuta and Persian/Urdu keyboard spellings folded, `عبد X` and `ابو X` kept as one part.

    Empty, so no fact rests on the name, when it holds a digit or any letter outside that folding: cutting such a letter
    out would split words and make different names look alike, or the same name look different."""
    n = "".join(ch for ch in unicodedata.normalize("NFC", name or "") if unicodedata.category(ch) not in ("Mn", "Cf"))
    n = n.translate(_AR_FOLD)
    if any(ch.isalnum() and not "\u0621" <= ch <= "\u064a" for ch in n):
        return []
    words, out, i = re.findall("[\u0621-\u064a]+", n), [], 0
    while i < len(words):
        w = words[i]
        if w not in _LINEAGE_AR:
            if w in ("عبد", "ابو") and i + 1 < len(words):
                w, i = w + words[i + 1], i + 1
            out.append(w)
        i += 1
    return out


_NO_NUMBER = {"", "NA", "NONE", "NULL", "UNKNOWN", "NOTAVAILABLE", "NOTKNOWN", "NOTPROVIDED", "NOTSTATED",
              "NOTAPPLICABLE", "TBC", "TBA", "NIL", "NAN", "MISSING"}


def _document_type(v) -> str:
    """'passport' and 'Passport No.' are one type; anything unrecognised is kept as written."""
    t = "".join(ch for ch in str(v or "").lower() if ch.isalnum())
    if "passport" in t:
        return "passport"
    if "national" in t or "identitycard" in t:
        return "national_id"
    return t


def _number(v) -> str | None:
    n = "".join(str(unicodedata.digit(ch)) if ch.isdigit() else ch        # ١٢٣ and 123 are one number
                for ch in str(v if v is not None else "").upper() if ch.isalnum())
    return None if n in _NO_NUMBER or set(n) <= {"0"} or set(n) <= {"X"} else n     # 000000 and XXXX fill a field, no more


def attr_equal(s, c, p, t):
    """True: the same number (spaces, hyphens and case aside) unless both sides say it is a different kind of
    document. False: different numbers of one stated kind. Anything else is unknown, never "they differ"."""
    a, b = _number(s.get(p["attr"])), _number((c or {}).get(p["attr"]))
    if a is None or b is None:
        return None
    kind = p.get("same_kind")             # e.g. a passport number says nothing about a national ID number
    if not kind:
        return a == b
    mine, theirs = _document_type(s.get(kind)), _document_type((c or {}).get(kind))
    if a == b:
        known = {"passport", "national_id"}
        return None if mine != theirs and {mine, theirs} <= known else True
    return False if mine and mine == theirs else None
