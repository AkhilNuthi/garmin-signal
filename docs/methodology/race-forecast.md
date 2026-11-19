# 10K forecast (v2.0, grade B)

**Code:** [`forecast.py`](../../backend/app/services/forecast.py) · **Tests:** `test_methodology_forecast.py`, `test_forecast.py`

## Distance scaling: Riegel (1981)

```
T₂ = T₁ · (D₂ / D₁)^b
```

| Exponent | When it's used |
|---|---|
| b = 1.06 | Riegel's value for endurance events lasting roughly 3.5 to 230 minutes. Worked example: 20:00 for 5K gives 41:42 for 10K. |
| Personal b | You have logged results at distances whose longest/shortest ratio is at least 1.5. b is the least-squares slope of ln T on ln D, clamped to 1.01–1.15. |

Recreational runners typically fade more than elites over longer distances, so their b is higher (Vickers & Vertosick 2016). That's the reason for the personal fit.

## Evidence

- **Race and time-trial results** from the last 730 days, at least 3 km. These are preferred.
- **Training runs** otherwise: the 5 fastest-projected runs of at least 3 km in the last 365 days, needing at least 5 runs. Training runs are rarely maximal, so confidence is always "Low".

The estimate is the median of the projections.

## Range

| Source | When | How |
|---|---|---|
| Backtest | 3 or more results | Leave-one-out: each result is predicted from the others, and the range is the worst relative error, clamped to 3–20%. |
| Heuristic | Otherwise | ½ the spread of the projections + 2% for results or + 4% for training runs, clamped to 6–20%. This is labelled as a heuristic in the payload (`band_source`). |

## Cross-check: Daniels & Gilbert (1979)

Garmin's VO₂max is converted to an equivalent 10K time. The race time t (minutes) is the value where the oxygen cost of the pace equals the sustainable share of VO₂max:

```
cost(v)  = −4.60 + 0.182258·v + 0.000104·v²          (v in m/min)
share(t) = 0.8 + 0.1894393·e^(−0.012778·t) + 0.2989558·e^(−0.1932605·t)
```

- Solved by bisection.
- It reproduces Daniels' published VDOT tables within 3 s; VDOT 50, for example, gives 19:57 for 5K and 41:21 for 10K.
- The UI shows whether this falls inside the forecast range.
- Garmin's VO₂max is a Firstbeat estimate, not a lab VDOT, so treat the comparison as a sanity check.

## Limitations

- Course, weather, pacing and taper are ignored.
- Personal exponents fitted on two results are fragile.
