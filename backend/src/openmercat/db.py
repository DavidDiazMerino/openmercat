from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from time import perf_counter
from typing import Any

import psycopg
from psycopg import Connection
from psycopg.rows import dict_row

from openmercat.settings import settings

_db_time_ms: ContextVar[dict[str, float] | None] = ContextVar(
    "openmercat_db_time_ms",
    default=None,
)


def reset_db_time_ms() -> Token[dict[str, float] | None]:
    return _db_time_ms.set({"total": 0.0})


def restore_db_time_ms(token: Token[dict[str, float] | None]) -> None:
    _db_time_ms.reset(token)


def get_db_time_ms() -> float:
    accumulator = _db_time_ms.get()
    return accumulator["total"] if accumulator is not None else 0.0


def add_db_time_ms(elapsed_ms: float) -> None:
    accumulator = _db_time_ms.get()
    if accumulator is not None:
        accumulator["total"] += elapsed_ms


class TimedConnection:
    def __init__(self, raw: Connection):
        object.__setattr__(self, "_raw", raw)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._raw, name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "_raw":
            object.__setattr__(self, name, value)
            return
        setattr(self._raw, name, value)

    def execute(self, *args: Any, **kwargs: Any) -> Any:
        started_at = perf_counter()
        try:
            return self._raw.execute(*args, **kwargs)
        finally:
            add_db_time_ms((perf_counter() - started_at) * 1000)


@contextmanager
def connect() -> Iterator[Connection]:
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        yield TimedConnection(conn)  # type: ignore[misc]
