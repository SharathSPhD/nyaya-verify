"""Double Metaphone (Lawrence Philips, 2000), full rule set, as `double_metaphone(word) -> (primary, secondary)`.

Port of the reference algorithm's logic (initial-letter exceptions, C/CH/G/J/S/T/W/Z special cases, Slavo-Germanic
and Romance alternates). Input is expected already transliterated to ASCII; non-letters are ignored. Codes are
capped at 4 characters like the reference when `maxlen=4`.
"""
from __future__ import annotations

import re

VOW = "AEIOUY"


def _at(w: str, i: int, *subs: str) -> bool:
    if i < 0:
        return False
    return any(w[i:i + len(s)] == s for s in subs)


def double_metaphone(word: str, maxlen: int = 4) -> tuple[str, str]:
    w = re.sub(r"[^A-Z]", "", word.upper())
    if not w:
        return "", ""
    n = len(w)
    last = n - 1
    slavo = bool(re.search(r"W|K|CZ|WITZ", w))
    P, S = [], []

    def add(p: str, s: str | None = None) -> None:
        P.append(p)
        S.append(p if s is None else s)

    def isv(i: int) -> bool:
        return 0 <= i < n and w[i] in VOW

    i = 0
    if _at(w, 0, "GN", "KN", "PN", "WR", "PS"):
        i = 1
    if w[0] == "X":
        add("S")
        i = 1
    while i < n:
        c = w[i]
        if c in VOW:
            if i == 0:
                add("A")
            i += 1
        elif c == "B":
            add("P")
            i += 2 if _at(w, i + 1, "B") else 1
        elif c == "C":
            if i > 1 and not isv(i - 2) and _at(w, i - 1, "ACH") and not _at(w, i + 2, "I") and \
                    (not _at(w, i + 2, "E") or _at(w, i - 2, "BACHER", "MACHER")):
                add("K")
                i += 2
            elif i == 0 and _at(w, i, "CAESAR"):
                add("S")
                i += 2
            elif _at(w, i, "CHIA"):
                add("K")
                i += 2
            elif _at(w, i, "CH"):
                if i > 0 and _at(w, i, "CHAE"):
                    add("K", "X")
                elif i == 0 and (_at(w, i + 1, "HARAC", "HARIS") or _at(w, i + 1, "HOR", "HYM", "HIA", "HEM")) \
                        and not _at(w, 0, "CHORE"):
                    add("K")
                elif _at(w, 0, "VAN ", "VON ", "SCH") or _at(w, i - 2, "ORCHES", "ARCHIT", "ORCHID") or \
                        _at(w, i + 2, "T", "S") or ((_at(w, i - 1, "A", "O", "U", "E") or i == 0) and
                                                    (_at(w, i + 2, "L", "R", "N", "M", "B", "H", "F", "V", "W")
                                                     or i + 2 >= n)):
                    add("K")
                elif i > 0:
                    add("X", "K") if _at(w, 0, "MC") else add("X", "K")
                else:
                    add("X")
                i += 2
            elif _at(w, i, "CZ") and not _at(w, i - 2, "WICZ"):
                add("S", "X")
                i += 2
            elif _at(w, i + 1, "CIA"):
                add("X")
                i += 3
            elif _at(w, i, "CC") and not (i == 1 and w[0] == "M"):
                if _at(w, i + 2, "I", "E", "H") and not _at(w, i + 2, "HU"):
                    if (i == 1 and w[0] == "A") or _at(w, i - 1, "UCCEE", "UCCES"):
                        add("KS")
                    else:
                        add("X")
                    i += 3
                else:
                    add("K")
                    i += 2
            elif _at(w, i, "CK", "CG", "CQ"):
                add("K")
                i += 2
            elif _at(w, i, "CI", "CE", "CY"):
                if _at(w, i, "CIO", "CIE", "CIA"):
                    add("S", "X")
                else:
                    add("S")
                i += 2
            else:
                add("K")
                if _at(w, i + 1, " C", " Q", " G"):
                    i += 3
                elif _at(w, i + 1, "C", "K", "Q") and not _at(w, i + 1, "CE", "CI"):
                    i += 2
                else:
                    i += 1
        elif c == "D":
            if _at(w, i, "DG"):
                if _at(w, i + 2, "I", "E", "Y"):
                    add("J")
                    i += 3
                else:
                    add("TK")
                    i += 2
            elif _at(w, i, "DT", "DD"):
                add("T")
                i += 2
            else:
                add("T")
                i += 1
        elif c == "F":
            add("F")
            i += 2 if _at(w, i + 1, "F") else 1
        elif c == "G":
            if _at(w, i + 1, "H"):
                if i > 0 and not isv(i - 1):
                    add("K")
                    i += 2
                elif i == 0:
                    if _at(w, i + 2, "I"):
                        add("J")
                    else:
                        add("K")
                    i += 2
                elif (i > 1 and _at(w, i - 2, "B", "H", "D")) or (i > 2 and _at(w, i - 3, "B", "H", "D")) or \
                        (i > 3 and _at(w, i - 4, "B", "H")):
                    i += 2
                else:
                    if i > 2 and w[i - 1] == "U" and _at(w, i - 3, "C", "G", "L", "R", "T"):
                        add("F")
                    elif i > 0 and w[i - 1] != "I":
                        add("K")
                    i += 2
            elif _at(w, i + 1, "N"):
                if i == 1 and isv(0) and not slavo:
                    add("KN", "N")
                elif not _at(w, i + 2, "EY") and w[i + 1:i + 2] != "Y" and not slavo:
                    add("N", "KN")
                else:
                    add("KN")
                i += 2
            elif _at(w, i + 1, "LI") and not slavo:
                add("KL", "L")
                i += 2
            elif i == 0 and (_at(w, i + 1, "Y") or _at(w, i + 1, "ES", "EP", "EB", "EL", "EY", "IB", "IL", "IN", "IE",
                                                       "EI", "ER")):
                add("K", "J")
                i += 2
            elif (_at(w, i + 1, "ER") or _at(w, i + 1, "Y")) and not _at(w, 0, "DANGER", "RANGER", "MANGER") and \
                    not _at(w, i - 1, "E", "I") and not _at(w, i - 1, "RGY", "OGY"):
                add("K", "J")
                i += 2
            elif _at(w, i + 1, "E", "I", "Y") or _at(w, i - 1, "AGGI", "OGGI"):
                if _at(w, 0, "VAN ", "VON ", "SCH") or _at(w, i + 1, "ET"):
                    add("K")
                elif _at(w, i + 1, "IER"):
                    add("J")
                else:
                    add("J", "K")
                i += 2
            else:
                add("K")
                i += 2 if _at(w, i + 1, "G") else 1
        elif c == "H":
            if (i == 0 or isv(i - 1)) and isv(i + 1):
                add("H")
                i += 2
            else:
                i += 1
        elif c == "J":
            if _at(w, i, "JOSE") or _at(w, 0, "SAN "):
                if (i == 0 and w[i + 4:i + 5] == "") or _at(w, 0, "SAN "):
                    add("H")
                else:
                    add("J", "H")
                i += 1
            else:
                if i == 0 and not _at(w, i, "JOSE"):
                    add("J", "A")
                elif isv(i - 1) and not slavo and (_at(w, i + 1, "A", "O")):
                    add("J", "H")
                elif i == last:
                    add("J", " ")
                elif not _at(w, i + 1, "L", "T", "K", "S", "N", "M", "B", "Z") and not _at(w, i - 1, "S", "K", "L"):
                    add("J")
                i += 2 if _at(w, i + 1, "J") else 1
        elif c == "K":
            add("K")
            i += 2 if _at(w, i + 1, "K") else 1
        elif c == "L":
            if _at(w, i + 1, "L"):
                if (i == n - 3 and _at(w, i - 1, "ILLO", "ILLA", "ALLE")) or \
                        ((_at(w, last - 1, "AS", "OS") or _at(w, last, "A", "O")) and _at(w, i - 1, "ALLE")):
                    add("L", " ")
                else:
                    add("L")
                i += 2
            else:
                add("L")
                i += 1
        elif c == "M":
            add("M")
            if (_at(w, i - 1, "UMB") and (i + 1 == last or _at(w, i + 2, "ER"))) or _at(w, i + 1, "M"):
                i += 2
            else:
                i += 1
        elif c == "N":
            add("N")
            i += 2 if _at(w, i + 1, "N") else 1
        elif c == "P":
            if _at(w, i + 1, "H"):
                add("F")
                i += 2
            else:
                add("P")
                i += 2 if _at(w, i + 1, "P", "B") else 1
        elif c == "Q":
            add("K")
            i += 2 if _at(w, i + 1, "Q") else 1
        elif c == "R":
            if i == last and not slavo and _at(w, i - 2, "IE") and not _at(w, i - 4, "ME", "MA"):
                add("", "R")
            else:
                add("R")
            i += 2 if _at(w, i + 1, "R") else 1
        elif c == "S":
            if _at(w, i - 1, "ISL", "YSL"):
                i += 1
            elif i == 0 and _at(w, i, "SUGAR"):
                add("X", "S")
                i += 1
            elif _at(w, i, "SH"):
                if _at(w, i + 1, "HEIM", "HOEK", "HOLM", "HOLZ"):
                    add("S")
                else:
                    add("X")
                i += 2
            elif _at(w, i, "SIO", "SIA") or _at(w, i, "SIAN"):
                add("S") if slavo else add("S", "X")
                i += 3
            elif (i == 0 and _at(w, i + 1, "M", "N", "L", "W")) or _at(w, i + 1, "Z"):
                add("S", "X")
                i += 2 if _at(w, i + 1, "Z") else 1
            elif _at(w, i, "SC"):
                if _at(w, i + 2, "H"):
                    if _at(w, i + 3, "OO", "ER", "EN", "UY", "ED", "EM"):
                        add("X", "SK") if _at(w, i + 3, "ER", "EN") else add("SK")
                    else:
                        add("X", "S") if (i == 0 and not isv(3) and w[3:4] != "W") else add("X")
                    i += 3
                elif _at(w, i + 2, "I", "E", "Y"):
                    add("S")
                    i += 3
                else:
                    add("SK")
                    i += 3
            else:
                if i == last and _at(w, i - 2, "AI", "OI"):
                    add("", "S")
                else:
                    add("S")
                i += 2 if _at(w, i + 1, "S", "Z") else 1
        elif c == "T":
            if _at(w, i, "TION") or _at(w, i, "TIA", "TCH"):
                add("X")
                i += 3
            elif _at(w, i, "TH") or _at(w, i, "TTH"):
                if _at(w, i + 2, "OM", "AM") or _at(w, 0, "VAN ", "VON ", "SCH"):
                    add("T")
                else:
                    add("0", "T")
                i += 2
            else:
                add("T")
                i += 2 if _at(w, i + 1, "T", "D") else 1
        elif c == "V":
            add("F")
            i += 2 if _at(w, i + 1, "V") else 1
        elif c == "W":
            if _at(w, i, "WR"):
                add("R")
                i += 2
            else:
                if i == 0 and (isv(i + 1) or _at(w, i, "WH")):
                    add("A", "F") if isv(i + 1) else add("A")
                if (i == last and isv(i - 1)) or _at(w, i - 1, "EWSKI", "EWSKY", "OWSKI", "OWSKY") or \
                        _at(w, 0, "SCH"):
                    add("", "F")
                elif _at(w, i, "WICZ", "WITZ"):
                    add("TS", "FX")
                i += 1
        elif c == "X":
            if not (i == last and (_at(w, i - 3, "IAU", "EAU") or _at(w, i - 2, "AU", "OU"))):
                add("KS")
            i += 2 if _at(w, i + 1, "C", "X") else 1
        elif c == "Z":
            if _at(w, i + 1, "H"):
                add("J")
                i += 2
            else:
                if _at(w, i + 1, "ZO", "ZI", "ZA") or (slavo and i > 0 and w[i - 1] != "T"):
                    add("S", "TS")
                else:
                    add("S")
                i += 2 if _at(w, i + 1, "Z") else 1
        else:
            i += 1
    p, s = "".join(P).strip(), "".join(S).strip()
    return (p[:maxlen], s[:maxlen]) if maxlen else (p, s)
