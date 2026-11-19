"""Build the bundled gazetteers in app/geodata/ from public sources.

places.json  landmark cities for "As far as…": Natural Earth 1:10m populated places (public domain),
             keeping cartographic rank (scalerank, 0 = most prominent) as a notability signal.
cities.json  home-city suggestions: GeoNames cities15000 (CC BY 4.0), every Indian town of 15,000+
             people and every other city of 100,000+, with state and country names.

Usage (each source in its own empty directory):
    curl -sSLO https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_10m_populated_places_simple.geojson
    curl -sSLO https://download.geonames.org/export/dump/cities15000.zip && unzip cities15000.zip
    curl -sSLO https://download.geonames.org/export/dump/admin1CodesASCII.txt
    curl -sSLO https://download.geonames.org/export/dump/countryInfo.txt
    python scripts/build_geodata.py <ne_10m.geojson> <cities15000.txt> <admin1CodesASCII.txt> <countryInfo.txt>
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "app" / "geodata"
LANDMARK_MAX_SCALERANK = 4
FULL_COVERAGE_COUNTRIES = {"IN"}
WORLD_MIN_POPULATION = 100_000


def landmarks(source: Path) -> None:
    rows = []
    for f in json.loads(source.read_text(encoding="utf-8"))["features"]:
        p = f["properties"]
        if p["scalerank"] <= LANDMARK_MAX_SCALERANK or p.get("adm0cap"):
            rows.append([p["name"], p["adm0name"], round(p["latitude"], 4), round(p["longitude"], 4),
                         int(p.get("pop_max") or 0), int(p["scalerank"])])
    rows.sort(key=lambda r: (r[5], -r[4]))
    _write("places.json", "Natural Earth 1:10m populated places v5.1.2 (public domain)",
           ["name", "country", "lat", "lon", "population", "scalerank"], rows)


def suggestions(cities: Path, admin1: Path, countries: Path) -> None:
    states = {}
    for line in admin1.read_text(encoding="utf-8").splitlines():
        code, name, *_ = line.split("\t")
        states[code] = name
    names = {}
    for line in countries.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            cols = line.split("\t")
            names[cols[0]] = cols[4]
    rows = []
    with cities.open(encoding="utf-8", newline="") as handle:
        for c in csv.reader(handle, delimiter="\t", quoting=csv.QUOTE_NONE):
            country, population = c[8], int(c[14] or 0)
            if country in FULL_COVERAGE_COUNTRIES or population >= WORLD_MIN_POPULATION:
                rows.append([c[1], states.get(f"{country}.{c[10]}", ""), names.get(country, country), population])
    rows.sort(key=lambda r: -r[3])
    _write("cities.json", "GeoNames cities15000 (CC BY 4.0, https://www.geonames.org)",
           ["name", "state", "country", "population"], rows)


def _write(name: str, source: str, fields: list[str], rows: list[list]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    payload = {"source": source, "fields": fields, "rows": rows}
    (OUT / name).write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {len(rows)} rows to {OUT / name}")


if __name__ == "__main__":
    ne, cities15000, admin1, country_info = map(Path, sys.argv[1:5])
    landmarks(ne)
    suggestions(cities15000, admin1, country_info)
