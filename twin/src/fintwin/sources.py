"""Open-data enrichment: pull public statistics into versioned snapshots with provenance.

Sources (all public, no key): World Bank Open Data API (CC BY 4.0) for country structure, and the US
Treasury OFAC SDN list (US government work, public domain) for sanctions exposure. `refresh()` is the
"keep enriching" hook: re-run it (CLI `fintwin refresh`, or the scheduled job) and the twin recalibrates.
Snapshots are committed so the twin builds offline and reproducibly; each carries source, URL, fetch date.
"""
from __future__ import annotations

import csv
import io
import json
import re
import urllib.request
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

SNAP = Path(__file__).resolve().parents[2] / "data" / "snapshots"
if not SNAP.exists():                                   # installed wheel
    SNAP = Path(__file__).resolve().parent / "snapshots"

WB = "https://api.worldbank.org/v2"
INDICATORS = {
    "gdp_pc": "NY.GDP.PCAP.CD", "pop": "SP.POP.TOTL", "gini": "SI.POV.GINI",
    "findex": "FX.OWN.TOTL.ZS", "internet": "IT.NET.USER.ZS", "remit_gdp": "BX.TRF.PWKR.DT.GD.ZS",
    "trade_gdp": "NE.TRD.GNFS.ZS", "credit_gdp": "FS.AST.PRVT.GD.ZS",
}
OFAC = "https://www.treasury.gov/ofac/downloads/"
# OFAC address-file country names that differ from World Bank names
ALIAS = {"russia": "russian federation", "iran": "iran, islamic rep.", "syria": "syrian arab republic",
         "burma": "myanmar", "korea, north": "korea, dem. people's rep.", "korea, south": "korea, rep.",
         "venezuela": "venezuela, rb", "egypt": "egypt, arab rep.", "yemen": "yemen, rep.",
         "hong kong": "hong kong sar, china", "macau": "macao sar, china", "laos": "lao pdr",
         "cuba": "cuba", "turkey": "turkiye", "gambia, the": "gambia, the", "bahamas, the": "bahamas, the",
         "congo, democratic republic of the": "congo, dem. rep.", "congo, republic of the": "congo, rep.",
         "kyrgyzstan": "kyrgyz republic", "slovakia": "slovak republic", "cote d'ivoire": "cote d'ivoire",
         "czech republic": "czechia", "united states": "united states", "united kingdom": "united kingdom",
         "uae": "united arab emirates", "palestinian": "west bank and gaza", "west bank": "west bank and gaza"}


def _get(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "fintwin-open-data/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _wb_json(path: str):
    return json.loads(_get(f"{WB}/{path}"))[1]


def fetch_worldbank() -> dict:
    countries = {}
    for c in _wb_json("country?format=json&per_page=400"):
        if c["region"]["id"] == "NA":                    # aggregates
            continue
        try:
            lat, lon = float(c["latitude"]), float(c["longitude"])
        except (TypeError, ValueError):
            continue
        countries[c["id"]] = {"iso3": c["id"], "iso2": c["iso2Code"], "name": c["name"],
                              "region": c["region"]["value"], "income": c["incomeLevel"]["value"],
                              "lat": lat, "lon": lon}
    meta = {}
    for key, code in INDICATORS.items():
        rows = _wb_json(f"country/all/indicator/{code}?format=json&mrnev=1&per_page=400")
        meta[key] = {"code": code, "n": 0}
        for r in rows:
            if r["countryiso3code"] in countries and r["value"] is not None:
                countries[r["countryiso3code"]][key] = r["value"]
                countries[r["countryiso3code"]].setdefault("_years", {})[key] = r["date"]
                meta[key]["n"] += 1
    keep = {k: v for k, v in countries.items() if "pop" in v and "gdp_pc" in v}
    return {"source": "World Bank Open Data (CC BY 4.0)", "url": WB, "fetched": date.today().isoformat(),
            "indicators": meta, "countries": keep}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower().strip())


def _program(prog: str) -> str:
    return prog.split("]")[0].strip("[ ")


def fetch_ofac(wb: dict) -> dict:
    """Aggregates only (counts by country, type and program). Individual names are deliberately NOT stored:
    they are personal data of real people, and the twin's watchlist is synthetic (docs/GOVERNANCE.md)."""
    sdn = list(csv.reader(io.StringIO(_get(OFAC + "sdn.csv", 120).decode("latin-1"))))
    add = list(csv.reader(io.StringIO(_get(OFAC + "add.csv", 120).decode("latin-1"))))
    by_name = {_norm(c["name"]): k for k, c in wb["countries"].items()}
    by_name.update({a: by_name[b] for a, b in ALIAS.items() if b in by_name})
    ent_country: dict[str, str] = {}
    unmatched: Counter = Counter()
    for r in add:
        if len(r) >= 5:
            iso = by_name.get(_norm(r[4]))
            if iso:
                ent_country.setdefault(r[0], iso)
            elif r[4].strip() and r[4].strip() != "-0-":
                unmatched[r[4].strip()] += 1
    per_country: Counter = Counter()
    programs: Counter = Counter()
    types: Counter = Counter()
    prog_by_country: dict[str, Counter] = defaultdict(Counter)
    for r in sdn:
        if len(r) < 4:
            continue
        ent, typ, prog = r[0], r[2].strip(), _program(r[3].strip())
        t = {"-0-": "entity", "individual": "individual", "vessel": "vessel", "aircraft": "aircraft"}.get(typ.lower(), "entity")
        types[t] += 1
        programs[prog] += 1
        iso = ent_country.get(ent)
        if iso:
            per_country[iso] += 1
            prog_by_country[iso][prog] += 1
    return {"source": "US Treasury OFAC SDN list (US government publication; aggregates only)", "url": OFAC + "sdn.csv",
            "fetched": date.today().isoformat(), "total_entries": len(sdn), "by_type": dict(types),
            "top_programs": dict(programs.most_common(25)), "entries_by_country": dict(per_country),
            "top_program_by_country": {k: v.most_common(1)[0][0] for k, v in prog_by_country.items()},
            "unmatched_country_names": dict(unmatched.most_common(10))}


def refresh(offline_ok: bool = False) -> dict:
    SNAP.mkdir(parents=True, exist_ok=True)
    wb = fetch_worldbank()
    (SNAP / "worldbank.json").write_text(json.dumps(wb, indent=0, sort_keys=True))
    of = fetch_ofac(wb)
    (SNAP / "ofac.json").write_text(json.dumps(of, indent=0, sort_keys=True))
    return {"countries": len(wb["countries"]), "ofac_countries": len(of["entries_by_country"]),
            "programs": len(of["top_programs"])}


def load_snapshots() -> tuple[dict, dict]:
    return (json.loads((SNAP / "worldbank.json").read_text()), json.loads((SNAP / "ofac.json").read_text()))


if __name__ == "__main__":
    print(refresh())
