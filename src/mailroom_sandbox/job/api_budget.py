"""API token spend: which models bill per token, their price bound, and the run ceiling (SAND-089).

The GPU cap (``job.cost_cap_usd``) estimates Modal container time; it says nothing
about OpenRouter, which bills per token. A run that sends any agent to a token-billed
provider therefore needs its own ceiling, ``job.api_cost_cap_usd``, and a known price
for every such model: an unpriced model would make the ceiling unenforceable.

The running total prices each call at its own model's price tier for that call's prompt
size, with the cached-read and cache-write rates when the provider reports the split.
Where usage detail is missing (no per-call rows, no model, no cache split) it prices at the
highest tier the tokens could reach, the dearest run model and the largest cache-write premium,
so the estimate errs high: the safe direction for a ceiling. Where the provider reported its own
cost, the figure is never below it (a stale price sheet cannot under-count).
"""

from __future__ import annotations

import itertools
import math
import threading
from collections.abc import Iterable, Mapping
from typing import Any

API_PROVIDERS = frozenset({"openrouter"})


def task_agents(lock: Mapping[str, Any]) -> set[str] | None:
    """The agents a run's task calls, or None when it may call any (pipeline and the like).

    A single-agent task calls only that agent, so the profile's other assignments (for
    example the openrouter judge on deepseek) never set the price of a Qwen sorter run.
    """
    task = str(lock.get("task") or "")
    if task == "isolated":
        # The isolated runner always runs the sorter spec, whatever job.task says (job/runner.py).
        return {"sorter"}
    if task == "sorter" or task.endswith("_specialist"):
        return {task}
    return None


def api_models(lock: Mapping[str, Any]) -> list[str]:
    """Token-billed models a locked run (or a lock-shaped spec dump) can call."""
    models: set[str] = set()
    assignments = lock.get("agent_assignments") or {}
    used = task_agents(lock)
    for name, assignment in assignments.items():
        if used is not None and name not in used:
            continue
        if str(assignment.get("provider")) in API_PROVIDERS and assignment.get("model"):
            models.add(str(assignment["model"]))
    agent_models = lock.get("agent_models") or {}
    for name, route in (lock.get("agent_routes") or {}).items():
        if (route or {}).get("provider") in API_PROVIDERS:
            models.add(str(agent_models.get(name) or route.get("model") or ""))
    engine = lock.get("engine") or {}
    if engine.get("kind") in API_PROVIDERS and not assignments:
        models.add(str(engine.get("model") or ""))
    # Reviewer model (e.g. openai/gpt-6-luna-decisions) bills tokens too.
    reviewer = lock.get("reviewer") or {}
    rev_model = reviewer.get("model")
    if rev_model and str(reviewer.get("backend", "")) in ("decisions", "local", "api", "jev"):
        models.add(str(rev_model))
    # The pipeline extraction gate bills the Decisions API whatever the engine is.
    gate = lock.get("extraction_gate") or {}
    if gate.get("model"):
        models.add(str(gate["model"]))
    # So does the decision_slots closed-field resolver.
    resolver = (lock.get("decision_slots") or {}).get("resolver") or {}
    if resolver.get("model"):
        models.add(str(resolver["model"]))
    # And the phase 4 correcting judge, in correct mode (verify mode runs the pipeline's judge model).
    from mailroom_sandbox.correcting_judge import judge_models

    models.update(judge_models(lock.get("judge")))
    return sorted(model for model in models if model)


def spec_api_models(spec: Any) -> list[str]:
    """``api_models`` for an unlocked RunSpec, resolved as preflight would lock it."""
    shaped: dict[str, Any] = {
        "task": spec.task,  # the lock carries it, and task_agents drops agents a single-agent task never calls
        "engine": spec.engine.model_dump(),
        "agent_models": dict(spec.agent_models),
        "agent_routes": {name: route.model_dump() for name, route in spec.agent_routes.items()},
    }
    if getattr(spec, "extraction_gate", None) is not None:
        shaped["extraction_gate"] = {"model": spec.extraction_gate.model}
    slots = getattr(spec, "decision_slots", None)
    if slots is not None and slots.resolver is not None:
        shaped["decision_slots"] = {"resolver": {"model": slots.resolver.model}}
    if getattr(spec, "judge", None) is not None:
        shaped["judge"] = spec.judge.model_dump()
    if spec.agent_routes or spec.agent_knobs or spec.agent_models:
        from mailroom_sandbox.agent_routes import describe

        shaped["agent_assignments"] = describe(spec)
    return api_models(shaped)


def unpriced(models: Iterable[str]) -> list[str]:
    from mailroom_sandbox.job.metrics import token_price

    return [model for model in models if token_price(model) is None]


def price_bound(models: Iterable[str]) -> tuple[float, float]:
    """Highest USD per 1M (input, output) tokens across ``models`` and their price tiers.

    Raises on an unpriced model.
    """
    from mailroom_sandbox.job.metrics import token_price_ceiling

    models = list(models)
    missing = unpriced(models)
    if missing:
        raise ValueError(f"no token price for {', '.join(missing)}")
    prices = [token_price_ceiling(model) for model in models]
    return (max((p[0] for p in prices), default=0.0), max((p[1] for p in prices), default=0.0))


def budget_errors(lock: Mapping[str, Any]) -> list[str]:
    """Why a paid run that bills API tokens may not start (empty when it may)."""
    models = api_models(lock)
    if not models:
        return []
    errors = []
    missing = unpriced(models)
    if missing:
        errors.append(
            f"no token price for {', '.join(missing)}: the API spend ceiling cannot be enforced. "
            "Add the model to SANDBOX_MODEL_PRICES (src/mailroom_sandbox/job/metrics.py) or set both "
            "SANDBOX_TOKEN_PRICE_IN_PER_M and SANDBOX_TOKEN_PRICE_OUT_PER_M "
            "(a missing side is priced at 0 and its tokens are not counted)"
        )
    cap = (lock.get("job") or {}).get("api_cost_cap_usd")
    if not isinstance(cap, (int, float)) or isinstance(cap, bool) or not math.isfinite(cap) or cap <= 0:
        errors.append(
            f"this run bills API tokens ({', '.join(models)}) and needs a finite job.api_cost_cap_usd; "
            "the GPU cost_cap_usd does not limit token spend"
        )
    return errors


def reported_floor(value: Any) -> float:
    """A provider-reported cost as a floor for an estimate (0 when absent or not a finite number)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return 0.0
    return max(0.0, float(value))


def cache_split_known(usage: Mapping[str, Any]) -> bool:
    """Whether a finished document's usage carries its cache split.

    ``usage_capture.usage_from_pipeline`` records ``cache_write_tokens`` (0 included) only when the
    provider notes line up one to one with the counted calls; without it the split is unknown. A
    document with no prompt tokens has nothing to split.
    """
    return "cache_write_tokens" in usage or not float(usage.get("prompt_tokens") or 0)


_HOLD = itertools.count()
#: Below this many dollars a running sum of holds is float residue of adding and subtracting them.
_DUST_USD = 1e-12


def _undust(usd: float) -> float:
    return usd if usd > _DUST_USD else 0.0


class ApiBudget:
    """Running API token spend against ``job.api_cost_cap_usd``.

    Checked between documents (finished-document usage) and, once live tracking starts, before
    every API call (``job.call_guard``): ``add_live`` prices each call as it returns, so a long
    document in flight is bounded too (rb1 R01: two merger documents ran ~140 calls past the
    between-document check).
    """

    def __init__(self, cap_usd: float, usd_per_m_in: float, usd_per_m_out: float, models: list[str]):
        self.cap_usd = float(cap_usd)
        self.usd_per_m_in = float(usd_per_m_in)
        self.usd_per_m_out = float(usd_per_m_out)
        self.models = list(models)
        self.spent_usd = 0.0
        self.documents = 0
        self.live_usd = 0.0  # per-call spend since start_live()
        self.reserved_usd = 0.0  # worst-case cost of requests sent but not yet settled (call_guard)
        self.settling_usd = 0.0  # a success's reservation, held until after_call prices the real usage
        self.unreported_usd = 0.0  # failed requests that may have been billed, charged at their reservation
        self._live_base: float | None = None  # spent_usd when live tracking started
        self._lock = threading.Lock()
        self._reserve_lock = threading.Lock()  # serialises check-and-reserve (try_reserve)
        self.hold_token = next(_HOLD)  # identifies this budget's unpriced successes; never reused

    def _cost(self, prompt_tokens: Any, completion_tokens: Any, calls: Any = 1, model: str | None = None,
              *, cached_tokens: Any = 0, cache_write_tokens: Any = 0) -> float:
        """Price the tokens at the named model's tier for the average call size.

        Unnamed or unpriced, every run model is priced and the dearest wins, so a call is never
        under-counted (a judge model on the run must not re-price every pipeline call, though).
        ``cached_tokens`` and ``cache_write_tokens`` are subsets of the prompt, billed at the tier's
        ``cache_read`` / ``cache_write`` rate when the price sheet has one (else at the prompt rate).
        """
        from mailroom_sandbox.job.metrics import call_cost

        prompt = float(prompt_tokens or 0)
        completion = float(completion_tokens or 0)
        cache = {"cached_tokens": float(cached_tokens or 0), "cache_write_tokens": float(cache_write_tokens or 0)}
        if model:
            own = call_cost(str(model), prompt, completion, calls=int(calls or 1), **cache)
            if own is not None:
                return own
        return self._dearest(prompt, completion, self.models, calls=int(calls or 1), **cache)

    def _dearest(self, prompt: float, completion: float, models: Iterable[str], *, calls: int = 1,
                 cached_tokens: float = 0, cache_write_tokens: float = 0) -> float:
        """The highest price of these tokens among ``models`` (the flat price bound when none is priced)."""
        from mailroom_sandbox.job.metrics import call_cost

        costs = [call_cost(m, prompt, completion, calls=calls, cached_tokens=cached_tokens,
                           cache_write_tokens=cache_write_tokens) for m in models]
        known = [c for c in costs if c is not None]
        return max(known) if known else (prompt * self.usd_per_m_in + completion * self.usd_per_m_out) / 1_000_000

    def _write_premium(self, written: float, models: Iterable[str], prompt_size: float | None = None) -> float:
        """The most a cache write can cost above the prompt rate it was priced at, over ``models``' tiers.

        A cache write can be dearer than fresh input (qwen3.7-flash: $0.038 against $0.03 per 1M), so
        a figure that prices written tokens as input adds this to stay an upper bound. ``prompt_size``,
        when given, is the largest prompt any one call could have had: tiers above it are not reached.
        """
        from mailroom_sandbox.job.metrics import price_sheet

        if written <= 0:
            return 0.0
        delta = 0.0
        for model in models:
            for tier in price_sheet(model) or []:
                if prompt_size is not None and float(tier.get("min_prompt_tokens", 0)) > prompt_size:
                    continue
                if "cache_write" in tier:
                    delta = max(delta, float(tier["cache_write"]) - float(tier["prompt"]))
        return written * delta / 1_000_000

    def add(self, prompt_tokens: Any, completion_tokens: Any, calls: Any = 1) -> None:
        # Totals alone cannot say how the prompt split across calls: price them as one call (its tier
        # is the highest any of the calls could reach), never at the average call's cheaper tier.
        cost = self._cost(prompt_tokens, completion_tokens, 1)
        with self._lock:
            self.spent_usd += cost

    def start_live(self) -> None:
        """Begin per-call tracking from the spend persisted so far (a resume's items included)."""
        with self._lock:
            self._live_base = self.spent_usd
            self.live_usd = 0.0

    def add_live(self, prompt_tokens: Any, completion_tokens: Any, model: str | None = None, *,
                 cached_tokens: Any = 0, cache_write_tokens: Any = 0, reported_usd: float | None = None) -> float:
        """Add one API call's usage as it returns (documents still in flight included); returns its cost.

        ``reported_usd`` is the provider's own cost of the call when it reported one: the figure is
        never below it.
        """
        cost = max(self._cost(prompt_tokens, completion_tokens, 1, model,
                              cached_tokens=cached_tokens, cache_write_tokens=cache_write_tokens),
                   reported_floor(reported_usd))
        with self._lock:
            self.live_usd += cost
        return cost

    def live_total_usd(self) -> float:
        """Spend observed call by call since ``start_live`` on top of the spend before it (0 when off)."""
        with self._lock:
            return 0.0 if self._live_base is None else self._live_base + self.live_usd

    def estimate_call_usd(self, prompt_tokens: float, completion_tokens: float, model: str | None = None, *,
                          cached_tokens: float = 0, cache_write_tokens: float = 0) -> float:
        """The cost of one call of this size at ``model``'s tier, else the dearest model's (``call_guard``)."""
        return self._cost(prompt_tokens, completion_tokens, 1, model,
                          cached_tokens=cached_tokens, cache_write_tokens=cache_write_tokens)

    def _usage_cost(self, usage: Mapping[str, Any]) -> float:
        """A finished document's cost, never under its bill.

        With ``call_usage`` (one row per call, with its cache split when the provider reported one)
        each call is priced at its own tier and cache rates; a row does not name its model, so on a
        document with several models a row takes the dearest of them. That figure is capped by the
        per-slot bound (``_slot_bound``), which is also the figure when there are no rows.

        A slot with calls but no model name could have run on any run model, so the rows are then
        priced at the dearest of the run's models too. Without the cache split (the provider notes
        did not line up with the calls, or an older item) every prompt token may have been a cache
        write, so the write premium applies to the whole prompt. ``reported_cost_usd``, the
        provider's own bill, is a floor.
        """
        slots = usage.get("usage_by_agent")
        slots = slots if isinstance(slots, Mapping) else {}
        doc_models = sorted({str(m) for slot in slots.values() if isinstance(slot, Mapping)
                             for m in slot.get("models") or [] if m})
        unnamed = any(isinstance(slot, Mapping) and slot.get("calls") and not any(slot.get("models") or [])
                      for slot in slots.values())
        row_models = sorted(set(doc_models) | set(self.models)) if unnamed else doc_models
        bound = self._slot_bound(usage, slots, doc_models)
        rows = self._rows_cost(usage, row_models, split_known=cache_split_known(usage))
        estimate = bound if rows is None else min(bound, rows)
        return max(estimate, reported_floor(usage.get("reported_cost_usd")))

    def _slot_bound(self, usage: Mapping[str, Any], slots: Mapping[str, Any], doc_models: list[str]) -> float:
        """Each ``usage_by_agent`` slot at its own model, the rest at the dearest: an upper bound.

        Totals do not say how a slot's prompt split across calls, so a slot is priced at the tier its
        whole prompt reaches (the highest any one of its calls could reach), not the average call's:
        two judge calls of 50k and 10k prompt tokens averaged to the base tier and came out 2.85x under
        the bill. Cached tokens are priced as input (never below their cache rate) and cache writes add
        the largest write premium of the document's models.
        """
        prompt, completion = float(usage.get("prompt_tokens") or 0), float(usage.get("completion_tokens") or 0)
        total, p_left, c_left = 0.0, prompt, completion
        for slot in slots.values():
            if not isinstance(slot, Mapping) or not slot.get("calls"):
                continue
            models = slot.get("models") or []
            sp, sc = float(slot.get("prompt_tokens") or 0), float(slot.get("completion_tokens") or 0)
            total += self._cost(sp, sc, 1, models[0] if len(models) == 1 else None)
            p_left, c_left = p_left - sp, c_left - sc
        if p_left > 0 or c_left > 0:  # tokens no slot attributes: never left unpriced
            total += self._cost(max(p_left, 0.0), max(c_left, 0.0), 1)
        # Without the split, any prompt token may have been written to the cache. The whole prompt is
        # the largest any one call could have had, so no tier above it is reached.
        written = float(usage.get("cache_write_tokens") or 0) if cache_split_known(usage) else prompt
        return total + self._write_premium(written, sorted(set(doc_models) | set(self.models)), prompt)

    def _rows_cost(self, usage: Mapping[str, Any], doc_models: list[str], *, split_known: bool = True) -> float | None:
        """``call_usage`` priced row by row (None without rows); tokens the rows miss at the dearest.

        Without the cache split (``split_known`` False) a row's whole prompt is priced as a cache
        write at its own tier, the dearest it could have been.
        """
        rows = usage.get("call_usage")
        if not isinstance(rows, list) or not rows:
            return None
        from mailroom_sandbox.job.metrics import _pair_numbers

        models = doc_models or self.models
        total, p_rows, c_rows = 0.0, 0.0, 0.0
        for row in rows:
            if not isinstance(row, (list, tuple)) or not row:
                return None
            try:
                prompt, completion, cached, written = _pair_numbers(row)
            except (TypeError, ValueError):
                return None
            if not split_known and not (cached or written):
                written = prompt
            total += (self._cost(prompt, completion, 1, models[0], cached_tokens=cached, cache_write_tokens=written)
                      if len(models) == 1 else
                      self._dearest(prompt, completion, models, cached_tokens=cached, cache_write_tokens=written))
            p_rows, c_rows = p_rows + prompt, c_rows + completion
        p_left = float(usage.get("prompt_tokens") or 0) - p_rows
        c_left = float(usage.get("completion_tokens") or 0) - c_rows
        if p_left > 0 or c_left > 0:  # calls the rows do not list: one call at the dearest, never dropped
            unlisted = max(p_left, 0.0)
            total += self._dearest(unlisted, max(c_left, 0.0), models,
                                   cache_write_tokens=0.0 if split_known else unlisted)
        return total

    def reserve(self, usd: float) -> None:
        """Hold ``usd`` against the cap while a request is in flight."""
        with self._lock:
            self.reserved_usd += max(0.0, float(usd))

    def try_reserve(self, usd: float) -> str | None:
        """Check the cap with ``usd`` more and reserve it, as one step: why it is refused, or None.

        Concurrent requests cannot all pass the check before any of them reserves.
        """
        with self._reserve_lock:
            reason = self.exceeded(extra_usd=usd)
            if reason is None:
                self.reserve(usd)
            return reason

    def release(self, usd: float) -> None:
        """Drop a settled request's reservation (never below zero)."""
        with self._lock:
            self.reserved_usd = max(0.0, self.reserved_usd - max(0.0, float(usd)))

    def release_to_settling(self, usd: float) -> None:
        """Move a finished success's reservation onto ``settling_usd`` until its usage is priced.

        The cap still counts it. Releasing first and pricing later lets another request pass in the gap.
        """
        usd = max(0.0, float(usd))
        with self._reserve_lock:
            with self._lock:
                self.reserved_usd = max(0.0, self.reserved_usd - usd)
                self.settling_usd += usd

    def price_settling(self, reserved_usd: float, cost: float) -> float:
        """Replace one success's held reservation with the priced cost of its usage. Returns that cost."""
        reserved_usd = max(0.0, float(reserved_usd))
        cost = max(0.0, float(cost))
        with self._reserve_lock:
            with self._lock:
                self.settling_usd = _undust(self.settling_usd - reserved_usd)
                self.live_usd += cost
        return cost

    def release_settling(self, usd: float) -> None:
        """Drop held success reservations that nothing priced (``call_guard`` at the end of their scope)."""
        usd = max(0.0, float(usd))
        with self._reserve_lock:
            with self._lock:
                self.settling_usd = _undust(self.settling_usd - usd)

    def settle_billed(self, usd: float) -> None:
        """Drop a reservation and charge it, as one step (a failure the provider may have billed)."""
        usd = max(0.0, float(usd))
        with self._reserve_lock:
            with self._lock:
                self.reserved_usd = max(0.0, self.reserved_usd - usd)
                self.live_usd += usd
                self.unreported_usd += usd

    def release_unbilled(self, usd: float) -> None:
        """Drop a reservation the provider did not bill (HTTP 4xx, or the request never connected)."""
        usd = max(0.0, float(usd))
        with self._reserve_lock:
            with self._lock:
                self.reserved_usd = max(0.0, self.reserved_usd - usd)

    def charge_unreported(self, usd: float) -> None:
        """Charge a request that failed without usage but may have been billed (its reservation)."""
        usd = max(0.0, float(usd))
        with self._lock:
            self.live_usd += usd
            self.unreported_usd += usd

    def add_usage(self, usage: Mapping[str, Any] | None) -> None:
        """Add one finished (or failed) document's token usage, or a persisted unreported charge."""
        usage = usage or {}
        if usage.get("kind") == "unreported_charge":  # UNREPORTED_CHARGE_EVENT: spend, not a document
            with self._lock:
                self.spent_usd += max(0.0, float(usage.get("unreported_usd") or 0.0))
            return
        cost = self._usage_cost(usage)
        with self._lock:
            self.spent_usd += cost
            self.documents += 1

    def projected_usd(self, in_flight: int = 0) -> float:
        """Spend so far plus ``in_flight`` unfinished documents at the mean cost per finished document."""
        with self._lock:
            mean = self.spent_usd / self.documents if self.documents else 0.0
            return self.spent_usd + max(0, int(in_flight)) * mean

    def exceeded(self, in_flight: int = 0, extra_usd: float = 0.0) -> str | None:
        """Why no further document may start, or None.

        ``in_flight`` documents have started but not finished: their spend is not in the total yet,
        so concurrent runs count each at the mean finished-document cost. Requests in flight hold their
        reservation (``reserved_usd``), a success not yet priced holds ``settling_usd``, and ``extra_usd``
        is the next request's own estimate.
        """
        # Per-call spend bounds documents still running; the projection covers the rest.
        with self._lock:
            reserved = self.reserved_usd
            settling = self.settling_usd
        projected = max(self.projected_usd(in_flight),
                        self.live_total_usd() + reserved + settling + max(0.0, extra_usd))
        if projected >= self.cap_usd:
            pending = f", {in_flight} in flight" if in_flight else ""
            if reserved:
                pending += f", ${reserved:.4f} reserved"
            if settling:
                pending += f", ${settling:.4f} awaiting price"
            if extra_usd:
                pending += f", next call est ${extra_usd:.4f}"
            return (f"api_cost_cap_usd={self.cap_usd} reached (est_api_usd={projected:.4f}{pending} "
                    f"at ${self.usd_per_m_in}/${self.usd_per_m_out} per 1M tokens) — aborting to protect spend")
        return None

    def check(self, prefix: str = "", in_flight: int = 0) -> None:
        """Raise when the cap is reached, counting ``in_flight`` documents (see ``exceeded``)."""
        reason = self.exceeded(in_flight)
        if reason:
            raise RuntimeError(prefix + reason)


FAILED_USAGE_EVENT = "api_usage_of_failed_document"
#: A resume re-ran (and re-billed) a document an earlier attempt had already persisted as an item.
RERUN_USAGE_EVENT = "api_usage_of_rerun_document"
#: Requests that failed without usage but may have been billed (call_guard), charged at their reservation.
UNREPORTED_CHARGE_EVENT = "api_unreported_charge"


def usage_records(store: Any) -> list[dict[str, Any]]:
    """Every persisted item, plus each paid call without an item row: a document that raised, a resumed
    re-run, an unreported charge."""
    extra = [event.get("detail") or {} for event in store.events()
             if event.get("event") in (FAILED_USAGE_EVENT, RERUN_USAGE_EVENT, UNREPORTED_CHARGE_EVENT)]
    return [*store.load_items(), *extra]


def budget_for(lock: Mapping[str, Any], items: Iterable[Mapping[str, Any]] = ()) -> ApiBudget | None:
    """The run's API budget, seeded with tokens already spent by persisted items (resume)."""
    job = lock.get("job") or {}
    cap = job.get("api_cost_cap_usd")
    models = api_models(lock)
    if job.get("mock", False) or not models or not isinstance(cap, (int, float)) or cap <= 0:
        return None
    price_in, price_out = price_bound(models)
    budget = ApiBudget(cap, price_in, price_out, models)
    for item in items:
        budget.add_usage(item)
    return budget


def spend_estimate(lock: Mapping[str, Any], items: Iterable[Mapping[str, Any]]) -> dict[str, Any] | None:
    """Estimated API token spend of persisted items at the run's price bound (None: no priced API model)."""
    models = api_models(lock)
    if not models or unpriced(models):
        return None
    price_in, price_out = price_bound(models)
    budget = ApiBudget(float("inf"), price_in, price_out, models)
    for item in items:
        budget.add_usage(item)
    return {"est_api_usd": round(budget.spent_usd, 6), "usd_per_million_tokens": [price_in, price_out],
            "models": models, "basis": "observed tokens at each call's price tier, the highest API model price"}
