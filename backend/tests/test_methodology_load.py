"""Golden values for training load and load balance (docs/methodology/training-load.md, load-balance.md)."""
import math
from datetime import timedelta

import pytest

from app.services import training
from tests.conftest import FROZEN_TODAY as TODAY


def act(day_offset, load=None, hr=150, seconds=3600, zones=True, max_hr=None, sport="Run"):
    return {"activity_id": f"a{day_offset}{sport}", "start_date": (TODAY - timedelta(days=day_offset)).isoformat(),
            "sport": sport, "name": "x", "duration_seconds": seconds, "average_hr": hr, "max_hr": max_hr, "training_load": load,
            **{f"hr_zone_{n}_s": (60.0 * n if zones else 0) for n in range(1, 6)}}


def constant(days, load):
    return [act(i, load=load) for i in range(days)]


# --- TRIMP ------------------------------------------------------------------------------------

def test_edwards_trimp_weights_zone_minutes_by_zone_number():
    # 1, 2, 3, 4, 5 minutes in zones 1–5 → 1·1 + 2·2 + 3·3 + 4·4 + 5·5 = 55 (Edwards 1993)
    assert training.edwards_trimp(act(0)) == pytest.approx(55)


def test_banister_trimp_matches_the_published_formula():
    # 60 min at half the heart-rate reserve: 60 × 0.5 × 0.64·e^(1.92·0.5) (Banister 1991)
    a = act(0, hr=125, zones=False)
    assert training.banister_trimp(a, rest_hr=50, max_hr=200) == pytest.approx(60 * 0.5 * 0.64 * math.exp(0.96))


def test_banister_uses_real_resting_and_max_hr_not_a_constant():
    activities = [act(i, max_hr=190, zones=False) for i in range(5)]
    daily = [{"metric_date": (TODAY - timedelta(days=i)).isoformat(), "resting_hr": 48} for i in range(30)]
    model = training.load_model(activities, daily)
    assert model.rest_hr == 48 and model.max_hr == 190


def test_trimp_is_calibrated_onto_garmin_scale_per_estimator():
    calibrating = [act(i, load=110) for i in range(5)]  # Edwards 55 → factor 2
    model = training.load_model(calibrating)
    assert model.factor("edwards") == pytest.approx(2.0)
    load, source = training.activity_load(act(9), model)
    assert source == "estimated" and load == pytest.approx(110)
    assert training.activity_load(act(9, load=77), model) == (77.0, "garmin")


def test_activity_without_hr_has_no_load():
    assert training.activity_load(act(0, hr=None, zones=False), training.LoadModel()) == (0.0, "none")


# --- EWMA ACWR ---------------------------------------------------------------------------------

def test_ewma_acwr_is_one_under_constant_load():
    series = training.load_series(constant(200, 100), TODAY - timedelta(days=6), TODAY, training.LoadModel())
    assert series["acwr"]["ratio"] == pytest.approx(1.0, abs=0.01)
    assert series["acwr"]["acute"] == pytest.approx(700, abs=1) and series["acwr"]["chronic"] == pytest.approx(700, abs=1)


def test_ewma_acwr_after_a_three_day_spike_matches_hand_computation():
    # Williams et al. 2017: λa = 2/8, λc = 2/29. From a steady 100/day, three days at 300:
    # acute = 100 + 200·(1 − 0.75³) = 215.6, chronic = 100 + 200·(1 − (27/29)³) = 138.6 → 1.556
    acts = [act(i, load=100) for i in range(3, 200)] + [act(i, load=300) for i in range(3)]
    series = training.load_series(acts, TODAY - timedelta(days=6), TODAY, training.LoadModel())
    expected = (100 + 200 * (1 - 0.75 ** 3)) / (100 + 200 * (1 - (27 / 29) ** 3))
    assert series["acwr"]["ratio"] == pytest.approx(expected, abs=0.01)
    assert series["acwr"]["band"] == "spike"


def test_acwr_needs_28_days_of_history():
    series = training.load_series(constant(10, 50), TODAY - timedelta(days=6), TODAY, training.LoadModel())
    assert series["acwr"]["available"] is False and series["acwr"]["ratio"] is None


# --- Banister fitness / fatigue ----------------------------------------------------------------

def test_fitness_and_fatigue_converge_to_steady_load_and_form_to_zero():
    series = training.load_series(constant(600, 80), TODAY, TODAY, training.LoadModel())
    assert series["form"]["fitness"] == pytest.approx(80, abs=0.5)
    assert series["form"]["fatigue"] == pytest.approx(80, abs=0.5)
    assert series["form"]["form"] == pytest.approx(0, abs=0.5)


def test_fatigue_reacts_faster_than_fitness_so_a_hard_block_makes_form_negative():
    acts = [act(i, load=50) for i in range(14, 300)] + [act(i, load=150) for i in range(14)]
    form = training.load_series(acts, TODAY, TODAY, training.LoadModel())["form"]
    assert form["fatigue"] > form["fitness"] and form["form"] < 0


def test_load_payload_cites_its_method():
    series = training.load_series(constant(30, 50), TODAY, TODAY, training.LoadModel())
    assert series["methodology"]["id"] == "load_balance" and series["methodology"]["refs"]
