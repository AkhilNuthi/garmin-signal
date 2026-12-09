import pytest

from app.agent.tools import TOOLS
from app.llm import agent, router


@pytest.mark.parametrize("text", ["hi", "Hi!", "hey there", "thanks", "Thank you so much!", "who are you?", "good morning Signal"])
def test_small_talk_is_answered_without_the_model(text):
    assert router.route(text).kind == "small_talk"


@pytest.mark.parametrize("text", ["hi, how did I sleep last night?", "thanks, and my HRV?", "how many steps today", "help me with my pace"])
def test_questions_are_not_small_talk(text):
    assert router.route(text).kind == "data"


@pytest.mark.parametrize(("text", "must_have", "must_not"), [
    ("How did I sleep last week?", "get_recovery", "get_journey"),
    ("What was my longest run in October?", "top_activities", "get_journal_entries"),
    ("Does alcohol affect my HRV?", "tag_effect", "get_race_results"),
    ("What does body battery mean?", "lookup_science", "list_activities"),
    ("Is 10,000 steps a day necessary?", "lookup_science", "top_activities"),
])
def test_topics_pick_their_tools(text, must_have, must_not, monkeypatch):
    monkeypatch.setenv("ASK_NARROW_TOOLS", "1")
    plan = router.route(text)
    assert plan.narrowed and must_have in plan.tools and must_not not in plan.tools
    assert set(router.CORE) <= set(plan.tools)
    assert plan.tools == [name for name in TOOLS if name in plan.tools]  # registry order: a stable prompt prefix


def test_unknown_topic_sends_every_tool():
    plan = router.route("Tell me something interesting")
    assert not plan.narrowed and plan.tools == list(TOOLS)


def test_narrowing_is_off_by_default_but_topics_are_kept(monkeypatch):
    monkeypatch.delenv("ASK_NARROW_TOOLS", raising=False)
    plan = router.route("How did I sleep last week?")
    assert plan.tools == list(TOOLS) and not plan.narrowed and plan.topics == ["recovery"]


def test_short_follow_up_borrows_the_earlier_topic(monkeypatch):
    monkeypatch.setenv("ASK_NARROW_TOOLS", "1")
    plan = router.route("and the week before?", [{"role": "user", "text": "How far did I run last week?"}, {"role": "assistant", "text": "12 km"}])
    assert "list_activities" in plan.tools


def test_every_topic_tool_exists():
    assert {t for _, tools in router.TOPICS.values() for t in tools} | set(router.CORE) <= set(TOOLS)


def test_agent_answers_small_talk_instantly(frozen_today):
    class NoModel:
        name, model, privacy = "fake", "fake-1", "local"

        def start(self, *_):
            raise AssertionError("small talk must not reach the model")

    events = []
    result = agent.ask("hi", "demo", NoModel(), on_event=events.append)
    assert result["route"] == "small_talk" and "sleep" in result["answer"] and events[0]["type"] == "text"


@pytest.mark.parametrize("text", ["who are you?", "What can you do?", "help"])
def test_who_are_you_gets_a_capability_overview(text):
    reply = router.route(text).reply
    assert reply == router.CAPABILITIES and "general knowledge" in reply and "- **" in reply


@pytest.mark.parametrize(("text", "about_data"), [
    ("How is my HRV?", True), ("How did I sleep?", True), ("HRV last week?", True), ("steps on Sunday", True),
    ("What is HRV?", False), ("Explain zone 2", False), ("How should I taper for a 10K?", False), ("What's a good resting heart rate?", False),
])
def test_questions_about_the_persons_own_data_are_marked(text, about_data):
    assert router.route(text).about_data is about_data


def test_a_short_follow_up_inherits_about_data():
    history = [{"role": "user", "text": "How far did I run last week?"}, {"role": "assistant", "text": "12 km"}]
    assert router.route("and the week before?", history).about_data
    assert not router.route("and the week before?").about_data


def test_follow_up_suggestions_are_deterministic_and_relevant():
    from app.llm import followups

    sources = [{"tool": "summarize_metric", "args": {"metric": "steps", "window": "last_week"}, "ok": True}]
    out = followups.suggest("How many steps last week?", ["steps"], sources, "data")
    assert out[0] == "And the week before?" and "How has my steps changed over the last 90 days?" in out and len(out) == 3
    assert out == followups.suggest("How many steps last week?", ["steps"], sources, "data")
    general = followups.suggest("What is HRV?", ["recovery", "research"], [], "general")
    assert general[0] == followups.MINE["recovery"] and len(general) == 3
    assert "Does heat slow me down?" not in followups.suggest("Does heat slow me down?", ["weather"], [], "data")
    assert len(followups.suggest("Tell me something", [], [], "general")) == 3


def test_follow_ups_never_repeat_a_question_already_asked():
    from app.llm import followups

    longer = followups.suggest("What was my longest run in the last 90 days, and how fast was it?", ["training"], [], "data")
    assert "What was my longest run in the last 90 days?" not in longer  # same question, more words
    earlier = followups.suggest("How was my training load?", ["training"], [], "data", earlier=["How many km did I run this month?"])
    assert "How many km did I run this month?" not in earlier and len(earlier) == 3
    # a different window is a different question
    assert "How many km did I run this month?" in followups.suggest("How many km did I run last month?", ["training"], [], "data")
