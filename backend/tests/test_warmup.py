from app.llm import warmup
from app.llm.ollama_provider import NUM_CTX, OllamaProvider


def test_warm_up_matches_a_real_question(monkeypatch):
    sent = {}
    provider = OllamaProvider("qwen3:8b", "http://ollama")
    monkeypatch.setattr(provider, "capabilities", lambda: ["tools"])
    monkeypatch.setattr(provider, "post", lambda path, body: sent.update(path=path, body=body) or {"load_duration": 2e9})
    monkeypatch.setattr(warmup, "get_provider", lambda: provider)
    warmup.warm_up()
    body = sent["body"]
    assert sent["path"] == "/api/chat" and body["tools"] and body["messages"][0]["role"] == "system"
    assert body["options"]["num_ctx"] == NUM_CTX and body["options"]["num_predict"] == 1  # same num_ctx, or Ollama reloads


def test_warm_up_never_raises_and_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(warmup, "get_provider", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    warmup.warm_up()
    monkeypatch.setenv("OLLAMA_WARMUP", "0")
    assert warmup.warm_up_in_background() is None
