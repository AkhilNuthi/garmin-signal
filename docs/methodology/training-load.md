# Training load (v2.0, grade B)

**Code:** [`training.py`](../../backend/app/services/training.py) `load_model()`, `activity_load()` · **Tests:** `test_methodology_load.py`

## Primary source: Garmin

When an activity carries Garmin's `activityTrainingLoad`, that value is used unchanged. Garmin's load is Firstbeat's EPOC estimate: the excess post-exercise oxygen consumption, modelled from heart rate. That is grade B; the model is proprietary.

## Fallback: TRIMP

When Garmin gives no load, a training impulse (TRIMP) is estimated. The first method that has the data it needs is used.

### 1. Edwards TRIMP (Edwards 1993)

```
TRIMP = Σᵢ minutesᵢ × i      for heart-rate zones i = 1…5
```

Garmin's default zones are 50–60–70–80–90–100% of HRmax, the same bands Edwards defined. If you've customised your zones, this is an adaptation.

### 2. Banister TRIMP (Banister 1991; Morton et al. 1990)

```
ΔHR   = (HRavg − HRrest) / (HRmax − HRrest)
TRIMP = duration_min × ΔHR × 0.64 · e^(1.92 · ΔHR)
```

| Input | Where it comes from |
|---|---|
| HRrest | Median of your last 60 daily resting HR values. v1 hard-coded 60 bpm. |
| HRmax | Highest HR recorded across at least 5 activities. |

Without both, the Banister estimate is skipped.

## Calibration onto Garmin's scale

TRIMP and EPOC load use different units. For each estimator, the median ratio of `Garmin load ÷ TRIMP` over activities that have both, needing at least 5, scales the estimate. Without enough pairs, the factor is 1.

## Assumptions

- The Banister weighting uses the published *male* coefficients (0.64, 1.92). The female form (0.86, 1.67) gives about 10–15% lower values at moderate intensity. Signal does not yet ask for sex.
- The observed HRmax is a lower bound on the true HRmax, which slightly overstates ΔHR.

## Limitations

- HR-based load misses the neuromuscular load of sprint-heavy sports like football and badminton.
- Wrist optical HR lags at the start of intervals.
