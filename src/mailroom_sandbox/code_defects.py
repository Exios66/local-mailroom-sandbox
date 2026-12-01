"""Code defects: harness or pipeline bugs that must stop a run, never score as a model outcome.

``ab-contracts-condensed-rc11-v1arm`` failed all 30 documents on
``TypeError: _SpecialistBase.extract() got an unexpected keyword argument 'handoff_context'``. The
isolated runner caught it only because every row failed. In the pipeline the same defect is quieter:
each vendored node turns a non-transient exception into a parse error or a park, so a call-signature
bug reads as a model that cannot extract, and the review rate absorbs it.

A code defect here is an exception no model answer or provider response can cause: a call that does
not match its function's signature, a missing name or import, an unimplemented path. Other
exceptions (a ``KeyError`` on a malformed answer, a JSON error, a provider error) keep their current
handling. Each defect is recorded in a run-scoped registry when it is seen, including where a caller
swallows it (``graph.decision_points`` turns any exception into an ``invalid`` outcome), and the
runners stop starting documents once one is recorded and fail the run, naming it (HF-056 and
``eval.runners``).
"""

from __future__ import annotations

import re
import threading
import traceback
from typing import Any

#: Exception types that only code can raise.
DEFECT_TYPES: tuple[type[BaseException], ...] = (NameError, ImportError, NotImplementedError, SyntaxError)
#: ``TypeError`` messages of a call that does not match the callee's signature, Python functions and
#: built-ins alike (``list.append() takes exactly one argument (2 given)``, ``pop expected at most 1
#: argument, got 3``, ``list.append() takes no keyword arguments``).
_SIGNATURE = re.compile(
    r"unexpected keyword argument"
    r"|missing \d+ required (?:positional|keyword-only) arguments?"
    r"|takes (?:from \d+ to )?\d+ positional arguments? but \d+ (?:were|was) given"
    r"|takes no (?:keyword )?arguments"
    r"|takes (?:exactly|at least|at most) \w+ (?:positional )?arguments? \(\d+ given\)"
    r"|expected (?:at (?:least|most) )?\d+ arguments?, got \d+"
    r"|got multiple values for (?:keyword )?argument"
    r"|got some positional-only arguments passed as keyword arguments"
)


class CodeDefect(RuntimeError):
    """A code defect raised past the vendored handlers; ``__cause__`` is the original exception."""


def is_defect(exc: BaseException) -> bool:
    """Whether ``exc`` (or the ``CodeDefect`` that wraps one) is a code defect."""
    if isinstance(exc, CodeDefect):
        return True
    if isinstance(exc, DEFECT_TYPES):
        return True
    return isinstance(exc, TypeError) and bool(_SIGNATURE.search(str(exc)))


def describe(exc: BaseException) -> str:
    """``Type: message (at file:line in function)`` for the innermost frame of ``exc``."""
    original = exc.__cause__ if isinstance(exc, CodeDefect) and exc.__cause__ is not None else exc
    where = ""
    frames = traceback.extract_tb(original.__traceback__) if original.__traceback__ else []
    if frames:
        last = frames[-1]
        where = f" (at {last.filename.rsplit('/', 1)[-1]}:{last.lineno} in {last.name})"
    return f"{type(original).__name__}: {str(original)[:300]}{where}"


_lock = threading.Lock()
_seen: list[str] = []


def reset() -> None:
    """Forget recorded defects (each runner calls it when a run starts)."""
    with _lock:
        _seen.clear()


def record(exc: BaseException) -> CodeDefect:
    """Record ``exc`` once and return the ``CodeDefect`` to raise for it."""
    if isinstance(exc, CodeDefect):
        return exc
    text = describe(exc)
    with _lock:
        if text not in _seen:
            _seen.append(text)
    defect = CodeDefect(text)
    defect.__cause__ = exc
    return defect


def recorded() -> list[str]:
    """The defects recorded since the last :func:`reset`, first seen first."""
    with _lock:
        return list(_seen)


def raise_if_recorded(prefix: str) -> None:
    """Raise a ``CodeDefect`` naming the first recorded defect, if any."""
    seen = recorded()
    if seen:
        more = f" (+{len(seen) - 1} more)" if len(seen) > 1 else ""
        raise CodeDefect(f"{prefix}code defect {seen[0]}{more}; fix the code before rerunning these "
                         "documents (a model or provider did not cause it)")


def guard_transient(original: Any) -> Any:
    """``llm.retry.is_transient_error`` that raises a recorded ``CodeDefect`` for a code defect (HF-056)."""

    def is_transient_error(exc: Exception) -> bool:
        if is_defect(exc):
            raise record(exc)
        return original(exc)

    return is_transient_error
