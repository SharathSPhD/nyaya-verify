"""Invented names by region (syllable inventories), so no record can be a real person by construction.
A tiny pool of very common given names gives organic namesake collisions with sanctions lists."""
from __future__ import annotations

import random

_INV = {
    "Europe & Central Asia": (["bor", "vel", "mar", "ka", "li", "sten", "dor", "an", "ul", "viz", "ret", "sa"], ["ov", "ek", "in", "ski", "man", "berg", "ar"]),
    "East Asia & Pacific": (["shen", "mai", "ko", "ra", "tun", "hai", "lo", "min", "sa", "ku"], ["wei", "do", "gan", "ri", "xu", "ta"]),
    "Latin America & Caribbean": (["ca", "ro", "ma", "ber", "lu", "san", "ta", "vi", "del"], ["ez", "ino", "ales", "ona", "ira", "edo"]),
    "Middle East, North Africa, Afghanistan & Pakistan": (["ha", "sa", "ra", "mu", "ka", "ab", "far", "zi", "nas"], ["ir", "ullah", "ani", "oun", "ad", "eem"]),
    "Sub-Saharan Africa": (["ko", "ade", "ngu", "ba", "te", "mwa", "se", "zu", "lun"], ["mbe", "yi", "ndo", "ku", "wa", "tho"]),
    "South Asia": (["ra", "vik", "sun", "dev", "ni", "pra", "ar", "mah", "gan"], ["esh", "ita", "avi", "jan", "ya", "dhar"]),
    "North America": (["bro", "wen", "ha", "mil", "dal", "ros", "car", "fin"], ["ton", "ley", "son", "wick", "dell", "ford"]),
}
COMMON = ["Mohammed", "Ali", "Ahmed", "Ivan", "Wang", "Li", "Garcia", "Kim", "Khan", "Singh", "Maria", "Hassan"]
COMPANY = ["Holdings", "Trading", "Logistics", "Consulting", "Imports", "Capital", "Partners", "Group", "Supply", "Ventures"]


def _word(rng, pre, suf, n=None):
    return "".join(rng.choice(pre) for _ in range(n or rng.choice((1, 2)))).capitalize() + rng.choice(suf)


def person_name(rng: random.Random, region: str, common_p: float = 0.10) -> tuple[str, str]:
    pre, suf = _INV.get(region, _INV["Europe & Central Asia"])
    first = rng.choice(COMMON) if rng.random() < common_p else _word(rng, pre, suf)
    last = rng.choice(COMMON) if rng.random() < common_p / 2 else _word(rng, pre, suf)
    return first, last


def company_name(rng: random.Random, region: str) -> str:
    pre, suf = _INV.get(region, _INV["Europe & Central Asia"])
    return f"{_word(rng, pre, suf)} {rng.choice(COMPANY)}"
