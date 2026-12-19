#!/usr/bin/env python3
"""Convert Natural Earth 110m coastline GeoJSON (public domain, naturalearthdata.com) into the flat JSON the Unity client reads
(JsonUtility cannot parse nested coordinate arrays). Output: {"lines":[{"p":[lon,lat,lon,lat,...]}]}"""
import json, sys
from pathlib import Path
here = Path(__file__).parent
src = here / "ne_110m_coastline.geojson"
out = here.parent / "unity/FintwinGame/Assets/StreamingAssets/coastlines.json"
d = json.loads(src.read_text())
lines = []
for f in d["features"]:
    g = f["geometry"]
    parts = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
    for part in parts:
        lines.append({"p": [round(v, 3) for pt in part for v in pt[:2]]})
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps({"lines": lines}, separators=(",", ":")))
print(f"{len(lines)} lines, {sum(len(l['p'])//2 for l in lines)} points -> {out}")
