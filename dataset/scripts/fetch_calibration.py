"""Refresh src/finsynth/data/countries.json from GeoNames countryInfo (CC BY 4.0). Usage: python scripts/fetch_calibration.py"""
import json, sys, urllib.request
from datetime import date
WANT = "DE FR NL SE CA AU JP CH BR IN MX TR ZA TH PL PA AE CY MT SC VG KY".split()
URL = "https://download.geonames.org/export/dump/countryInfo.txt"
rows = {}
for l in urllib.request.urlopen(URL).read().decode().splitlines():
    f = l.split("\t")
    if not l.startswith("#") and len(f) > 11:
        rows[f[0]] = dict(iso=f[0], name=f[4], population=int(f[7]), area_km2=float(f[6] or 0), currency=f[10], continent=f[8])
out = {"source": "GeoNames countryInfo.txt", "url": URL, "licence": "CC BY 4.0 (attribution: geonames.org)", "retrieved": str(date.today()),
       "use": "aggregate national statistics only; weights the country mix of synthetic customers. No record-level data.",
       "countries": {c: rows[c] for c in WANT}}
json.dump(out, sys.stdout if len(sys.argv) > 1 else open("src/finsynth/data/countries.json", "w"), indent=1, sort_keys=True)
