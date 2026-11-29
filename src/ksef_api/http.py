"""HTTP transport behind a Protocol so the KSeF flows are unit-tested against canned responses."""

from __future__ import annotations

import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass
from typing import Any, Protocol


class TransportError(ValueError):
    """DNS, TLS, timeout: the request never produced an HTTP response."""


@dataclass(frozen=True)
class Request:
    method: str
    url: str
    bearer: str | None = None
    json: Any = None


@dataclass(frozen=True)
class Response:
    status: int
    body: str

    def is_success(self) -> bool:
        return 200 <= self.status < 300


class Transport(Protocol):
    def send(self, request: Request) -> Response:
        """Raises `TransportError` only for transport failures; HTTP errors come back as a `Response`."""
        ...


class UrllibTransport:
    """The real thing (stdlib only). Never constructed by tests."""

    def __init__(self, timeout: float = 60.0, user_agent: str = "ksef-cli/0.2.0") -> None:
        self.timeout = timeout
        self.user_agent = user_agent

    def send(self, request: Request) -> Response:
        import json as jsonlib

        headers = {"Accept": "application/json, application/xml", "User-Agent": self.user_agent}
        data = None
        if request.bearer is not None:
            headers["Authorization"] = f"Bearer {request.bearer}"
        if request.json is not None:
            headers["Content-Type"] = "application/json"
            data = jsonlib.dumps(request.json).encode()
        call = urllib.request.Request(request.url, data=data, headers=headers, method=request.method)
        try:
            with urllib.request.urlopen(call, timeout=self.timeout) as reply:
                return Response(reply.status, reply.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as e:
            return Response(e.code, e.read().decode("utf-8", errors="replace"))
        except (urllib.error.URLError, OSError) as e:
            raise TransportError(f"{request.method} {request.url}: {e}") from None


class FakeTransport:
    """Replays queued responses in order and records every request. For tests; touches no network."""

    def __init__(self, replies: list[tuple[int, str]] | None = None) -> None:
        self.replies: deque[Response] = deque(Response(s, b) for s, b in replies or [])
        self.requests: list[Request] = []

    def send(self, request: Request) -> Response:
        self.requests.append(request)
        if not self.replies:
            raise TransportError(f"unexpected request {request.method} {request.url}")
        return self.replies.popleft()

    def paths(self) -> list[str]:
        return [f"{r.method} {r.url.split('/v2', 1)[1] if '/v2' in r.url else r.url}" for r in self.requests]
