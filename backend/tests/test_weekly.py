from datetime import date

from app import repository
from app.database import connection
from app.llm.base import Turn
from app.services import weekly
from app.services.datasource import DemoSource

WEEK = date(2026, 11, 9)


class ScriptedModel:
    name, model, privacy = "fake", "fake-1", "local"

    def __init__(self, *texts):
        self.texts, self.prompts = list(texts), []

    def complete(self, system, user):
        self.prompts.append(user)
        return Turn(text=self.texts.pop(0))


def demo_facts(frozen_today):
    return weekly.facts(DemoSource(frozen_today), WEEK)


def test_facts_cover_the_week_and_match_the_data(frozen_today):
    source = DemoSource(frozen_today)
    f = weekly.facts(source, WEEK)
    assert (f["week_start"], f["week_end"]) == ("2026-11-09", "2026-11-15")
    assert f["training"]["sessions"] == len(source.activities("2026-11-09", "2026-11-15"))
    assert {"sleep_score_avg", "hrv_avg_ms", "hrv_baseline_ms", "resting_hr_avg"} <= set(f["recovery"])
    assert f["steps"]["days_recorded"] == 7 and "vs_4_week_average" in f["training"]


def test_template_quotes_the_key_numbers(frozen_today):
    f = demo_facts(frozen_today)
    body = weekly.render_template(f)
    assert body.count("### ") == 3
    assert str(f["training"]["minutes"]) in body and str(f["recovery"]["sleep_score_avg"]) in body


def test_template_is_grounded_by_construction(frozen_today):
    from app.llm import grounding

    f = demo_facts(frozen_today)
    assert grounding.check(weekly.render_template(f), [f])["verified"]


def test_grounded_narrative_is_kept(frozen_today):
    f = demo_facts(frozen_today)
    model = ScriptedModel(f"### What went well\n- You trained {f['training']['sessions']} times.\n### Watch\n- Nothing.\n### Next week\n- Rest.")
    report = weekly.build(DemoSource(frozen_today), WEEK, model)
    assert report["generator"] == "fake:fake-1" and report["grounded"] and len(model.prompts) == 1


def test_invented_numbers_twice_fall_back_to_the_template(frozen_today):
    model = ScriptedModel("You ran 999 km.", "You ran 998 km.")
    report = weekly.build(DemoSource(frozen_today), WEEK, model)
    assert report["generator"] == "template" and "999" in model.prompts[1]
    assert report["body_md"] == weekly.render_template(report["facts"])


def test_model_failure_falls_back_to_the_template(frozen_today):
    class Broken(ScriptedModel):
        def complete(self, system, user):
            raise RuntimeError("offline")

    assert weekly.build(DemoSource(frozen_today), WEEK, Broken())["generator"] == "template"


def test_a_compact_model_is_not_asked_to_narrate(frozen_today):
    class Tiny(ScriptedModel):
        tiny = True

        def complete(self, system, user):
            raise AssertionError("a planner model should not write the report")

    assert weekly.build(DemoSource(frozen_today), WEEK, Tiny())["generator"] == "template"


def _seed_week():
    with connection() as db:
        repository.upsert_daily(db, "2026-11-10", {"summary": {"restingHeartRate": 52}, "sleep": {"sleepTimeSeconds": 25000}})


def test_generate_if_due_writes_once_and_only_with_data(frozen_today, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "off")
    assert weekly.generate_if_due(frozen_today) is None  # no data for last week
    _seed_week()
    first = weekly.generate_if_due(frozen_today)
    assert first["week_start"] == "2026-11-09" and first["generator"] == "template"
    assert weekly.generate_if_due(frozen_today) is None  # already written


def test_report_endpoints(client, frozen_today, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "off")
    demo = client.get("/api/reports/weekly?mode=demo").json()["items"]
    assert len(demo) == 4 and demo[0]["week_start"] == "2026-11-09" and demo[0]["generator"] == "template"
    assert client.get("/api/reports/weekly/2026-11-10?mode=demo").status_code == 422  # not a Monday
    assert client.get("/api/reports/weekly/2026-11-09?mode=live").status_code == 404
    _seed_week()
    made = client.post("/api/reports/weekly/2026-11-09/regenerate?mode=live").json()
    assert made["generator"] == "template" and made["body_md"].startswith("### ")
    assert client.get("/api/reports/weekly?mode=live").json()["items"][0]["week_start"] == "2026-11-09"
    assert client.post("/api/reports/weekly/2026-11-09/regenerate?mode=demo").status_code == 403
