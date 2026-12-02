"""Taxonomy overlay + OpenRouter→local model map.

Mailroom's ``pipeline.config.CONFIG_PATH`` is hardcoded to the installed
package. The sandbox deep-merges a local overlay, rewrites every agent's
provider/model for the active profile, writes the result under
``data/runtime/taxonomy.yaml``, and monkeypatches CONFIG_PATH onto that file.
"""

from __future__ import annotations

import hashlib
import logging
import os
import threading
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

import yaml

from mailroom_sandbox.paths import config_dir, profiles_dir, runtime_dir

_log = logging.getLogger("mailroom_sandbox.overlay")

_MAP_WARNED: set[str] = set()

_DENSE_QWEN3_8B = "Qwen/Qwen3-8B"


def resolve_served_vllm_model(explicit: str | None = None) -> str | None:
    """OpenAI ``model`` id the live vLLM process actually serves.

    Prefer an explicit run/CLI pin, then ``VLLM_MODEL`` / ``MODAL_VLLM_MODEL``.
    An AWQ (or other) deploy 404s if the client still posts the profile
    default dense id ``Qwen/Qwen3-8B``.
    """
    for cand in (explicit, os.environ.get("VLLM_MODEL"), os.environ.get("MODAL_VLLM_MODEL")):
        if cand and str(cand).strip():
            return str(cand).strip()
    return None


def _default_vllm_ids() -> set[str]:
    """Ids a champion remap may hold before a pin: the frozen dense Qwen3-8B and
    the current models.yaml vLLM default (SAND-077: Qwen/Qwen3.5-9B)."""
    default = (load_model_map().get("defaults") or {}).get("vllm")
    return {_DENSE_QWEN3_8B, *([str(default)] if default else [])}


def pin_served_vllm_ids(taxonomy: dict, served: str | None) -> dict:
    """Force every vLLM agent + champion remap onto the served HF id."""
    if not served:
        return taxonomy
    served = str(served).strip()
    if not served:
        return taxonomy
    agents = taxonomy.get("agents") or {}
    for agent in agents.values():
        if isinstance(agent, dict) and str(agent.get("provider") or "") == "vllm":
            agent["model"] = served
    mapping = taxonomy.setdefault("vllm_model_map", {})
    if isinstance(mapping, dict):
        defaults = _default_vllm_ids() - {served}
        for key, val in list(mapping.items()):
            if val in defaults:
                mapping[key] = served
        for default_id in sorted(defaults):
            mapping[default_id] = served
    return taxonomy


def deep_merge(base: Any, overlay: Any) -> Any:
    """Recursive dict merge; overlay wins. Non-dicts replace."""
    if not isinstance(base, dict) or not isinstance(overlay, dict):
        return deepcopy(overlay)
    out = deepcopy(base)
    for key, value in overlay.items():
        if key in out and isinstance(out[key], dict) and isinstance(value, dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = deepcopy(value)
    return out


# Parsed YAML keyed by the file's content digest. Preflight, budget advice and
# route description re-read the same taxonomy and model files hundreds of times
# per command; parsing dominated their runtime. Keying on content (not mtime)
# means an edited file is always re-parsed; callers get a deep copy, so
# mutating the result never leaks into the cache.
_YAML_CACHE: dict[bytes, Any] = {}
_YAML_CACHE_MAX = 256


def load_yaml(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"Missing YAML: {path}")
    raw = path.read_bytes()
    key = hashlib.blake2b(raw, digest_size=20).digest()
    data = _YAML_CACHE.get(key)
    if data is None:  # one lookup: a concurrent clear() can't KeyError here
        data = yaml.safe_load(raw.decode("utf-8")) or {}
        if len(_YAML_CACHE) >= _YAML_CACHE_MAX:
            _YAML_CACHE.clear()
        _YAML_CACHE[key] = data
    if not isinstance(data, dict):
        raise ValueError(f"Expected mapping in {path}")
    return deepcopy(data)


def load_model_map() -> dict:
    return load_yaml(config_dir() / "models.yaml")


class UnknownNameError(FileNotFoundError):
    """A profile or prompt variant name with no config file: an operator typo, not a missing tool."""


class UnknownProfileError(UnknownNameError):
    """No ``config/profiles/<name>.yaml``."""


def load_profile(name: str) -> dict:
    if name == "default":
        from mailroom_sandbox.providers import resolve_profile_name

        name = resolve_profile_name(name)
    path = profiles_dir() / f"{name}.yaml"
    if not path.is_file():
        available = sorted(p.stem for p in profiles_dir().glob("*.yaml"))
        raise UnknownProfileError(f"Unknown profile {name!r}. Available: {available}, or 'default' for the active default")
    profile = load_yaml(path)
    profile.setdefault("name", name)
    return profile


def list_profiles() -> list[str]:
    return sorted(p.stem for p in profiles_dir().glob("*.yaml"))


_PACKAGED_ATTR = "_sandbox_packaged_config_path"


def mailroom_taxonomy_path() -> Path:
    """Shipped mailroom taxonomy: installed package, then vendored base."""
    try:
        import pipeline.config as cfg  # type: ignore

        # Once patch_mailroom_config has run, CONFIG_PATH is the runtime YAML;
        # merging onto it would carry the last run's pins into this one.
        packaged = Path(getattr(cfg, _PACKAGED_ATTR, cfg.CONFIG_PATH))
        if packaged.is_file():
            return packaged
    except Exception as exc:
        _log.warning(
            "installed mailroom pipeline.config could not be read — falling back "
            "to the vendored base taxonomy (an install-broken family import would "
            "otherwise silently change what this run uses)",
            exc_info=exc,
        )
    vendored = config_dir() / "mailroom.taxonomy.base.yaml"
    if vendored.is_file():
        return vendored
    raise FileNotFoundError(
        "Could not locate mailroom taxonomy.yaml. Run `sandbox fetch-deps` "
        "to refresh the tracked vendor snapshot."
    )


def map_model(openrouter_id: str, serving: str, model_map: dict | None = None) -> str:
    """Map an OpenRouter champion id onto a local serving tag."""
    model_map = model_map or load_model_map()
    entry = (model_map.get("map") or {}).get(openrouter_id) or {}
    if serving in entry:
        return str(entry[serving])
    defaults = model_map.get("defaults") or {}
    if serving in defaults:
        return str(defaults[serving])
    key = f"{openrouter_id}/{serving}"
    if key not in _MAP_WARNED:
        _MAP_WARNED.add(key)
        _log.warning(
            "model id %r has no models.yaml map entry for serving family %r — "
            "passing the id through unchanged; a foreign id will 404 at the "
            "provider (add a row to config/models.yaml)",
            openrouter_id,
            serving,
        )
    return openrouter_id


def serving_family(profile: dict) -> str:
    """Which column of models.yaml this profile uses (ollama/vllm/llamacpp/...)."""
    name = str(profile.get("name") or profile.get("provider") or "ollama")
    if name in {"vllm-local", "modal-vllm", "vllm-remote", "vllm"}:
        return "vllm"
    if name in {"llamacpp"}:
        return "llamacpp"
    if name in {"lmstudio"}:
        return "lmstudio"
    if name in {"openrouter"}:
        return "openrouter"
    return "ollama"


AGENT_CONFIG_KEYS = (
    "provider",
    "model",
    "temperature",
    "max_tokens",
    "max_input_chars",
    "reasoning_effort",
)


def parse_agent_models(specs: list[str] | None) -> dict[str, str]:
    """Parse repeatable CLI ``NAME=tag`` specs into an agent→model map."""
    out: dict[str, str] = {}
    for spec in specs or []:
        if "=" not in spec:
            raise ValueError(f"Expected NAME=model, got {spec!r}")
        name, model = spec.split("=", 1)
        name, model = name.strip(), model.strip()
        if not name or not model:
            raise ValueError(f"Expected NAME=model, got {spec!r}")
        out[name] = model
    return out


def apply_agent_overrides(taxonomy: dict, overrides: dict | None, *, keys: tuple[str, ...] | None = None) -> dict:
    """Copy selected agent knobs onto the merged taxonomy (missing keys skipped)."""
    if not overrides:
        return taxonomy
    allowed = keys or AGENT_CONFIG_KEYS
    out = deepcopy(taxonomy)
    agents = out.setdefault("agents", {})
    for name, patch in overrides.items():
        if not isinstance(patch, dict):
            continue
        target = agents.setdefault(name, {})
        if not isinstance(target, dict):
            continue
        for key in allowed:
            if key in patch and patch[key] is not None:
                target[key] = deepcopy(patch[key])
    return out


def apply_agent_models(taxonomy: dict, agent_models: dict[str, str] | None) -> dict:
    """Surgical per-agent model tags (CLI ``--agent-model``). Wins last."""
    if not agent_models:
        return taxonomy
    out = deepcopy(taxonomy)
    agents = out.setdefault("agents", {})
    for name, model in agent_models.items():
        target = agents.setdefault(name, {})
        if isinstance(target, dict):
            target["model"] = model
    return out


def rewrite_agents(taxonomy: dict, profile: dict, *, model_override: str | None = None) -> dict:
    """Set every agent's provider + model from the profile (judge may differ)."""
    out = deepcopy(taxonomy)
    agents = out.setdefault("agents", {})
    provider = profile.get("provider") or "ollama"
    default_model = model_override or profile.get("default_model")
    judge_model = profile.get("judge_model") or default_model
    family = serving_family(profile)
    model_map = load_model_map()
    for name, agent in agents.items():
        if not isinstance(agent, dict):
            continue
        original = agent.get("model") or ""
        agent["provider"] = provider
        if name == "judge":
            mapped = map_model(original, family, model_map) if original else judge_model
            agent["model"] = judge_model or mapped
        else:
            mapped = map_model(original, family, model_map) if original else default_model
            agent["model"] = model_override or mapped or default_model
    return out


def _fit_routes(agent_routes: Mapping[str, Any] | None, agent_models: Mapping[str, str] | None) -> dict[str, dict]:
    """Each routed/overridden agent's final provider + model, for context fitting."""
    out: dict[str, dict] = {}
    for name, route in (agent_routes or {}).items():
        get = route.get if isinstance(route, Mapping) else (lambda k, _r=route: getattr(_r, k, None))
        out[name] = {"provider": get("provider"), "model": get("model")}
    for name, model in (agent_models or {}).items():
        out.setdefault(name, {})["model"] = model
    return out


def build_merged_taxonomy(
    profile: dict,
    *,
    model_override: str | None = None,
    extra_overlay: dict | None = None,
    agent_models: dict[str, str] | None = None,
    agent_knobs: dict | None = None,
    agent_routes: Mapping[str, Any] | None = None,
) -> dict:
    from mailroom_sandbox.components import load_components, routing_overlay
    from mailroom_sandbox.context_fit import apply_context_fit

    base = load_yaml(mailroom_taxonomy_path())
    overlay = load_yaml(config_dir() / "taxonomy.overlay.yaml")
    merged = deep_merge(base, overlay)
    merged = deep_merge(merged, routing_overlay(load_components()))
    if extra_overlay:
        merged = deep_merge(merged, extra_overlay)
    merged = rewrite_agents(merged, profile, model_override=model_override)
    # Overlay agent knobs (temp / tokens / optional model) win after rewrite.
    merged = apply_agent_overrides(merged, overlay.get("agents") or {})
    # The overlay budgets fit a 16k-token L4 window; agents on a long-context API
    # route get budgets sized to their model's real context, so whole documents
    # go in one call instead of 16k-shaped chunks. Local/Modal routes are left
    # alone. Run knobs below still win. A run ``max_tokens`` goes in first so the
    # fit reserves that output allowance instead of the overlay's.
    merged = apply_agent_overrides(merged, agent_knobs, keys=("max_tokens",))
    pinned = {str(name) for name, knob in (agent_knobs or {}).items()
              if isinstance(knob, dict) and knob.get("max_tokens") is not None}
    # A run ``max_input_chars`` is applied below; the fit raises an output cap only when the
    # model's window still holds that input beside it.
    run_inputs = {str(name): int(knob["max_input_chars"]) for name, knob in (agent_knobs or {}).items()
                  if isinstance(knob, dict) and knob.get("max_input_chars") is not None}
    merged = apply_context_fit(merged, agent_routes=_fit_routes(agent_routes, agent_models),
                               pinned_output=pinned, run_inputs=run_inputs)
    # SAND-019: run-scoped generation-budget knobs (e.g. a 32768-window AWQ run
    # that needs more decode tokens than the bf16-safe 16384 overlay allows) win
    # last, after the profile's global overlay. Keeps the default overlay
    # context-fit for 16384 while letting one run widen its own budget.
    merged = apply_agent_overrides(merged, agent_knobs)
    # CLI --agent-model is surgical and always wins last.
    served = resolve_served_vllm_model(model_override)
    if served and serving_family(profile) == "vllm":
        pin_served_vllm_ids(merged, served)
    merged = apply_agent_models(merged, agent_models)
    return merged


def write_runtime_taxonomy(taxonomy: dict, dest: Path | None = None) -> Path:
    """Write the runtime taxonomy atomically: a reader sees the old file or the new one, never a
    torn write. Two processes truncating and writing the same path in place left NUL-filled
    holes that another process then failed to parse."""
    dest = dest or (runtime_dir() / "taxonomy.yaml")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with tmp.open("w", encoding="utf-8") as fh:
            yaml.safe_dump(taxonomy, fh, default_flow_style=False, sort_keys=False, allow_unicode=True)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def live_doc_classes() -> list[str]:
    """Live (non-retired) document class keys of the shipped mailroom taxonomy."""
    classes = load_yaml(mailroom_taxonomy_path()).get("doc_classes") or []
    return [c["key"] for c in classes if c.get("key") and c.get("status") != "retired"]


def patch_mailroom_config(taxonomy_path: Path) -> bool:
    """Point mailroom's cached config loader at the sandbox runtime YAML."""
    try:
        import pipeline.config as cfg  # type: ignore
    except Exception as exc:
        _log.warning(
            "mailroom pipeline.config could not be imported — the runtime "
            "taxonomy at %s will NOT be patched; mailroom may run its own "
            "hardcoded taxonomy. This is a vendoring/install defect.",
            taxonomy_path,
            exc_info=exc,
        )
        return False
    if not hasattr(cfg, _PACKAGED_ATTR):
        setattr(cfg, _PACKAGED_ATTR, cfg.CONFIG_PATH)
    cfg.CONFIG_PATH = Path(taxonomy_path)
    cache_clear = getattr(cfg.load_config, "cache_clear", None)
    if callable(cache_clear):
        cache_clear()
    return True


def agent_assignments(taxonomy: dict) -> list[tuple[str, str, str]]:
    rows = []
    for name, agent in (taxonomy.get("agents") or {}).items():
        if isinstance(agent, dict):
            rows.append((name, str(agent.get("provider", "?")), str(agent.get("model", "?"))))
    return rows


def agent_roster(taxonomy: dict) -> list[dict]:
    """Merged taxonomy agents plus sandbox component enablement."""
    from mailroom_sandbox.components import is_enabled, load_components

    components = load_components()
    rows = []
    for name, agent in (taxonomy.get("agents") or {}).items():
        if not isinstance(agent, dict):
            continue
        rows.append(
            {
                "agent": name,
                "provider": agent.get("provider"),
                "model": agent.get("model"),
                "temperature": agent.get("temperature"),
                "max_tokens": agent.get("max_tokens"),
                "max_input_chars": agent.get("max_input_chars"),
                "reasoning_effort": agent.get("reasoning_effort"),
                "enabled": is_enabled("agents", name, components),
                "retired": name in {str(x) for x in (components.get("retired_agents") or [])},
            }
        )
    return rows
