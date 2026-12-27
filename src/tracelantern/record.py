"""Write spans to a JSONL file while the agent runs."""

from __future__ import annotations

import contextvars
import functools
import json
import re
import secrets
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

SECRET = re.compile(r"(api[_-]?key|authorization|password|secret|access[_-]?token|refresh[_-]?token|cookie)", re.I)
_current: contextvars.ContextVar[str] = contextvars.ContextVar("span", default="")


def clean(value, limit: int, name: str = ""):
    """Hide values with secret-looking names and shorten long text."""
    if SECRET.search(name):
        return "[hidden]"
    if isinstance(value, dict):
        return {str(k): clean(v, limit, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v, limit) for v in value]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    text = str(value)
    return text if len(text) <= limit else f"{text[:limit]}... ({len(text):,} characters)"


class Handle:
    def __init__(self, id: str):
        self.id, self.data = id, {}

    def set(self, **data) -> None:
        """Add details. Use model, input_tokens and output_tokens for model calls."""
        self.data |= data


class Tracer:
    """Each span is written when it starts and again when it ends, so a crash still leaves a readable trace."""

    def __init__(self, path: str | Path, *, text_limit: int = 2000, clock: Callable[[], float] = time.time):
        self.path, self.limit, self.clock = Path(path), text_limit, clock
        self._lock = threading.Lock()

    def _write(self, record: dict) -> None:
        line = json.dumps(record, ensure_ascii=False)
        with self._lock, self.path.open("a", encoding="utf-8") as file:
            file.write(line + "\n")

    @contextmanager
    def span(self, name: str, kind: str = "step", **data):
        """Time a piece of work. Spans opened inside it become its children, also in async code.

        kind  agent, llm, tool or step
        """
        handle = Handle(secrets.token_hex(6))
        self._write({"event": "start", "id": handle.id, "parent": _current.get(), "name": name, "kind": kind,
                     "at": self.clock(), "data": clean(data, self.limit)})
        token, error = _current.set(handle.id), ""
        try:
            yield handle
        except BaseException as problem:
            error = f"{type(problem).__name__}: {problem}"
            raise
        finally:
            _current.reset(token)
            self._write({"event": "end", "id": handle.id, "at": self.clock(), "error": clean(error, self.limit),
                         "data": clean(handle.data, self.limit)})

    def wrap(self, kind: str = "tool"):
        """Trace every call of a function, with its arguments and result."""
        def add(function: Callable) -> Callable:
            @functools.wraps(function)
            def wrapper(*args, **kwargs):
                with self.span(function.__name__, kind, arguments=[*args, kwargs] if kwargs else list(args)) as span:
                    result = function(*args, **kwargs)
                    span.set(result=result)
                    return result
            return wrapper
        return add

    def carry(self, function: Callable) -> Callable:
        """Keep the parent span when a function runs in another thread."""
        context = contextvars.copy_context()
        return lambda *args, **kwargs: context.copy().run(function, *args, **kwargs)
