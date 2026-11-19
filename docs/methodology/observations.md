# Week-over-week observations (v2.0, grade B)

**Code:** [`observations.py`](../../backend/app/services/observations.py) · **Tests:** `test_methodology_observations.py`

## What it does

Compares the mean of the last 7 days with the 7 days before that, for these metrics:
- training time
- HRV
- sleep duration
- resting HR

## When a change counts

A change is reported as "up" or "down" only when it exceeds the **smallest worthwhile change**, SWC = 0.5 × your own SD (Hopkins 2000; Buchheit 2014):

| Metric | SD measured on | Default threshold if there's too little history |
|---|---|---|
| HRV, sleep, resting HR | Daily values over the 60 days before the comparison window, needing at least 14 | 1 ms / 0.15 h / 1 bpm |
| Training time | Weekly totals over the 8 weeks before the comparison window, needing at least 4 | 0.15 h |

When a default is in use, the payload says so (`personal_threshold: false`).

## Limitations

- These are descriptive comparisons. They never claim a cause.
- SWC is a convention for practical relevance, not a significance test.
