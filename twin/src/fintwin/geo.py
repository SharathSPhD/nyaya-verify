"""Jurisdictions: country structure from World Bank, sanctions exposure from OFAC; a derived exposure index."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import NormalDist, median

R_EARTH_KM = 6371.0


def haversine(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * R_EARTH_KM * math.asin(math.sqrt(a))


def gini_to_sigma(gini_pct: float) -> float:
    """Lognormal income: Gini = 2*Phi(sigma/sqrt2) - 1  =>  sigma = sqrt2 * Phi^-1((G+1)/2)."""
    g = min(max(gini_pct / 100.0, 0.2), 0.7)
    return math.sqrt(2) * NormalDist().inv_cdf((g + 1) / 2)


@dataclass
class Jurisdiction:
    iso2: str
    iso3: str
    name: str
    region: str
    income_group: str
    lat: float
    lon: float
    gdp_pc: float
    pop: float
    gini: float
    findex: float            # % adults with an account (financial inclusion)
    internet: float
    remit_gdp: float
    trade_gdp: float
    credit_gdp: float
    sanction_entries: int
    exposure: float = 0.0
    tier: str = "A"
    hub: bool = False
    banks: list = field(default_factory=list)

    @property
    def median_monthly_income(self) -> float:
        return max(150.0, self.gdp_pc * 0.55 / 12.0)

    def public(self) -> dict:
        d = {k: getattr(self, k) for k in ("iso2", "iso3", "name", "region", "income_group", "lat", "lon",
                                           "gdp_pc", "pop", "gini", "findex", "internet", "remit_gdp",
                                           "trade_gdp", "sanction_entries", "exposure", "tier", "hub")}
        return d


def build_jurisdictions(wb: dict, ofac: dict) -> dict[str, Jurisdiction]:
    cs = wb["countries"]
    meds = {k: median([c[k] for c in cs.values() if k in c]) for k in ("gini", "findex", "internet", "remit_gdp",
                                                                      "trade_gdp", "credit_gdp")}
    ent = ofac["entries_by_country"]
    js: dict[str, Jurisdiction] = {}
    for iso3, c in cs.items():
        js[c["iso2"]] = Jurisdiction(
            iso2=c["iso2"], iso3=iso3, name=c["name"], region=c["region"], income_group=c["income"],
            lat=c["lat"], lon=c["lon"], gdp_pc=float(c["gdp_pc"]), pop=float(c["pop"]),
            gini=float(c.get("gini", meds["gini"])), findex=float(c.get("findex", meds["findex"])),
            internet=float(c.get("internet", meds["internet"])), remit_gdp=float(c.get("remit_gdp", meds["remit_gdp"])),
            trade_gdp=float(c.get("trade_gdp", meds["trade_gdp"])), credit_gdp=float(c.get("credit_gdp", meds["credit_gdp"])),
            sanction_entries=int(ent.get(iso3, 0)))
    sraw = {k: math.log1p(j.sanction_entries / max(j.pop / 1e6, 0.05)) for k, j in js.items()}
    smax = max(sraw.values()) or 1.0
    for k, j in js.items():
        j.hub = j.trade_gdp >= 120 and j.gdp_pc >= 20000
        j.exposure = round(0.4 * sraw[k] / smax + 0.3 * (1 - min(j.findex, 100) / 100)
                           + 0.15 * (1 - min(j.internet, 100) / 100) + 0.15 * (1.0 if j.hub else 0.0), 4)
    ranked = sorted(js.values(), key=lambda j: -j.exposure)
    for i, j in enumerate(ranked):
        j.tier = "C" if i < 0.12 * len(ranked) else "B" if i < 0.40 * len(ranked) else "A"
    return js
