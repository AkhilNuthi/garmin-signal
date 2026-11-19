# Readiness (v2.0, grade H)

**Code:** [`recovery.py`](../../backend/app/services/recovery.py) `readiness()` · **Tests:** `test_methodology_readiness.py`, `test_domain.py`

## Definition

Readiness is a 0–100 summary of how recovered the body looks this morning, relative to your own normal. It is **not** Garmin Training Readiness, which the Personal API does not expose.

## Components

| Component | Score input | Normal range | Source |
|---|---|---|---|
| HRV (weight 35%) | 7-day rolling mean of ln(rMSSD), needing at least 3 nights | Mean ± ½ SD of daily ln(rMSSD) over the 60 days *before* the 7-day window, needing at least 14 values | Plews 2012, 2013; Kiviniemi 2007; Buchheit 2014 |
| Resting HR (20%) | Today's resting HR | Mean + ½ SD of the prior 60 days, needing at least 14 values | Buchheit 2014 |
| Sleep score (20%) | Garmin sleep score, passed through | — | Garmin / Firstbeat |
| Sleep duration (10%) | Hours slept ÷ target | Target is Garmin's sleep need, or else 7 h | Watson 2015 (AASM/SRS) |
| Body Battery peak (15%) | Garmin value, passed through | — | Garmin / Firstbeat |

### Why ln(rMSSD) and a 7-day mean

- **ln(rMSSD).** Garmin's nightly HRV is an rMSSD average. rMSSD is right-skewed, so it is log-transformed before averaging (Plews 2012).
- **7-day mean.** Single-night values are noisy, with a day-to-day CV around 10%. Plews et al. (2013) showed that the 7-day rolling mean tracks fitness and fatigue better than isolated readings. At least three nights a week are needed for a valid weekly mean (Plews 2014).

### Why ½ SD

The **smallest worthwhile change** for within-athlete monitoring is commonly taken as 0.5 × the athlete's own SD, or CV, of the measure (Hopkins 2000; Buchheit 2014). Values inside mean ± SWC are treated as "normal".

## Scoring

Each component is mapped linearly onto 20–100. This mapping is the heuristic part.

| Component | Full marks (100) | Floor (20) |
|---|---|---|
| HRV, z in SD units | z ≥ −0.5 | z ≤ −2 |
| Resting HR | z ≤ +0.5 | z ≥ +2 |
| Sleep duration (hours ÷ target) | ≥ 1.0 | ≤ 0.7 |
| Sleep score, Body Battery | Used directly, clamped to 20–100 | |

- **HRV fallback.** Before 14 baseline values exist, HRV is scored against Garmin's balanced range instead: 7-day value ÷ lower bound, with 0.85 → 20 and 1.0 → 100.
- **Composite.** The score is the weighted mean of the available components, and at least 2 are required. Missing components are dropped and the remaining weights renormalised.
- **Labels:**

  | Score | Label |
  |---|---|
  | ≥ 75 | Ready |
  | ≥ 55 | Steady |
  | below 55 | Go easy |

## Assumptions

- Garmin's overnight HRV (`hrv_ms`) is an rMSSD-based measure.
- A day's own data is never part of its baseline, so no leakage.
- An *above*-normal HRV scores 100. Very high HRV can occasionally mean parasympathetic saturation (Plews 2012), but that is not modelled.

## Limitations

- **Grade H.** The weights (35/20/20/10/15) and the scoring ramps have not been validated against any performance or injury outcome. They express a reasonable prior and are fully exposed in the UI.
- Garmin's sleep score and Body Battery are proprietary. Their validity is Firstbeat's, not ours.
- Illness, alcohol, heat and altitude all move HRV and resting HR. Readiness cannot tell them apart.
- Not medical advice.

## Changes from v1

| | v1 | v2 |
|---|---|---|
| HRV | Raw ratio against the Garmin band midpoint or a 30-day median | ln-transformed 7-day mean against a 60-day ± SWC band |
| Resting HR | Fixed 0–7 bpm ramp | Personal SD |
| Sleep duration | Not used | Added |
