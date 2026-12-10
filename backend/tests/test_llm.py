import json
import threading
from types import SimpleNamespace

import pytest

from app import settings_store
from app.api import routes_ask
from app.llm import agent, grounding
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import ToolCall, Turn
from app.llm.ollama_provider import OllamaProvider
from app.llm.ollama_provider import unload as real_unload  # conftest stubs the module attribute

COMPARE = {"metric": "sleep_score", "a_start": "2026-11-03", "a_end": "2026-11-09", "b_start": "2026-11-10", "b_end": "2026-11-16"}


class FakeSession:
    def __init__(self, script, log):
        self.script, self.log = list(script), log

    def _next(self):
        return self.script.pop(0)

    def send_user(self, text):
        self.log.append(("user", text))
        return self._next()

    def send_tool_results(self, results):
        self.log.append(("tools", [(r.call.name, r.content, r.is_error) for r in results]))
        return self._next()


class FakeProvider:
    name, model, privacy = "fake", "fake-1", "local"

    def __init__(self, script):
        self.script, self.log = script, []

    def start(self, system, tools):
        self.system, self.tools = system, tools
        return FakeSession(self.script, self.log)

    def complete(self, system, user):
        self.log.append(("complete", user))
        return self.script.pop(0)

    def status(self):
        return {"reachable": True, "error": None}


def call(name, args, id_="c1"):
    return Turn(text="", tool_calls=[ToolCall(id_, name, args)], stop="tool_use", usage={"input_tokens": 10, "output_tokens": 5})


def test_agent_calls_tools_feeds_results_back_and_verifies(frozen_today):
    provider = FakeProvider([
        call("compare_periods", COMPARE),
        Turn(text="Your sleep score averaged 70.0 this week, down 9.2% from 77.1.", usage={"input_tokens": 20, "output_tokens": 9}),
    ])
    result = agent.ask("How did I sleep this week vs last?", "demo", provider)
    assert result["sources"] == [{"tool": "compare_periods", "args": COMPARE, "ok": True}]
    assert result["grounding"] == {"checked": 3, "unsupported": [], "verified": True}
    tools_message = provider.log[1]
    assert tools_message[0] == "tools" and tools_message[1][0][1]["b"]["mean"] == 70.0
    assert result["usage"] == {"input_tokens": 30, "output_tokens": 14} and result["rounds"] == 1
    assert "2026-11-17" in provider.log[0][1]


def test_made_up_number_triggers_one_repair(frozen_today):
    provider = FakeProvider([
        call("compare_periods", COMPARE),
        Turn(text="Your sleep score averaged 88.5 this week."),
        Turn(text="Your sleep score averaged 70.0 this week."),
    ])
    result = agent.ask("How did I sleep?", "demo", provider)
    assert "88.5" in provider.log[2][1] and result["answer"].endswith("70.0 this week.")
    assert result["grounding"]["verified"] and result["grounding"]["repaired"]


def test_unrepaired_answer_is_marked_unverified(frozen_today):
    provider = FakeProvider([Turn(text="You ran 42 km."), Turn(text="You ran 42 km.")])
    result = agent.ask("How far did I run?", "demo", provider)
    assert result["grounding"]["verified"] is False and result["grounding"]["unsupported"] == ["42"]


def test_general_answer_keeps_its_numbers_and_is_labelled(frozen_today):
    # General knowledge isn't rewritten or turned into a data lookup (that once became a 97 s data dump); it is labelled.
    provider = FakeProvider([Turn(text="Body Battery is a 0 to 100 energy estimate; it drains by 5 an hour when stressed.")])
    result = agent.ask("What does body battery mean?", "demo", provider)
    assert len(provider.log) == 1 and result["answer"].startswith("Body Battery is") and result["sources"] == []
    assert result["kind"] == "general" and result["grounding"]["general"] and not result["grounding"]["verified"]
    assert "repaired" not in result["grounding"] and len(result["follow_ups"]) >= 2


def test_data_question_answered_from_memory_is_nudged_to_look_it_up(frozen_today):
    provider = FakeProvider([
        Turn(text="Your HRV averaged about 60 ms last week."),
        call("summarize_metric", {"metric": "steps", "window": "last_week"}),
        Turn(text="You walked a little more than the week before."),
    ])
    result = agent.ask("How many steps did I take last week?", "demo", provider)
    assert "answered without looking anything up" in provider.log[1][1] and "60" in provider.log[1][1]
    assert result["kind"] == "data" and result["grounding"]["nudged"] and result["sources"][0]["tool"] == "summarize_metric"


def test_general_question_with_numbers_is_not_nudged(frozen_today):
    provider = FakeProvider([Turn(text="Zone 2 is roughly 60 to 70% of your maximum heart rate.")])
    result = agent.ask("Explain zone 2 training", "demo", provider)
    assert len(provider.log) == 1 and result["kind"] == "general" and "nudged" not in result["grounding"]


def test_kind_comes_from_the_lookups_not_the_model():
    ok = lambda tool: {"tool": tool, "args": {}, "ok": True}  # noqa: E731
    assert agent.answer_kind([]) == "general"
    assert agent.answer_kind([ok("lookup_science"), ok("convert")]) == "general"
    assert agent.answer_kind([ok("get_today")]) == "data"
    assert agent.answer_kind([ok("get_today"), ok("lookup_science")]) == "mixed"
    assert agent.answer_kind([{"tool": "get_today", "args": {}, "ok": False}]) == "general"


def test_follow_ups_carry_the_earlier_lookups(frozen_today):
    provider = FakeProvider([call("summarize_metric", {"metric": "steps", "window": "week_before_last"}), Turn(text="Fewer steps.")])
    history = [{"role": "user", "text": "How many steps did I take last week?"},
               {"role": "assistant", "text": "You took 84,000 steps." + " More." * 300,
                "sources": [{"tool": "summarize_metric", "args": {"metric": "steps", "window": "last_week"}}]}]
    agent.ask("and the week before?", "demo", provider, history)
    message = provider.log[0][1]
    assert "Q: How many steps did I take last week?" in message
    assert "(looked up: summarize_metric(metric=steps, window=last_week))" in message
    assert len(message.split("A: ")[1].split(chr(10))[0]) <= agent.HISTORY_CHARS + 6  # long answers are clipped


def test_repair_that_is_worse_keeps_the_original(frozen_today):
    provider = FakeProvider([call("summarize_metric", {"metric": "steps", "window": "last_week"}), Turn(text="You walked 42 km."),
                             Turn(text="You walked 42 km in 3 walks of 14 km.")])
    assert agent.ask("How far did I walk?", "demo", provider)["answer"] == "You walked 42 km."


def test_large_tool_results_are_trimmed_to_fit_the_context():
    big = {"items": [{"date": f"2026-{m:02d}-{d:02d}", "value": d * 1.5, "note": "x" * 80} for m in range(1, 13) for d in range(1, 29)]}
    out = agent._fit(big)
    assert len(json.dumps(out)) <= agent.MAX_RESULT_CHARS and out.get("_note") or "error" in out
    small = {"value": 1}
    assert agent._fit(small) is small


def test_bad_tool_arguments_return_an_error_result(frozen_today):
    provider = FakeProvider([call("summarize_metric", {"metric": "glucose", "start": "2026-11-01", "end": "2026-11-07"}),
                             Turn(text="Signal has no glucose data.")])
    result = agent.ask("What was my glucose?", "demo", provider)
    assert result["sources"][0]["ok"] is False
    assert provider.log[1][1][0][2] is True  # is_error sent back to the model


def test_loop_stops_after_max_rounds(frozen_today):
    provider = FakeProvider([call("get_today", {}, f"c{i}") for i in range(agent.MAX_ROUNDS + 1)])
    result = agent.ask("Loop forever", "demo", provider)
    assert result["rounds"] == agent.MAX_ROUNDS and result["answer"] == agent.GAVE_UP


def test_refusal_gets_a_polite_fixed_answer(frozen_today):
    result = agent.ask("Something odd", "demo", FakeProvider([Turn(text="", stop="refused")]))
    assert result["answer"] == agent.REFUSED


@pytest.mark.parametrize(("text", "expected"), [
    ("On 2026-11-10 you slept well", []),
    ("Between 10–16 Nov 2026 you walked", []),
    ("Nov 3 to Nov 9", []),
    ("1. Steps\n2. Sleep", []),
    ("You averaged 10,577 steps", [10577.0]),
    ("Pace 4:50 per km", [290]),
    ("down 9.2% (−7.1 points)", [9.2, 7.1]),
    ("one of 2 runs, scored out of 100", []),
])
def test_numbers_in_text(text, expected):
    assert [v for _, v, _ in grounding.numbers_in_text(text)] == expected


def test_unit_conversions_count_as_support():
    evidence = [{"sleep_seconds": 26640, "distance_meters": 12100, "average_speed": 3.33, "share": 0.42}]
    assert grounding.check("7.4 hours, 12.1 km at 5:00 per km, 42% of the time", evidence)["verified"]


# --- providers --------------------------------------------------------------------------------

class FakeHTTP:
    def __init__(self, status, payload):
        self.status_code, self.payload, self.text = status, payload, str(payload)

    def json(self):
        return self.payload

    def raise_for_status(self):
        pass


def test_ollama_parses_tool_calls_and_strips_thinking(monkeypatch):
    sent = {}

    def post(url, json, timeout, **kwargs):
        sent.update(json)
        return FakeHTTP(200, {"message": {"role": "assistant", "content": "<think>hmm</think>",
                                          "tool_calls": [{"function": {"name": "get_today", "arguments": {}}}]},
                              "prompt_eval_count": 50, "eval_count": 7})

    monkeypatch.setattr("app.llm.ollama_provider.requests.post", post)
    provider = OllamaProvider("qwen3:8b", "http://ollama:11434")
    from app.agent.tools import TOOLS
    turn = provider.start("sys", [TOOLS["get_today"]]).send_user("hi")
    assert turn.stop == "tool_use" and turn.tool_calls[0].name == "get_today" and turn.text == ""
    assert turn.usage == {"input_tokens": 50, "output_tokens": 7}
    assert sent["tools"][0]["function"]["name"] == "get_today" and sent["options"]["num_ctx"] >= 8192


def test_ollama_unreachable_is_provider_unavailable(monkeypatch):
    import requests

    def post(*a, **k):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr("app.llm.ollama_provider.requests.post", post)
    from app.llm.base import ProviderUnavailable
    with pytest.raises(ProviderUnavailable, match="ollama pull"):
        OllamaProvider("qwen3:8b", "http://x").complete("s", "u")


def _claude_response(content, stop):
    return SimpleNamespace(content=content, stop_reason=stop,
                           usage=SimpleNamespace(input_tokens=11, output_tokens=3, cache_read_input_tokens=0, cache_creation_input_tokens=0))


def test_anthropic_maps_stop_reasons_and_keeps_content_unchanged():
    calls = []
    tool_use = SimpleNamespace(type="tool_use", id="tu_1", name="get_today", input={})
    thinking = SimpleNamespace(type="thinking", thinking="")
    responses = [_claude_response([thinking, tool_use], "tool_use"),
                 _claude_response([SimpleNamespace(type="text", text="Done.")], "end_turn"),
                 _claude_response([], "refusal")]

    def create(**kwargs):
        calls.append(kwargs)
        return responses.pop(0)

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    provider = AnthropicProvider("claude-opus-5-5", "", client=client)
    session = provider.start("system", [])
    first = session.send_user("hi")
    assert first.stop == "tool_use" and first.tool_calls[0].id == "tu_1"
    assert session.messages[1]["content"][0] is thinking  # passed back exactly as received
    from app.llm.base import ToolResult
    assert session.send_tool_results([ToolResult(first.tool_calls[0], {"x": 1})]).stop == "done"
    assert calls[1]["messages"][2]["content"][0]["tool_use_id"] == "tu_1"
    assert calls[0]["fallbacks"] == "default" and "thinking" not in calls[0] and "temperature" not in calls[0]
    assert calls[0]["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert session.send_user("again").stop == "refused"


def test_anthropic_without_key_is_unavailable():
    from app.llm.base import ProviderUnavailable
    with pytest.raises(ProviderUnavailable):
        AnthropicProvider("claude-opus-5-5", "")


# --- API --------------------------------------------------------------------------------------

def test_ask_endpoint_answers_with_the_configured_provider(client, frozen_today, monkeypatch):
    provider = FakeProvider([call("summarize_metric", {"metric": "steps", "start": "2026-11-10", "end": "2026-11-16"}),
                             Turn(text="You took 7 days of steps.")])
    monkeypatch.setattr(routes_ask, "get_provider", lambda: provider)
    data = client.post("/api/ask?mode=demo", json={"question": "Steps this week?"}).json()
    assert data["provider"] == "fake" and data["sources"][0]["tool"] == "summarize_metric" and data["grounding"]["verified"]


def test_ask_accepts_earlier_lookups_in_history_but_bounds_them(client, frozen_today, monkeypatch):
    provider = FakeProvider([Turn(text="Sure.")])
    monkeypatch.setattr(routes_ask, "get_provider", lambda: provider)
    item = {"role": "assistant", "text": "12 km", "sources": [{"tool": "summarize_metric", "args": {"metric": "run_km", "window": "last_week"}}]}
    assert client.post("/api/ask", json={"question": "and before?", "history": [item]}).status_code == 200
    assert "summarize_metric(metric=run_km, window=last_week)" in provider.log[0][1]
    huge = {**item, "sources": [{"tool": "x", "args": {"a": "y" * 200}}]}
    assert client.post("/api/ask", json={"question": "q", "history": [huge]}).status_code == 422
    assert client.post("/api/ask", json={"question": "q", "history": [item] * 13}).status_code == 422


def test_ask_is_503_when_switched_off(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "off")
    response = client.post("/api/ask", json={"question": "hi"})
    assert response.status_code == 503 and "switched off" in response.json()["detail"]


def test_ask_is_503_when_claude_has_no_key(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert client.post("/api/ask", json={"question": "hi"}).status_code == 503


def test_ask_is_409_while_another_question_runs(client, monkeypatch):
    lock = threading.Lock()
    lock.acquire()
    monkeypatch.setattr(routes_ask, "_busy", lock)
    assert client.post("/api/ask", json={"question": "hi"}).status_code == 409


def test_status_reports_privacy_and_defaults(client, monkeypatch):
    monkeypatch.setattr(OllamaProvider, "status", lambda self: {"reachable": False, "error": "not running"})
    data = client.get("/api/llm/status").json()
    assert data["provider"] == "ollama" and data["model"] == "signal-ask:0.1" and data["privacy"] == "local"


def test_provider_and_model_preferences(client):
    settings = client.put("/api/preferences", json={"llm_provider": "anthropic", "anthropic_model": "claude-haiku-5-5"}).json()
    assert settings["assistant"]["provider"] == "anthropic" and settings["assistant"]["models"]["anthropic"] == "claude-haiku-5-5"
    assert client.put("/api/preferences", json={"llm_provider": "gpt"}).status_code == 422


def test_saving_a_bad_claude_key_is_rejected(client, monkeypatch):
    from app.llm.base import ProviderUnavailable

    def reject(key):
        raise ProviderUnavailable("Claude rejected that API key.")

    monkeypatch.setattr(routes_ask, "verify_key", reject)
    assert client.put("/api/llm/anthropic-key", json={"key": "sk-ant-" + "x" * 30}).status_code == 400
    monkeypatch.setattr(routes_ask, "verify_key", lambda key: None)
    assert client.put("/api/llm/anthropic-key", json={"key": "sk-ant-" + "x" * 30}).json()["anthropic_key_source"] == "app"
    assert settings_store.anthropic_api_key().startswith("sk-ant-")
    assert client.delete("/api/llm/anthropic-key").status_code == 204 and settings_store.anthropic_key_source() is None


def test_demo_only_mode_is_read_only_and_never_uses_claude(client, monkeypatch, frozen_today):
    monkeypatch.setenv("SIGNAL_DEMO_ONLY", "1")
    assert client.put("/api/preferences", json={"weather_enabled": True}).status_code == 403
    assert client.get("/api/backup").status_code == 403
    assert client.get("/api/agent/token").status_code == 403
    assert client.get("/api/today?mode=live").json()["journey"]["configured"] is True  # served from the demo athlete
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setattr(routes_ask, "get_provider", lambda: SimpleNamespace(name="anthropic"))
    response = client.post("/api/ask?mode=live", json={"question": "hi"})
    assert response.status_code == 503 and "local model" in response.json()["detail"]


def test_ollama_model_without_tools_gets_a_clear_message(monkeypatch):
    from app.llm.base import ProviderUnavailable

    monkeypatch.setattr("app.llm.ollama_provider.requests.post",
                        lambda *a, **k: FakeHTTP(400, {"error": "registry.ollama.ai/library/llama3:latest does not support tools"}))
    with pytest.raises(ProviderUnavailable, match="can't call tools"):
        OllamaProvider("llama3", "http://x").start("s", []).send_user("hi")


def test_calendar_gives_monday_to_sunday_weeks():
    from datetime import date

    text = agent.calendar(date(2026, 11, 17))  # a Tuesday
    assert "- last week: 2026-11-09 to 2026-11-15" in text
    assert "- the week before last week: 2026-11-02 to 2026-11-08" in text
    assert "- last month (October): 2026-10-01 to 2026-10-31" in text


def test_thinking_models_run_with_thinking_off(monkeypatch):
    bodies = []

    def post(url, json, timeout, **kwargs):
        if url.endswith("/api/show"):
            return FakeHTTP(200, {"capabilities": ["completion", "tools", "thinking"]})
        bodies.append(json)
        return FakeHTTP(200, {"message": {"role": "assistant", "content": "ok"}})

    monkeypatch.setattr("app.llm.ollama_provider.requests.post", post)
    monkeypatch.delenv("OLLAMA_THINK", raising=False)
    OllamaProvider("qwen3:8b", "http://x").complete("s", "u")
    OllamaProvider("qwen3:4b", "http://x").complete("s", "u")
    monkeypatch.setenv("OLLAMA_THINK", "0")
    OllamaProvider("qwen3:4b", "http://x").complete("s", "u")
    assert [b["think"] for b in bodies] == [False, True, False]


def test_ask_records_where_the_time_went(frozen_today, tmp_path, monkeypatch):
    log = tmp_path / "ask_timings.jsonl"
    monkeypatch.setattr(agent, "TIMINGS_FILE", log)
    provider = FakeProvider([
        call("compare_periods", COMPARE),
        Turn(text="Your sleep score averaged 70.0 this week.", timing={"prompt_ms": 30.0, "generate_ms": 12.0}),
    ])
    result = agent.ask("How did I sleep?", "demo", provider)
    t = result["timings"]
    assert t["model_calls"] == 2 and t["tool_calls"] == 1 and t["prompt_ms"] == 30.0 and t["generate_ms"] == 12.0
    assert t["total_ms"] >= t["model_ms"] + t["tool_ms"]
    entry = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
    assert entry["question"] == "How did I sleep?" and [s["step"] for s in entry["timeline"]] == ["route", "model", "tool", "model", "grounding"]
    assert entry["prompt_version"] == result["prompt_version"] == agent.prompt_version() and entry["model"] == "fake-1"


def test_prompt_version_tracks_the_prompt_and_tool_schemas(monkeypatch):
    version = agent.prompt_version()
    assert len(version) == 12 and version == agent.prompt_version()
    assert agent.prompt_version("A different system prompt.") != version
    from app.agent import tools

    monkeypatch.setitem(tools.TOOLS, "extra", tools.TOOLS["get_today"])
    assert agent.prompt_version() != version


def _events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_ask_stream_sends_tool_events_then_the_result(client, frozen_today, monkeypatch):
    provider = FakeProvider([call("summarize_metric", {"metric": "steps", "start": "2026-11-10", "end": "2026-11-16"}),
                             Turn(text="You took 7 days of steps.")])
    monkeypatch.setattr(routes_ask, "get_provider", lambda: provider)
    response = client.post("/api/ask/stream?mode=demo", json={"question": "Steps this week?"})
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    events = _events(response)
    assert events[0] == {"type": "tool", "tool": "summarize_metric", "args": {"metric": "steps", "start": "2026-11-10", "end": "2026-11-16"}}
    assert events[-1]["type"] == "done" and events[-1]["result"]["grounding"]["verified"]
    assert routes_ask._busy.acquire(blocking=False)  # the lock was released when the stream ended
    routes_ask._busy.release()


def test_ask_stream_fails_fast_with_a_status_code(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "off")
    assert client.post("/api/ask/stream", json={"question": "hi"}).status_code == 503
    assert routes_ask._busy.acquire(blocking=False)
    routes_ask._busy.release()


def test_ollama_streams_text_and_tool_calls(monkeypatch):
    chunks = [{"message": {"content": "You "}}, {"message": {"content": "slept"}},
              {"message": {"tool_calls": [{"function": {"name": "get_day", "arguments": {"day": "2026-11-16"}}}]}},
              {"done": True, "eval_count": 3, "prompt_eval_count": 50, "eval_duration": 2_000_000}]

    class Streamed:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def iter_lines(self):
            return [json.dumps(c).encode() for c in chunks]

    monkeypatch.setattr("app.llm.ollama_provider.requests.post", lambda url, json, timeout, **kw: Streamed())
    provider = OllamaProvider("qwen3:8b", "http://ollama")
    provider._capabilities = []
    session = provider.start("system", [])
    pieces = []
    session.on_text = pieces.append
    turn = session.send_user("hi")
    assert pieces == ["You ", "slept"] and turn.stop == "tool_use" and turn.tool_calls[0].args == {"day": "2026-11-16"}
    assert turn.usage == {"input_tokens": 50, "output_tokens": 3} and turn.timing["generate_ms"] == 2.0


@pytest.mark.parametrize("model, profile, num_predict", [
    ("qwen3:4b", "small", 2000), ("qwen3:8b", "medium", 800), ("llama3:latest", "medium", 800),
    ("qwen3:14b-q4_K_M", "large", 1000), ("qwen3:30b-a3b", "xl", 1000), ("hf.co/org/Qwen3-4B-GGUF:Q4_K_M", "small", 2000),
])
def test_model_profiles_follow_the_model_size(model, profile, num_predict, monkeypatch):
    from app.llm.ollama_provider import model_options

    for name in ("OLLAMA_NUM_CTX", "OLLAMA_NUM_PREDICT", "OLLAMA_TIMEOUT_S", "OLLAMA_THINK"):
        monkeypatch.delenv(name, raising=False)
    options = model_options(model)
    assert options["profile"] == profile and options["num_predict"] == num_predict and options["num_ctx"] >= 12288
    assert options["think"] is (profile == "small")  # small models reason as plain text unless thinking is on


@pytest.mark.parametrize("model, size, profile", [
    ("gemma3:270m", None, "tiny"), ("qwen3:0.6b", None, "tiny"), ("signal-ask:0.1", "268.10M", "tiny"),
    ("signal-ask:0.1", "8.2B", "medium"), ("signal-ask:0.1", None, "medium"), ("qwen3:8b", "268.10M", "tiny"),
])
def test_tiny_models_get_the_tiny_profile_from_tag_or_parameter_size(model, size, profile, monkeypatch):
    from app.llm.ollama_provider import model_options

    for name in ("OLLAMA_NUM_CTX", "OLLAMA_NUM_PREDICT", "OLLAMA_TIMEOUT_S", "OLLAMA_THINK", "OLLAMA_NUM_BATCH"):
        monkeypatch.delenv(name, raising=False)
    options = model_options(model, size)
    assert options["profile"] == profile
    if profile == "tiny":
        assert options["num_ctx"] == 2048 and options["think"] is False and options["num_batch"] == 256


def test_a_custom_tag_is_sized_from_api_show(monkeypatch):
    from app.llm import ollama_provider

    monkeypatch.setattr(ollama_provider, "_SHOWN", {})
    calls = []

    def post(url, json, timeout, **kw):
        calls.append(url)
        return FakeHTTP(200, {"capabilities": ["completion"], "details": {"parameter_size": "268.10M"}})
    monkeypatch.setattr("app.llm.ollama_provider.requests.post", post)
    provider = OllamaProvider("signal-ask:0.1", "http://ollama")
    assert provider.tiny and provider.base_body(0)["options"]["num_batch"] == 256
    assert provider.capabilities() == ["completion"] and len(calls) == 1  # /api/show is asked once


def test_env_overrides_beat_the_profile(monkeypatch):
    monkeypatch.setenv("OLLAMA_NUM_CTX", "8192")
    monkeypatch.setenv("OLLAMA_NUM_PREDICT", "300")
    provider = OllamaProvider("qwen3:14b", "http://ollama")
    provider._capabilities = []
    assert provider.base_body(0)["options"]["num_ctx"] == 8192 and provider.options["num_predict"] == 300


def _ollama_get(tags=None, ps=None, down=False):
    import requests

    def get(url, timeout):
        if down:
            raise requests.ConnectionError("refused")
        return FakeHTTP(200, {"models": ps if url.endswith("/api/ps") else tags})
    return get


def test_status_gives_the_exact_fix_when_ollama_is_down_or_the_model_is_missing(monkeypatch):
    monkeypatch.setattr("app.llm.ollama_provider.requests.get", _ollama_get(down=True))
    out = OllamaProvider("qwen3:8b", "http://127.0.0.1:11434").status()
    assert not out["reachable"] and "ollama serve" in out["error"] and "ollama pull qwen3:8b" in out["error"]
    out = OllamaProvider("qwen3:8b", "http://host.docker.internal:11434").status()
    assert "--profile local-ai" in out["error"]

    monkeypatch.setattr("app.llm.ollama_provider.requests.get", _ollama_get(tags=[{"name": "llama3:latest", "model": "llama3:latest"}]))
    out = OllamaProvider("qwen3:4b", "http://ollama").status()
    assert out["reachable"] and "`ollama pull qwen3:4b`" in out["error"] and out["models"] == ["llama3:latest"]
    assert out["profile"] == "small"


def test_status_reports_how_much_of_the_model_is_on_the_gpu(monkeypatch):
    tags = [{"name": "qwen3:8b", "model": "qwen3:8b"}]
    ps = [{"name": "qwen3:8b", "model": "qwen3:8b", "size": 6_000_000_000, "size_vram": 5_220_000_000, "context_length": 12288}]
    monkeypatch.setattr("app.llm.ollama_provider.requests.get", _ollama_get(tags=tags, ps=ps))
    out = OllamaProvider("qwen3:8b", "http://ollama").status()
    assert out["error"] is None and out["loaded"] and out["gpu_percent"] == 87 and "13% of qwen3:8b runs on the CPU" in out["gpu_hint"]
    monkeypatch.setattr("app.llm.ollama_provider.requests.get", _ollama_get(tags=tags, ps=[{**ps[0], "size_vram": 6_000_000_000}]))
    out = OllamaProvider("qwen3:8b", "http://ollama").status()
    assert out["gpu_percent"] == 100 and "gpu_hint" not in out
    monkeypatch.setattr("app.llm.ollama_provider.requests.get", _ollama_get(tags=tags, ps=[]))
    assert OllamaProvider("qwen3:8b", "http://ollama").status()["loaded"] is False


def test_unload_asks_ollama_to_drop_the_model_and_never_raises(monkeypatch):
    import requests

    sent = {}
    monkeypatch.setattr("app.llm.ollama_provider.requests.post",
                        lambda url, json, timeout: sent.update(url=url, body=json) or SimpleNamespace(status_code=200))
    assert real_unload("http://127.0.0.1:11434/", "qwen3:8b") is True
    assert sent == {"url": "http://127.0.0.1:11434/api/generate", "body": {"model": "qwen3:8b", "keep_alive": 0}}

    def down(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr("app.llm.ollama_provider.requests.post", down)
    assert real_unload("http://127.0.0.1:11434", "qwen3:8b") is False


def test_switching_off_or_changing_model_frees_the_old_model(client, unloads):
    client.put("/api/preferences", json={"weather_enabled": True})
    assert unloads == []  # unrelated settings leave the model alone
    client.put("/api/preferences", json={"ollama_model": "qwen3:14b"})
    assert unloads == [("http://127.0.0.1:11434", "signal-ask:0.1")]
    client.put("/api/preferences", json={"llm_provider": "off"})
    assert unloads[-1] == ("http://127.0.0.1:11434", "qwen3:14b")
    client.put("/api/preferences", json={"llm_provider": "ollama"})
    assert len(unloads) == 2  # switching on loads nothing until the first question


def test_free_memory_now_endpoint(client, unloads, monkeypatch):
    monkeypatch.setattr(OllamaProvider, "status", lambda self: {"reachable": True, "error": None, "loaded": False})
    data = client.post("/api/llm/unload").json()
    assert unloads == [("http://127.0.0.1:11434", "signal-ask:0.1")] and data["loaded"] is False
    monkeypatch.setattr("app.llm.ollama_provider.unload", lambda url, model: False)
    assert client.post("/api/llm/unload").status_code == 503
    client.put("/api/preferences", json={"llm_provider": "off"})
    assert client.post("/api/llm/unload").status_code == 409


def test_off_never_loads_a_model_for_warm_up_or_weekly_reports(monkeypatch, frozen_today):
    from datetime import date

    from app.llm import warmup
    from app.services import weekly

    monkeypatch.setenv("LLM_PROVIDER", "off")
    monkeypatch.setattr(OllamaProvider, "post", lambda *a, **k: pytest.fail("the model was called"))
    warmup.warm_up()
    assert weekly.generate(date(2026, 11, 9))["generator"] == "template"


def test_an_unpublished_compact_model_says_how_to_build_it(client, monkeypatch):
    monkeypatch.setattr(OllamaProvider, "status", lambda self: {"reachable": True, "error": None})
    presets = {p["key"]: p for p in client.get("/api/llm/status").json()["presets"]}
    assert presets["compact"]["pullable"] is False and "garmin-signal-ml" in presets["compact"]["hint"]
    assert presets["large"]["pullable"] is True and presets["large"]["hint"] is None
