"""Provenance for every derived number Signal shows.

Each entry says how a metric is computed, which published work it rests on and how
strongly. The full write-up lives in ``docs/methodology/<doc>``; this registry is the
short form attached to API payloads as ``methodology`` so the UI can cite it.

Evidence grades:
  A  published, validated method used as published
  B  published method adapted to wearable data, or a vendor (Garmin/Firstbeat) value passed through
  H  Signal's own heuristic; its parts may be evidence-based but the combination is not validated
"""
from __future__ import annotations

from typing import Any

GRADES = {
    "A": "Published method",
    "B": "Published method, adapted",
    "H": "Signal heuristic",
}

METHODS: dict[str, dict[str, Any]] = {
    "readiness": {
        "version": "2.0", "grade": "H", "doc": "readiness.md",
        "summary": "HRV (7-day mean of ln rMSSD) and resting HR are compared with your own 60-day normal range "
                   "using the smallest worthwhile change (½ SD); sleep and Body Battery come from Garmin. "
                   "The weighting of the parts is Signal's own.",
        "refs": ["Plews et al. 2013, Sports Med 43:773", "Buchheit 2014, Front Physiol 5:73",
                 "Watson et al. 2015, Sleep 38:843"],
    },
    "training_load": {
        "version": "2.0", "grade": "B", "doc": "training-load.md",
        "summary": "Garmin (Firstbeat EPOC) load when the watch provides it; otherwise Edwards TRIMP from "
                   "time in heart-rate zones, or Banister TRIMP from average HR, scaled onto Garmin's load.",
        "refs": ["Edwards 1993, The Heart Rate Monitor Book", "Banister 1991, Physiological Testing of the High-Performance Athlete",
                 "Firstbeat Technologies, EPOC-based training load (white paper)"],
    },
    "load_balance": {
        "version": "2.0", "grade": "B", "doc": "load-balance.md",
        "summary": "Acute:chronic ratio from exponentially weighted 7- and 28-day loads, plus Banister "
                   "fitness (42-day), fatigue (7-day) and form. Ratio bands are debated; read as context, not risk.",
        "refs": ["Williams et al. 2017, Br J Sports Med 51:209", "Banister et al. 1975, Aust J Sports Med 7:57",
                 "Impellizzeri et al. 2020, Int J Sports Physiol Perform 15:907"],
    },
    "race_forecast": {
        "version": "2.0", "grade": "B", "doc": "race-forecast.md",
        "summary": "Riegel's power law T₂ = T₁·(D₂/D₁)^b with b = 1.06, or your own exponent once you log "
                   "races at two distances; cross-checked against the Daniels–Gilbert VO₂max equations.",
        "refs": ["Riegel 1981, American Scientist 69:285", "Daniels & Gilbert 1979, Oxygen Power",
                 "Vickers & Vertosick 2016, BMC Sports Sci Med Rehabil 8:26"],
    },
    "observations": {
        "version": "2.0", "grade": "B", "doc": "observations.md",
        "summary": "A week-over-week change is called meaningful only when it exceeds the smallest worthwhile "
                   "change: half your own day-to-day standard deviation over the prior 60 days.",
        "refs": ["Hopkins 2000, Sports Med 30:1", "Buchheit 2014, Front Physiol 5:73"],
    },
    "intensity_minutes": {
        "version": "1.0", "grade": "A", "doc": "intensity-minutes.md",
        "summary": "Moderate minutes + 2 × vigorous minutes per week against a 150-minute goal, the WHO "
                   "equivalence for adults.",
        "refs": ["Bull et al. 2020, Br J Sports Med 54:1451 (WHO guidelines)"],
    },
    "expedition": {
        "version": "2.2", "grade": "B", "doc": "expedition.md",
        "summary": "Distance is Garmin's step distance, or steps × your median measured stride. The Earth is "
                   "the WGS84 equatorial circumference; Everest is the 2020 survey height. Home milestones are "
                   "OpenStreetMap boundary perimeters measured along great circles at a fixed map resolution.",
        "refs": ["NIMA TR8350.2 (WGS 84)", "Survey of India & Nepal 2020 (8,848.86 m)",
                 "Paluch et al. 2022, Lancet Public Health 7:e219",
                 "OpenStreetMap contributors (ODbL), via Nominatim", "Natural Earth populated places (public domain)", "GeoNames cities15000 (CC BY 4.0)"],
    },
    "heat_adjustment": {
        "version": "1.0", "grade": "H", "doc": "weather.md",
        "summary": "Hourly temperature and dew point at your home city (Open-Meteo) averaged over the workout's hours. "
                   "The expected slowdown comes from the temperature + dew point (°F) coaching chart: 0% at a sum of 100 "
                   "rising to about 10% at 180, interpolated linearly. A rule of thumb, not a validated model.",
        "refs": ["Ely et al. 2007, Med Sci Sports Exerc 39:487", "Open-Meteo historical weather API (CC BY 4.0)",
                 "Temperature + dew point pace chart (coaching practice)"],
    },
    "explorer": {
        "version": "1.0", "grade": "B", "doc": "explorer.md",
        "summary": "Your GPS tracks (cleaned of spikes, simplified to 5 m) are traced through Web Mercator zoom-14 "
                   "map tiles with an exact grid traversal, so fast or diagonal stretches skip no tile. Max square is "
                   "the largest fully visited N×N block; the cluster is the largest connected group of tiles whose four "
                   "neighbours are all visited. The milestone ETA extrapolates your last 8 weeks' pace.",
        "refs": ["OpenStreetMap slippy-map tilenames (Web Mercator, EPSG:3857)",
                 "Amanatides & Woo 1987, Eurographics '87:3 (grid traversal)",
                 "Douglas & Peucker 1973, Cartographica 10:112"],
    },
    "heat_sensitivity": {
        "version": "1.0", "grade": "H", "doc": "weather.md",
        "summary": "Your efficiency factor (metres per minute per heartbeat) on outdoor runs is regressed on dew point, "
                   "with a time trend for fitness. The effect per +5 °C dew point is shown with a 95% bootstrap interval, "
                   "and only when 20+ runs give an interval that excludes zero.",
        "refs": ["Allen & Coggan, Training and Racing with a Power Meter (efficiency factor)", "Ely et al. 2007, Med Sci Sports Exerc 39:487",
                 "Efron & Tibshirani 1993, An Introduction to the Bootstrap"],
    },
}


def method(key: str) -> dict[str, Any]:
    """The ``methodology`` block for one metric, ready to embed in an API payload."""
    entry = METHODS[key]
    return {"id": key, "version": entry["version"], "grade": entry["grade"], "grade_label": GRADES[entry["grade"]],
            "summary": entry["summary"], "refs": list(entry["refs"]), "doc": f"docs/methodology/{entry['doc']}"}
