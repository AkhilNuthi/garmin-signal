import pytest

from app.agent import stats
from app.agent.tools import run_tool


@pytest.mark.parametrize(("t", "df", "p"), [(2.0, 10, 0.07339), (1.0, 1, 0.5), (3.0, 30, 0.005366), (0.0, 5, 1.0)])
def test_t_two_sided_p_matches_tables(t, df, p):
    assert stats.t_two_sided_p(t, df) == pytest.approx(p, abs=1e-4)


@pytest.mark.parametrize(("df", "crit"), [(10, 2.2281), (30, 2.0423), (1, 12.706)])
def test_t_critical_matches_tables(df, crit):
    assert stats.t_critical(df) == pytest.approx(crit, abs=1e-3)


def test_pearson_test_known_values():
    out = stats.pearson_test(0.5, 30)  # t = 3.055, df 28
    assert out["p_value"] == pytest.approx(0.00487, abs=1e-4)
    assert out["ci95_low"] == pytest.approx(0.170, abs=2e-3)
    assert out["ci95_high"] == pytest.approx(0.729, abs=2e-3)
    assert stats.pearson_test(0.9, 3)["p_value"] is None


def test_welch_test_known_values():
    a, b = [19.0, 22, 16, 29, 24], [20.0, 11, 17, 12]
    out = stats.welch_test(a, b)
    assert out["diff"] == pytest.approx(7.0)
    assert out["p_value"] == pytest.approx(0.0568, abs=0.001)  # Welch t = 2.283, df = 6.93
    assert out["ci95_low"] == pytest.approx(-0.27, abs=0.05)
    assert out["ci95_high"] == pytest.approx(14.27, abs=0.05)
    assert out["hedges_g"] > 1
    assert stats.welch_test([1.0], [2.0, 3.0]) is None


def test_labels():
    assert stats.evidence_label(0.001) == "clear"
    assert stats.evidence_label(0.5).startswith("none")
    assert stats.effect_label(-0.6) == "medium"


def test_correlate_and_tag_effect_report_inference(frozen_today):
    corr = run_tool("correlate", {"start": "2026-08-01", "end": "2026-11-16", "x": "training_load", "y": "hrv_ms", "lag_days": 1}, "demo")
    assert 0 <= corr["p_value"] <= 1 and corr["r_ci95"][0] <= corr["r"] <= corr["r_ci95"][1]
    assert "evidence" in corr and "95% CI" in corr["summary"]
    tag = run_tool("tag_effect", {"tag": "tired", "metric": "hrv_ms"}, "demo")
    if tag["after_tag"]["n"] >= 2:
        assert tag["diff_ci95"][0] <= tag["diff"] <= tag["diff_ci95"][1]
        assert tag["effect_size"] in {"negligible", "small", "medium", "large"}
