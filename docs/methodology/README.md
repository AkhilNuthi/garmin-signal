# Methodology

Every number Signal derives, as opposed to the ones it passes through from Garmin, is documented here. Each page covers the formula, the inputs, the published sources, the assumptions and the known limitations, and names the tests that pin the behaviour.

## Principles

1. **Personal baselines over population norms.** Wherever the literature supports it, a value is compared with *your own* recent history, not a population average.
2. **Say how strong the evidence is.** Every metric carries an evidence grade, shown in the UI's *Method* chip:

   | Grade | Meaning |
   |---|---|
   | **A** | A published method, used the way it was published and validated. |
   | **B** | A published method adapted to wrist-wearable data, or a Garmin/Firstbeat value passed through. |
   | **H** | Signal's own heuristic. Its parts may be evidence-based, but the combination has not been validated against an outcome. |

3. **Describe, don't diagnose.** Signal reports observed changes and estimates. It never claims a cause, and nothing here is medical advice.
4. **No silent changes.** A formula change bumps the metric's version in [`methods.py`](../../backend/app/services/methods.py), updates the page here and gets a CHANGELOG entry.
5. **Golden tests.** Where a source publishes worked examples or tables, the tests reproduce them, in `backend/tests/test_methodology_*.py`.

## Metrics

| Metric | Page | Grade | Version |
|---|---|---|---|
| Readiness | [readiness.md](readiness.md) | H | 2.0 |
| Training load (fallback) | [training-load.md](training-load.md) | B | 2.0 |
| Load balance: ACWR, fitness, fatigue and form | [load-balance.md](load-balance.md) | B | 2.0 |
| 10K forecast | [race-forecast.md](race-forecast.md) | B | 2.0 |
| Week-over-week observations | [observations.md](observations.md) | B | 2.0 |
| Intensity minutes | [intensity-minutes.md](intensity-minutes.md) | A | 1.0 |
| Expedition distances, home milestones and facts | [expedition.md](expedition.md) | B | 2.2 |
| Explorer tiles, max square and cluster | [explorer.md](explorer.md) | B | 1.0 |

## Passed through from Garmin, not recomputed

Signal displays these as Garmin reports them. Their algorithms are proprietary, mostly Firstbeat Analytics:
- sleep score and sleep stages
- HRV status and balanced range
- Body Battery
- stress
- VO₂max
- training effect
- Garmin training load
- Garmin race predictions

Where Signal uses them as inputs, the relevant page says so.

## References

Full citations are in [references.bib](references.bib).
