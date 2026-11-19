# Load balance: ACWR, fitness, fatigue and form (v2.0, grade B)

**Code:** [`training.py`](../../backend/app/services/training.py) `load_series()` · **Tests:** `test_methodology_load.py`

## Acute:chronic workload ratio (EWMA)

Acute and chronic loads are exponentially weighted moving averages (Williams et al. 2017):

```
EWMAₜ = λ · loadₜ + (1 − λ) · EWMAₜ₋₁,     λ = 2 / (N + 1)
acute: N = 7      chronic: N = 28
ACWR = acute / chronic
```

- Both are shown as weekly equivalents (× 7).
- **Why EWMA rather than rolling sums.** Rolling averages weight a session 27 days ago the same as yesterday's, and they create a mathematical coupling between the two windows. EWMA decays older load and is more sensitive to recent spikes (Williams 2017; Murray et al. 2017).
- The ratio needs at least 28 days of activity history.

| Band | ACWR | Wording |
|---|---|---|
| low | < 0.8 | Below your usual |
| optimal | 0.8–1.3 | In your usual range |
| building | 1.3–1.5 | Building fast |
| spike | ≥ 1.5 | Spike |

The bands come from Gabbett (2016). The labels deliberately say nothing about injury risk; see Limitations.

## Fitness, fatigue and form (Banister impulse-response)

Banister et al. (1975) model performance as fitness minus fatigue, each an exponentially decaying response to training load:

```
fitnessₜ = fitnessₜ₋₁ · e^(−1/42) + loadₜ · (1 − e^(−1/42))
fatigueₜ = fatigueₜ₋₁ · e^(−1/7)  + loadₜ · (1 − e^(−1/7))
form     = fitness − fatigue     (yesterday's values, the Performance Manager convention)
```

- The 42- and 7-day time constants are the conventional population defaults. Fitting them per athlete is planned in the ML work (model 4).
- Both responses use unit gain (k₁ = k₂ = 1), as in the Performance Manager simplification. Banister's full model uses k₂ > k₁.

## Limitations

- **The ACWR–injury link is contested.** Impellizzeri et al. (2020) show conceptual problems with ratio metrics, including spurious correlation and arbitrary bands. Signal shows ACWR as *load relative to habit*, not as a risk score.
- The population time constants may not fit any one individual.
