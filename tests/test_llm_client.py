from types import SimpleNamespace

import ollama
import pytest

from src.llm import client


def _ok():
    return SimpleNamespace(message=SimpleNamespace(content="hello"))


def test_retries_once_after_repeat_limit_error(monkeypatch):
    temperatures = []

    def fake_chat(**kwargs):
        temperatures.append(kwargs["options"]["temperature"])
        if len(temperatures) == 1:
            raise ollama.ResponseError("prediction aborted, token repeat limit reached", 500)
        return _ok()

    monkeypatch.setattr(client._client, "chat", fake_chat)
    assert client.chat("hi", temperature=0.1) == "hello"
    assert len(temperatures) == 2 and temperatures[1] > temperatures[0]


def test_other_errors_are_not_retried(monkeypatch):
    calls = []

    def fake_chat(**kwargs):
        calls.append(1)
        raise ollama.ResponseError("model not found", 404)

    monkeypatch.setattr(client._client, "chat", fake_chat)
    with pytest.raises(client.LLMError):
        client.chat("hi")
    assert len(calls) == 1
    
    


def test_check_llm_ok(monkeypatch):
    models = [SimpleNamespace(model=client.settings.model_name)]
    monkeypatch.setattr(client._client, "list", lambda: SimpleNamespace(models=models))
    assert client.check_llm() == (True, "")


def test_check_llm_model_missing(monkeypatch):
    monkeypatch.setattr(client._client, "list", lambda: SimpleNamespace(models=[]))
    ok, message = client.check_llm()
    assert not ok and "ollama pull" in message


def test_check_llm_unreachable(monkeypatch):
    def boom():
        raise ConnectionError("down")

    monkeypatch.setattr(client._client, "list", boom)
    ok, message = client.check_llm()
    assert not ok and "Ollama" in message