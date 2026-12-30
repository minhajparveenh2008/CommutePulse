"""Keeps ready-made JSON answers for a while, so heavy pages open quickly when many phones ask for the same thing."""
from __future__ import annotations

from collections.abc import Callable
import threading
import time

from fastapi import Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

_ANSWERS: dict[tuple, tuple[float, bytes]] = {}
_LOCKS: dict[tuple, threading.Lock] = {}


def cached_json(key: tuple, keep_seconds: float, build: Callable[[], object], **headers: str) -> Response:
    """The stored answer while it is fresh enough, otherwise a new one. Requests for the same key wait for one build."""
    with _LOCKS.setdefault(key, threading.Lock()):
        until, body = _ANSWERS.get(key, (0.0, b""))
        if time.monotonic() >= until:
            body = JSONResponse(jsonable_encoder(build())).body
            _ANSWERS[key] = time.monotonic() + keep_seconds, body
    return Response(body, media_type="application/json", headers={k.replace("_", "-"): v for k, v in headers.items()})
