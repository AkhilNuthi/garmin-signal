# Weather context (heat adjustment v1.0 and heat sensitivity v1.0, grade H)

**Code:** [`weather.py`](../../backend/app/services/weather.py) · **Tests:** `test_weather.py`

## Where the weather comes from

- **Source:** [Open-Meteo](https://open-meteo.com/). Hourly temperature, dew point, relative humidity and apparent temperature. Free, no key, CC BY 4.0.
- **Location:** your **home city** from the Expedition settings, rounded to 2 decimals (about 1 km). Activity GPS is never sent anywhere or stored.
- **Opt-in:** nothing is fetched until you switch on *Weather context* in Settings and have set a home city.
- **Freshness:** the archive API trails today by about 5 days, so the most recent days come from Open-Meteo's forecast API.

A workout's conditions are the mean of the hours it covered, from its start hour to start + duration. Only outdoor sports get conditions (run, ride, walk, hike, football), and names containing *treadmill*, *indoor*, *virtual* or *trainer* are skipped. Home-city weather is a stand-in for where you actually trained; on a trip it will be wrong.

## Heat-adjusted pace (heuristic)

A widely used coaching chart adds the temperature and the dew point, both in °F, and maps the sum to an expected slowdown:

| T + Td (°F) | ≤100 | 110 | 120 | 130 | 140 | 150 | 160 | 170 | 180 |
|---|---|---|---|---|---|---|---|---|---|
| Slowdown | 0% | 0.5% | 1% | 2% | 3% | 4.5% | 6% | 8% | 10% |

Values in between are interpolated linearly. The adjusted pace is `pace / (1 + slowdown)`: the pace you would have run in cool conditions for the same effort.

The direction is well supported (Ely et al. 2007 found marathon times slow progressively with warmer conditions), but the exact numbers are coaching practice, not a validated model. That is why it is grade H.

## Personal heat sensitivity

- **Measure:** the *efficiency factor*, EF = speed (m/min) ÷ average heart rate, on outdoor runs of at least 20 minutes. Higher is better.
- **Model:** ordinary least squares, `EF = a + b · dew point (°C) + c · days since the first run`. The time term absorbs fitness changes over months, so a summer of base training isn't mistaken for heat.
- **Reported:** `100 · 5b / mean(EF)`, the % change in efficiency per +5 °C dew point, with a 95% interval from 1,000 bootstrap resamples (seeded, so it's reproducible).
- **Shown only when** there are at least 20 runs **and** the interval excludes zero. Otherwise Signal says there isn't enough evidence yet.

### Limits

- Average heart rate over a whole run mixes warm-up, hills and intervals. Steady easy runs give the cleanest signal.
- Dew point and season are tangled: if all your hot runs are also your hilly runs, the model can't tell them apart.
- **Demo athlete:** the synthetic weather is generated to track the demo's run efficiency, so it shows a clear effect. Your own data may not.
