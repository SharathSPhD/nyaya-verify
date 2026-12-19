"""Name-matching primitives (stdlib only): edit distances, Jaro-Winkler, phonetic codes, transliteration,
token-set and n-gram similarity. Pure functions; no I/O. Used by `screening`.

Double Metaphone is the full rule set (see `dmetaphone`). Non-Latin scripts: see `translit`.
"""
from __future__ import annotations

import re
import unicodedata

# ---------------------------------------------------------------- transliteration / normalisation
_CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
                ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r",
                 "s", "t", "u", "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya"]))
_GRK = dict(zip("αβγδεζηθικλμνξοπρσςτυφχψω",
                ["a", "v", "g", "d", "e", "z", "i", "th", "i", "k", "l", "m", "n", "x", "o", "p", "r", "s",
                 "s", "t", "y", "f", "ch", "ps", "o"]))
_SPECIAL = {"ß": "ss", "æ": "ae", "œ": "oe", "ø": "o", "đ": "d", "ł": "l", "þ": "th", "ð": "d"}
_TABLE = {**_CYR, **_GRK, **_SPECIAL}
_ARABIC_PREFIX = re.compile(r"\b(al|el|ul|bin|ibn|abu|abd)[\s\-']+", re.IGNORECASE)
_VARIANTS = [("mohammed", "muhammad"), ("mohammad", "muhammad"), ("mohamed", "muhammad"),
             ("mohamad", "muhammad"), ("muhammed", "muhammad"), ("mehmet", "muhammad"),
             ("yusuf", "yusuf"), ("youssef", "yusuf"), ("yousef", "yusuf"), ("yosef", "yusuf"),
             ("husain", "hussein"), ("hussain", "hussein"), ("hosein", "hussein"), ("hosseini", "hussein"),
             ("alexander", "alexandr"), ("aleksandr", "alexandr"), ("alexandre", "alexandr"),
             ("sergey", "sergei"), ("serguei", "sergei"), ("dmitry", "dmitri"), ("dmitriy", "dmitri"),
             ("wei", "wei"), ("gaddafi", "qadhafi"), ("kadhafi", "qadhafi"), ("qaddafi", "qadhafi")]
_HONORIFICS = {"mr", "mrs", "ms", "dr", "sheikh", "sheik", "hajji", "haji", "sir", "prof", "eng", "general"}


def transliterate(s: str) -> str:
    """Latin-ASCII form: Cyrillic/Greek mapped by table, then accents folded, lower-cased."""
    if any(ord(ch) >= 0x0590 for ch in s):
        from .translit import transliterate_script
        s = transliterate_script(s)
    out = []
    for ch in s.lower():
        out.append(_TABLE.get(ch, ch))
    t = unicodedata.normalize("NFKD", "".join(out))
    return "".join(c for c in t if not unicodedata.combining(c))


def normalize(name: str, *, variants: bool = True) -> str:
    """Lower-case ASCII, punctuation stripped, honorifics dropped, common spelling variants unified."""
    t = transliterate(name or "")
    t = re.sub(r"[^a-z0-9\s]", " ", t.replace("'", ""))
    toks = [w for w in t.split() if w not in _HONORIFICS]
    t = " ".join(toks)
    t = _ARABIC_PREFIX.sub(lambda m: m.group(1).lower() + " ", t + " ").strip()
    if variants:
        t = " ".join(dict(_VARIANTS).get(w, w) for w in t.split())
    return t


def tokens(name: str) -> list[str]:
    return normalize(name).split()


# ---------------------------------------------------------------- edit distances
def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def damerau_levenshtein(a: str, b: str) -> int:
    """Optimal string alignment: adds adjacent transposition as one edit."""
    la, lb = len(a), len(b)
    d = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        d[i][0] = i
    for j in range(lb + 1):
        d[0][j] = j
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            c = a[i - 1] != b[j - 1]
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + c)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[la][lb]


def levenshtein_sim(a: str, b: str) -> float:
    m = max(len(a), len(b))
    return 1.0 if m == 0 else 1.0 - damerau_levenshtein(a, b) / m


def jaro(a: str, b: str) -> float:
    if a == b:
        return 1.0
    la, lb = len(a), len(b)
    if not la or not lb:
        return 0.0
    w = max(la, lb) // 2 - 1
    ma, mb = [False] * la, [False] * lb
    m = 0
    for i in range(la):
        for j in range(max(0, i - w), min(lb, i + w + 1)):
            if not mb[j] and a[i] == b[j]:
                ma[i] = mb[j] = True
                m += 1
                break
    if not m:
        return 0.0
    t, k = 0, 0
    for i in range(la):
        if ma[i]:
            while not mb[k]:
                k += 1
            t += a[i] != b[k]
            k += 1
    t //= 2
    return (m / la + m / lb + (m - t) / m) / 3


def jaro_winkler(a: str, b: str, p: float = 0.1) -> float:
    j = jaro(a, b)
    pre = 0
    for x, y in zip(a[:4], b[:4]):
        if x != y:
            break
        pre += 1
    return j + pre * p * (1 - j)


def ngrams(s: str, n: int = 2) -> set[str]:
    s = f" {s} "
    return {s[i:i + n] for i in range(max(1, len(s) - n + 1))}


def ngram_jaccard(a: str, b: str, n: int = 2) -> float:
    x, y = ngrams(a, n), ngrams(b, n)
    return len(x & y) / len(x | y) if x | y else 1.0


# ---------------------------------------------------------------- token-level
def token_sort_sim(a: str, b: str) -> float:
    return jaro_winkler(" ".join(sorted(tokens(a))), " ".join(sorted(tokens(b))))


def token_set_sim(a: str, b: str) -> float:
    """Order-free; a name that is a token-subset of the other scores high (middle names, dropped
    surnames), but a single shared token against a longer name is capped at 0.85."""
    ta, tb = set(tokens(a)), set(tokens(b))
    if not ta or not tb:
        return 0.0
    inter = ta & tb
    base = " ".join(sorted(inter))
    ra = (base + " " + " ".join(sorted(ta - tb))).strip()
    rb = (base + " " + " ".join(sorted(tb - ta))).strip()
    best = jaro_winkler(ra, rb)
    if base:
        sub = jaro_winkler(base, ra), jaro_winkler(base, rb)
        lone = len(inter) < 2 and min(len(ta), len(tb)) == 1 and max(len(ta), len(tb)) > 1
        best = min(max(best, *sub), 0.85) if lone else max(best, *sub)
    return best


def best_token_alignment(a: str, b: str) -> float:
    """Greedy one-to-one alignment of tokens by Jaro-Winkler; averaged over the longer name."""
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    pairs = sorted(((jaro_winkler(x, y), i, j) for i, x in enumerate(ta) for j, y in enumerate(tb)),
                   reverse=True)
    ua, ub, tot = set(), set(), 0.0
    for s, i, j in pairs:
        if i in ua or j in ub:
            continue
        ua.add(i)
        ub.add(j)
        tot += s
    return tot / max(len(ta), len(tb))


def skeleton(word: str) -> str:
    """Consonant skeleton: initial letter kept, later vowels dropped, repeats collapsed. Bridges abjad scripts
    (Arabic/Hebrew write no short vowels): skeleton('muhammad') == skeleton('محمد') == 'mhmd'."""
    w = re.sub(r"[^a-z]", "", transliterate(word))
    w = w.replace("eo", "o").replace("eu", "u").translate(str.maketrans("gdb", "ktp"))
    w = w.replace("ph", "f").replace("ck", "k").replace("q", "k").replace("gh", "g").replace("kh", "k")
    out = ""
    for i, c in enumerate(w):
        if i and c in "aeiouwy" or (out and out[-1] == c):
            continue
        out += c
    return out


def skeleton_sim(a: str, b: str) -> float:
    ta, tb = [skeleton(x) for x in tokens(a)], [skeleton(x) for x in tokens(b)]
    if not ta or not tb:
        return 0.0
    pairs = sorted(((jaro_winkler(x, y), i, j) for i, x in enumerate(ta) for j, y in enumerate(tb)), reverse=True)
    ua, ub, tot = set(), set(), 0.0
    for s, i, j in pairs:
        if i in ua or j in ub:
            continue
        ua.add(i)
        ub.add(j)
        tot += s
    return tot / max(len(ta), len(tb))


def is_abjad(s: str) -> bool:
    """Scripts whose Latin rendering is vowel-poor or inconsistent (Arabic, Hebrew, Hangul)."""
    return any(0x0590 <= ord(c) <= 0x06FF or 0x0750 <= ord(c) <= 0x077F or 0xAC00 <= ord(c) <= 0xD7A3 for c in s)


# ---------------------------------------------------------------- phonetic
def soundex(word: str) -> str:
    w = re.sub(r"[^a-z]", "", transliterate(word))
    if not w:
        return ""
    codes = {c: d for d, cs in {"1": "bfpv", "2": "cgjkqsxz", "3": "dt", "4": "l", "5": "mn", "6": "r"}.items()
             for c in cs}
    out, last = w[0].upper(), codes.get(w[0], "")
    for c in w[1:]:
        d = codes.get(c, "")
        if d and d != last:
            out += d
        if c not in "hw":
            last = d
    return (out + "000")[:4]


def metaphone(word: str) -> str:
    """Original Metaphone (Lawrence Philips, 1990), standard rule set."""
    w = re.sub(r"[^A-Z]", "", transliterate(word).upper())
    if not w:
        return ""
    for pre, rep in (("AE", "E"), ("GN", "N"), ("KN", "N"), ("PN", "N"), ("WR", "R")):
        if w.startswith(pre):
            w = rep + w[2:]
            break
    if w[0] == "X":
        w = "S" + w[1:]
    elif w.startswith("WH"):
        w = "W" + w[2:]
    vow, out, i = frozenset("AEIOU"), [], 0
    while i < len(w):
        c = w[i]
        p = w[i - 1] if i else ""
        n = w[i + 1] if i + 1 < len(w) else ""
        nn = w[i + 2] if i + 2 < len(w) else ""
        if c == p and c != "C":
            i += 1
            continue
        if c in vow:
            if i == 0:
                out.append(c)
        elif c == "B":
            if not (p == "M" and i == len(w) - 1):
                out.append("B")
        elif c == "C":
            if n in frozenset("IEY"):
                if n == "I" and nn == "A":
                    out.append("X")
                elif p == "S":
                    pass
                else:
                    out.append("S")
            elif n == "H":
                out.append("X")
                i += 1
            else:
                out.append("K")
        elif c == "D":
            if n == "G" and nn in frozenset("IEY"):
                out.append("J")
                i += 1
            else:
                out.append("T")
        elif c == "G":
            if n == "H" and not (i + 2 < len(w) and nn not in vow) or n == "N" and (i + 2 == len(w) or (nn == "E" and w[i + 3:i + 4] == "D")):
                pass
            elif n in frozenset("IEY") and p != "G":
                out.append("J")
            else:
                out.append("K")
        elif c == "H":
            if n in vow and p not in frozenset("CSPTG"):
                out.append("H")
        elif c == "K":
            if p != "C":
                out.append("K")
        elif c == "P":
            if n == "H":
                out.append("F")
                i += 1
            else:
                out.append("P")
        elif c == "Q":
            out.append("K")
        elif c == "S":
            if n == "I" and nn in frozenset("OA"):
                out.append("X")
            elif n == "H":
                out.append("X")
                i += 1
            else:
                out.append("S")
        elif c == "T":
            if n == "I" and nn in frozenset("OA"):
                out.append("X")
            elif n == "H":
                out.append("0")
                i += 1
            elif not (n == "C" and nn == "H"):
                out.append("T")
        elif c == "V":
            out.append("F")
        elif c in "WY":
            if n in vow:
                out.append(c)
        elif c == "X":
            out.append("KS")
        elif c == "Z":
            out.append("S")
        else:  # F J L M N R
            out.append(c)
        i += 1
    return "".join(out)


def double_metaphone(word: str) -> tuple[str, str]:
    """Full Double Metaphone (see `dmetaphone`); input is transliterated to ASCII first."""
    from .dmetaphone import double_metaphone as _dm
    return _dm(transliterate(word))


def phonetic_match(a: str, b: str) -> float:
    """Per-token phonetic agreement in [0,1]: 1 for equal double-metaphone primary/secondary, 0.5 for equal
    Soundex only."""
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    score = 0.0
    used: set[int] = set()
    for x in ta:
        dx, sx = set(double_metaphone(x)), soundex(x)
        best, bj = 0.0, None
        for j, y in enumerate(tb):
            if j in used:
                continue
            dy = set(double_metaphone(y))
            s = 1.0 if dx & dy else 0.5 if sx == soundex(y) else 0.0
            if s > best:
                best, bj = s, j
        if bj is not None:
            used.add(bj)
        score += best
    return score / max(len(ta), len(tb))
