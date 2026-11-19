"""Build app/geodata/places.json from Natural Earth's populated places (public domain).

Usage:
    curl -sSL -o places.geojson \
      https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_50m_populated_places_simple.geojson
    python scripts/build_places.py places.geojson

Keeps cities with at least MIN_POPULATION people, plus national capitals, as compact
[name, country, lat, lon, population] rows.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

MIN_POPULATION = 300_000
OUT = Path(__file__).resolve().parents[1] / "app" / "geodata" / "places.json"


def main(source: str) -> None:
    features = json.loads(Path(source).read_text(encoding="utf-8"))["features"]
    rows = []
    for f in features:
        p = f["properties"]
        if (p.get("pop_max") or 0) >= MIN_POPULATION or p.get("adm0cap"):
            rows.append([p["name"], p["adm0name"], round(p["latitude"], 4), round(p["longitude"], 4), int(p.get("pop_max") or 0)])
    rows.sort(key=lambda r: -r[4])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {"source": "Natural Earth 1:50m populated places v5.1.2 (public domain)", "fields": ["name", "country", "lat", "lon", "population"],
               "places": rows}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {len(rows)} places to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
