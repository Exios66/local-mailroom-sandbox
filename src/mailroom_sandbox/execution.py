"""One process-wide runtime owner, shared by jobs, direct evals and activation."""

from __future__ import annotations

import contextlib
import functools
import threading

_LOCK = threading.Lock()
_OWNER: tuple[int, str] | None = None


@contextlib.contextmanager
def exclusive_run(run_id: str, *, borrow: bool = False):
    """Refuse overlapping runs; internal eval/activation may borrow their calling thread's claim."""
    global _OWNER
    if borrow and _OWNER is not None and _OWNER[0] == threading.get_ident():
        yield
        return
    if not _LOCK.acquire(blocking=False):
        owner = _OWNER[1] if _OWNER is not None else "another run"
        raise RuntimeError(f"run {owner!r} is executing in this process; {run_id!r} must run in its own "
                           "process (the runtime settings and vendored graph are process-wide)")
    _OWNER = (threading.get_ident(), run_id)
    try:
        yield
    finally:
        _OWNER = None
        _LOCK.release()


def guarded(function):
    """Hold runtime ownership throughout a direct evaluator or activation call."""
    @functools.wraps(function)
    def call(*args, **kwargs):
        with exclusive_run(function.__name__, borrow=True):
            return function(*args, **kwargs)
    return call


def guarded_context(function):
    """Hold ownership across entry, body and restoration of a runtime context manager."""
    @functools.wraps(function)
    @contextlib.contextmanager
    def call(*args, **kwargs):
        with exclusive_run(function.__name__, borrow=True):
            with function(*args, **kwargs) as value:
                yield value
    return call
