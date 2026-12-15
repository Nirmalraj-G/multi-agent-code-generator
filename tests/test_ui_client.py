import json

import pytest
import requests

from ui.api_client import ApiClient, ApiError, format_error_detail


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, lines=None):
        self.status_code = status_code
        self._json = json_data
        self._lines = lines or []
        self.closed = False
        self.encoding = None

    def json(self):
        if self._json is None:
            raise ValueError("no json body")
        return self._json

    def iter_lines(self, decode_unicode=False):
        return iter(self._lines)

    def close(self):
        self.closed = True


class FakeHttp:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        if self.error:
            raise self.error
        return self.response


def client_with(response=None, error=None):
    http = FakeHttp(response, error)
    return ApiClient("http://backend:8000/", http=http), http


def as_lines(*items):
    return [json.dumps(item) for item in items]


def test_health_returns_none_when_the_backend_is_down():
    client, _ = client_with(error=requests.ConnectionError("refused"))
    assert client.health() is None


def test_health_ok():
    client, http = client_with(FakeResponse(json_data={"status": "ok"}))
    assert client.health() == {"status": "ok"}
    assert http.calls[0][1] == "http://backend:8000/health"  # no double slash


def test_http_errors_use_the_servers_detail():
    client, _ = client_with(FakeResponse(404, {"detail": "Session not found"}))
    with pytest.raises(ApiError, match="Session not found"):
        client.get_session(5)


def test_validation_errors_are_readable():
    detail = [{"loc": ["body", "request"], "msg": "String should have at least 1 character"}]
    client, _ = client_with(FakeResponse(422, {"detail": detail}))
    with pytest.raises(ApiError) as info:
        client.post_json("/generate", {})
    assert "request" in str(info.value) and "at least 1 character" in str(info.value)


def test_format_error_detail_variants():
    assert format_error_detail("plain") == "plain"
    assert format_error_detail([{"loc": ["body", "code"], "msg": "too long"}]) == "code: too long"
    assert format_error_detail(None) == "The backend reported an error."
    assert format_error_detail({"x": 1})


def test_delete_returns_none_for_204():
    client, _ = client_with(FakeResponse(204))
    assert client.delete_session(1) is None


def test_connection_errors_become_api_errors():
    client, _ = client_with(error=requests.ConnectionError("refused"))
    with pytest.raises(ApiError, match="Cannot reach"):
        client.list_sessions()


def test_timeouts_become_api_errors():
    client, _ = client_with(error=requests.Timeout("slow"))
    with pytest.raises(ApiError, match="too long"):
        client.get_session(1)


def test_stream_yields_items_and_skips_noise():
    response = FakeResponse(
        lines=["", '{"type": "ping"}', "not json", '{"type": "event", "text": "a"}']
    )
    client, _ = client_with(response)
    assert list(client.stream("/generate", {})) == [
        {"type": "ping"}, {"type": "event", "text": "a"},
    ]
    assert response.closed


def test_run_stream_collects_events_and_the_result():
    response = FakeResponse(lines=as_lines(
        {"type": "event", "text": "one"},
        {"type": "ping"},
        {"type": "event", "text": "two"},
        {"type": "result", "data": {"status": "passed"}},
    ))
    client, _ = client_with(response)
    seen = []
    result = client.run_stream("/generate", {"request": "x"}, on_event=seen.append)
    assert result == {"status": "passed"}
    assert seen == ["one", "two"]


def test_run_stream_raises_on_an_error_item():
    response = FakeResponse(lines=as_lines({"type": "error", "message": "boom"}))
    client, _ = client_with(response)
    with pytest.raises(ApiError, match="boom"):
        client.run_stream("/generate", {})


def test_run_stream_needs_a_result():
    response = FakeResponse(lines=as_lines({"type": "event", "text": "only an event"}))
    client, _ = client_with(response)
    with pytest.raises(ApiError, match="without sending a result"):
        client.run_stream("/generate", {})


def test_run_stream_asks_the_server_for_streaming():
    response = FakeResponse(lines=as_lines({"type": "result", "data": {}}))
    client, http = client_with(response)
    client.run_stream("/generate", {"request": "x"})
    method, url, kwargs = http.calls[0]
    assert method == "POST" and url.endswith("/generate")
    assert kwargs["params"] == {"stream": "true"}
    assert kwargs["json"] == {"request": "x"}
    assert kwargs["stream"] is True


def test_stream_http_error_is_raised_before_reading():
    client, _ = client_with(FakeResponse(422, {"detail": "bad request"}))
    with pytest.raises(ApiError, match="bad request"):
        list(client.stream("/generate", {}))