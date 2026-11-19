# Expedition distances and facts (v2.0, grade B)

**Code:** [`journey.py`](../../backend/app/services/journey.py) · **Tests:** `test_domain.py`

## Distance walked

For each day, distance comes from one of three sources, in this order:
1. Garmin's measured step distance.
2. Steps × your **median measured stride**. The stride is the median of distance ÷ steps over days that have both, and needs at least 7 days.
3. Steps × 0.75 m, a typical adult walking step length, or the stride you set in Settings.

The share of days estimated rather than measured is shown as coverage.

## Constants

| Constant | Value | Source |
|---|---|---|
| Earth's circumference | 40,075,017 m | WGS 84 equatorial: 2π × 6,378,137 m (NIMA TR8350.2) |
| Everest | 8,848.86 m | 2020 joint China–Nepal survey |
| Floor height | 3 m | Garmin's floor definition (about 10 ft of barometric climb) |
| "Around the world" milestone | 50M steps | A game milestone: 50M × 0.8 m ≈ 40,000 km. Laps are measured in distance. |

## Science facts

"Days at 8,000+ steps" uses the lower end of the plateau found in the Paluch et al. (2022) meta-analysis of 15 cohorts: for adults under 60, the reduction in all-cause mortality levels off around 8,000–10,000 steps a day; for adults 60 and over, around 6,000–8,000. This describes populations and is not a personal prediction.

## Landmarks

Landmark distances are approximate road or great-circle figures and are marked `approx` in the data.
