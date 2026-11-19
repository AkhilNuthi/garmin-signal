# Expedition distances and facts (v2.2, grade B)

**Code:** [`journey.py`](../../backend/app/services/journey.py), [`geo.py`](../../backend/app/services/geo.py), [`globeMath.js`](../../frontend/src/pages/expedition/globeMath.js) · **Tests:** `test_domain.py`, `test_geo.py`, `globeMath.test.js`

## Distance walked

For each day, distance comes from one of three sources, in this order:
1. Garmin's measured step distance.
2. Steps × your **median measured stride**. The stride is the median of distance ÷ steps over days that have both, and needs at least 7 days.
3. Steps × 0.75 m, a typical adult walking step length, or the stride you set in Settings.

The share of days estimated rather than measured is shown as coverage.

## Home milestones

When you set a home city, Signal asks OpenStreetMap Nominatim **once** for three boundaries: city, state and country.
- Each perimeter is the sum of the polygon's exterior-ring lengths (islands included, holes excluded), measured along great circles on a sphere with the IUGG mean radius of 6,371,008.8 m.
- The milestones are ordered by distance: around your city, state and country, then around the Earth.

**Resolution matters (coastline paradox).** The measured length of a boundary grows as the map gets more detailed (Richardson 1961; Mandelbrot 1967), so each level is measured at a fixed Nominatim simplification threshold:

| Level | Threshold | Approximate tolerance | Bengaluru example |
|---|---|---|---|
| City | 0.0005° | ~50 m | Bengaluru (BBMP) 153 km |
| State | 0.001° | ~100 m | Karnataka 4,588 km (4,323 km at 0.005°) |
| Country | 0.005° | ~500 m | India 20,554 km (19,895 km at 0.01°) |

Expect differences of around 5% from published figures that use another resolution. India's polygon is OpenStreetMap's, which includes coastline and islands.

**Privacy.** Only the typed place name leaves the machine, in three requests at most one per second, with a generic User-Agent, as the Nominatim usage policy asks. The boundaries are stored locally in the `home_location` table.

## Landmarks from home

"As far as…" uses real cities from Natural Earth's 1:10m populated places (public domain).

- **Distances** are great-circle ("as the crow flies") from home, so they are exact rather than approximate road distances.
- **Bands.** Distances are grouped into bands that grow ×1.3, and at most one city is shown per band.
- **Who wins a band.** The city that is most prominent on the map, by Natural Earth's cartographic `scalerank` (0 is the most prominent), then the most populous.
- **Who is eligible.** Beyond 400 km only well-known cities qualify (scalerank ≤ 3). Within 400 km, regional centres qualify too (≤ 4), so early progress has nearby goals.

For Bengaluru that gives Mysuru, Salem, Coimbatore, Chennai, Madurai, Hyderabad, Colombo, Mumbai, Surat, Kolkata, New Delhi, Bangkok and so on. Without a home, the generic landmark list is used.

## Home-city suggestions

The Settings field suggests places offline from GeoNames `cities15000` (CC BY 4.0): every Indian town of 15,000+ people and every other city of 100,000+, with state and country. The chosen label, for example "Mangaluru, Karnataka, India", is what gets sent to Nominatim, which makes the lookup unambiguous. Both lists are rebuilt with `backend/scripts/build_geodata.py`.

## Globe

- **Route.** The walk is drawn as a great circle leaving home on an initial bearing of 90° (east). A great circle is the only path whose full length equals the Earth's circumference, so the line drawn is geometrically honest. The walker sits at `lap_progress × 360°` of arc along it.
- **Far side.** It is clipped at the horizon (orthographic projection, clip angle 90°). The camera rests on the walker, so the walker is always visible; you can drag to see the trail behind.
- **Night side.** Shading is centred on the antipode of the approximate subsolar point: declination from the day of year, longitude from UTC time, with the equation of time ignored, so it can be up to about 4° off. It is decorative.

## Constants

| Constant | Value | Source |
|---|---|---|
| Earth's circumference | 40,075,017 m | WGS 84 equatorial: 2π × 6,378,137 m (NIMA TR8350.2) |
| Everest | 8,848.86 m | 2020 joint China–Nepal survey |
| Floor height | 3 m | Garmin's floor definition (about 10 ft of barometric climb) |
| "Around the world" step milestone | 50M steps | A game milestone: 50M × 0.8 m ≈ 40,000 km. Laps are measured in distance. |

## Science facts

"Days at 8,000+ steps" uses the lower end of the plateau found in the Paluch et al. (2022) meta-analysis of 15 cohorts: for adults under 60, the reduction in all-cause mortality levels off around 8,000–10,000 steps a day; for adults 60 and over, around 6,000–8,000. This describes populations and is not a personal prediction.
