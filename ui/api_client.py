"""Talks to the FastAPI backend. Contains no Streamlit code, so it can be tested."""

import json
from collections.abc import Callable, Iterator

import requests

DEFAULT_URL = "http://127.0.0.1:8000"
CONNECT_TIMEOUT = 5
READ_TIMEOUT = 600
STREAM_READ_TIMEOUT = 120  # the server sends a ping every 15 seconds


class ApiError(Exception):
    """A problem talking to the backend, with a message that is safe to show to the user."""


def format_error_detail(detail) -> str:
    """Turn the 'detail' of an error response (text or a list of validation errors) into text."""
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        parts = []
        for item in detail:
            if isinstance(item, dict):
                location = [str(p) for p in item.get("loc", []) if p != "body"]
                message = item.get("msg", "invalid value")
                parts.append(f"{location[-1]}: {message}" if location else message)
            else:
                parts.append(str(item))
        return "; ".join(parts) or "The request was not valid."
    if detail is None:
        return "The backend reported an error."
    return str(detail)


class ApiClient:
    def __init__(self, base_url: str = DEFAULT_URL, http=None) -> None:
        self.base_url = base_url.rstrip("/")
        self.http = http or requests.Session()

    # ------------------------------------------------------------------
    def _request(self, method: str, path: str, **kwargs):
        try:
            return self.http.request(method, self.base_url + path, **kwargs)
        except requests.ConnectionError as exc:
            raise ApiError(
                f"Cannot reach the backend at {self.base_url}. Is it running?"
            ) from exc
        except requests.Timeout as exc:
            raise ApiError("The backend took too long to answer.") from exc
        except requests.RequestException as exc:
            raise ApiError(f"The request failed: {exc}") from exc

    @staticmethod
    def _check(response) -> None:
        if response.status_code < 400:
            return
        try:
            detail = response.json().get("detail")
        except (ValueError, AttributeError):
            detail = None
        if detail:
            raise ApiError(format_error_detail(detail))
        raise ApiError(f"The backend answered with HTTP {response.status_code}.")

    def _json(self, method: str, path: str, **kwargs):
        response = self._request(
            method, path, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), **kwargs
        )
        try:
            self._check(response)
            if response.status_code == 204:
                return None
            return response.json()
        except ValueError as exc:
            raise ApiError("The backend returned an unreadable answer.") from exc
        finally:
            response.close()

    # ------------------------------------------------------------------
    def health(self) -> dict | None:
        """The backend's health report, or None when the backend cannot be reached."""
        try:
            return self._json("GET", "/health")
        except ApiError:
            return None

    def list_sessions(self, limit: int = 50) -> list[dict]:
        return self._json("GET", "/sessions", params={"limit": limit})

    def get_session(self, session_id: int) -> dict:
        return self._json("GET", f"/sessions/{session_id}")

    def delete_session(self, session_id: int) -> None:
        self._json("DELETE", f"/sessions/{session_id}")

    def undo(self, session_id: int) -> dict:
        return self._json("POST", f"/sessions/{session_id}/undo")

    def post_json(self, path: str, payload: dict) -> dict:
        return self._json("POST", path, json=payload)

    # ------------------------------------------------------------------
    def stream(self, path: str, payload: dict) -> Iterator[dict]:
        """POST with live progress. Yields one dict per line sent by the backend."""
        response = self._request(
            "POST",
            path,
            params={"stream": "true"},
            json=payload,
            stream=True,
            timeout=(CONNECT_TIMEOUT, STREAM_READ_TIMEOUT),
        )
        try:
            self._check(response)
            response.encoding = "utf-8"
            for line in response.iter_lines(decode_unicode=True):
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except ValueError:
                    continue
        except requests.RequestException as exc:
            raise ApiError("The connection to the backend was lost.") from exc
        finally:
            response.close()

    def run_stream(
        self, path: str, payload: dict, on_event: Callable[[str], None] | None = None
    ) -> dict:
        """Run a long job, report each event as it arrives, and return the final result."""
        result = None
        for item in self.stream(path, payload):
            kind = item.get("type")
            if kind == "event":
                if on_event:
                    on_event(item.get("text", ""))
            elif kind == "result":
                result = item.get("data")
            elif kind == "error":
                raise ApiError(item.get("message") or "The backend reported an error.")
        if result is None:
            raise ApiError("The backend finished without sending a result.")
        return result