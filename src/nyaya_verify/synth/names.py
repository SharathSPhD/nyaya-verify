"""Name pools and variant generators for realistic screening worlds (REQ-S1).

Pools are synthetic and generic; they stand in for transliteration families seen in practice.
"""
from __future__ import annotations

import random

GIVEN = [
    ["Mohammed", "Muhammad", "Mohamed", "Mehmet", "Muhammed"],
    ["Yusuf", "Youssef", "Yousef", "Jusuf"],
    ["Aleksandr", "Alexander", "Oleksandr", "Aleksander"],
    ["Sergei", "Sergey", "Serhiy"],
    ["Ahmad", "Ahmed", "Ahmet"],
    ["Hussein", "Husayn", "Hüseyin", "Hussain"],
    ["Olga", "Olha"], ["Elena", "Yelena", "Olena"], ["Fatima", "Fatma", "Fatimah"],
    ["Ali"], ["Omar", "Umar", "Ömer"], ["Ivan", "Iwan"], ["Dmitri", "Dmitry", "Dmytro"],
    ["Karim", "Kerim", "Kareem"], ["Leila", "Leyla", "Layla"],
]
FAMILY = [
    ["Yilmaz", "Yılmaz"], ["Al-Rashid", "Alrashid", "El Rashid"], ["Petrov", "Petrow"],
    ["Kovalenko", "Kowalenko"], ["Haddad", "Hadad"], ["Qureshi", "Kureshi", "Qurashi"],
    ["Sokolov", "Sokolow"], ["Demir", "Demirr"], ["Nasser", "Nasir", "Naser"],
    ["Ivanova", "Iwanowa"], ["Khalil", "Halil"], ["Mansour", "Mansur"], ["Orlov", "Orlow"],
    ["Farouk", "Faruk", "Farouq"], ["Bakr", "Bakir"],
]
HONORIFICS = ["Dr.", "Mr.", "Sheikh", "Haji"]
COUNTRIES = ["TR", "SY", "RU", "UA", "IR", "AE", "GB", "DE", "EG", "PK"]


def base_name(rng: random.Random) -> tuple[int, int]:
    return rng.randrange(len(GIVEN)), rng.randrange(len(FAMILY))


def render(gi: int, fi: int, rng: random.Random, variant: bool) -> str:
    g = rng.choice(GIVEN[gi]) if variant else GIVEN[gi][0]
    f = rng.choice(FAMILY[fi]) if variant else FAMILY[fi][0]
    if variant and rng.random() < 0.3:
        return f"{f.upper()}, {g}"
    if variant and rng.random() < 0.2:
        return f"{rng.choice(HONORIFICS)} {g} {f}"
    return f"{g} {f}"


def typo(name: str, rng: random.Random) -> str:
    if len(name) < 4:
        return name
    i = rng.randrange(1, len(name) - 1)
    return name[:i] + name[i + 1] + name[i] + name[i + 2:]


def unrelated(gi: int, fi: int, rng: random.Random) -> str:
    g2 = rng.choice([i for i in range(len(GIVEN)) if i != gi])
    f2 = rng.choice([i for i in range(len(FAMILY)) if i != fi])
    return render(g2, f2, rng, variant=False)
