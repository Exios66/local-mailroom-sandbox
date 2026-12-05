"""One provider profile's full, resolved definition for `sandbox profiles NAME` (no network).

``describe`` says what a profile sets, what it leaves to defaults and whether it is complete:
``problems`` are gaps in the definition itself (a required key missing, an API model with no
price sheet, a judge model the profile cannot call); ``warnings`` are readiness notes about this
machine (an unset API key), which never make a definition incomplete. Secret values are never
read into the view: only whether the named variable is set, and a base URL shows with any
userinfo and query values masked.
"""
from __future__ import annotations

import os
from typing import Any

REQUIRED = ("provider", "default_model", "base_url")


def _redact_url(url: Any) -> Any:
    """``url`` with any userinfo and query values masked, so a credential in an override never prints."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    if not isinstance(url, str) or not url:
        return url
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        port = parts.port
    except ValueError:
        return "<unparseable url, not shown>"
    netloc = parts.netloc
    if parts.username is not None or parts.password is not None:
        netloc = "***@" + host + (f":{port}" if port else "")
    query = urlencode([(k, "***") for k, _ in parse_qsl(parts.query, keep_blank_values=True)], safe="*")
    return urlunsplit((parts.scheme, netloc, parts.path, query, parts.fragment))


def describe(name: str) -> dict[str, Any]:
    """The resolved definition of profile ``name`` (``default`` resolves to the active default)."""
    from mailroom_sandbox.job.metrics import price_sheet
    from mailroom_sandbox.overlay import load_profile
    from mailroom_sandbox.providers import DEFAULT_ALIAS, default_profile_source, resolve_profile_name

    concrete = resolve_profile_name(name)
    profile = load_profile(concrete)
    active, source = default_profile_source()
    problems = [f"missing required key {key!r}" for key in REQUIRED if not profile.get(key)]
    warnings: list[str] = []

    base_url_env = profile.get("base_url_env")
    base_url_override = (os.environ.get(base_url_env) or "").strip() if base_url_env else ""
    key_env = profile.get("api_key_env")
    key_set = bool((os.environ.get(key_env) or "").strip()) if key_env else None
    if profile.get("requires_api_key") and not key_env:
        problems.append("requires_api_key is set but api_key_env names no variable")
    if profile.get("requires_api_key") and key_env and not key_set:
        warnings.append(f"{key_env} is not set in this shell; live calls will be refused")

    api_models = list(profile.get("api_models") or [])
    models = []
    for model in api_models:
        sheet = price_sheet(model)
        tier = sheet[0] if sheet else None
        models.append({"model": model, "priced": bool(sheet),
                       "prompt_usd_per_m": tier.get("prompt") if tier else None,
                       "completion_usd_per_m": tier.get("completion") if tier else None})
        if not sheet:
            problems.append(f"api model {model!r} has no price sheet in config/api_prices.yaml")
    for role in ("default_model", "judge_model"):
        model = profile.get(role)
        if model and api_models and model not in api_models:
            problems.append(f"{role} {model!r} is not in api_models, so runs cannot call it")

    return {
        "name": concrete,
        "requested": name,
        "alias": name == DEFAULT_ALIAS,
        "is_default": concrete == active,
        "default_source": source if concrete == active else None,
        "description": profile.get("description"),
        "provider": profile.get("provider"),
        "base_url": _redact_url(base_url_override or profile.get("base_url")),
        "base_url_source": f"{base_url_env} (environment)" if base_url_override else "profile",
        "base_url_env": base_url_env,
        "api_key_env": key_env,
        "api_key_set": key_set,
        "requires_api_key": bool(profile.get("requires_api_key")),
        "default_model": profile.get("default_model"),
        "judge_model": profile.get("judge_model"),
        "fallback_model": profile.get("fallback_model"),
        "api_models": models,
        "compose_profiles": list(profile.get("compose_profiles") or []),
        "health": dict(profile.get("health") or {}),
        "json_object": profile.get("json_object"),
        "problems": problems,
        "warnings": warnings,
        "complete": not problems,
    }


def _price(value: Any) -> str:
    return "—" if value is None else f"${value:g}"


def render(view: dict[str, Any]) -> str:
    """A readable block for one profile: identity, transport, models, then problems and warnings."""
    title = view["name"] + ("  (default)" if view["is_default"] else "")
    if view["alias"]:
        title += "  ← 'default'"
    lines = [title, "=" * len(title)]
    if view.get("description"):
        lines.append(str(view["description"]))
    if view["is_default"]:
        lines.append(f"default from: {view['default_source']}")
    lines.append("")

    def row(label: str, value: Any) -> None:
        lines.append(f"  {label:<18} {value if value not in (None, '', []) else '—'}")

    row("provider", view["provider"])
    row("base url", f"{view['base_url']}  [{view['base_url_source']}]")
    if view["api_key_env"]:
        state = "set" if view["api_key_set"] else "NOT SET"
        row("api key", f"{view['api_key_env']} ({state})")
    row("default model", view["default_model"])
    row("judge model", view["judge_model"])
    if view["fallback_model"]:
        row("fallback model", view["fallback_model"])
    row("compose profiles", ", ".join(view["compose_profiles"]))
    if view["api_models"]:
        lines += ["", f"  api models ({len(view['api_models'])}, USD per 1M tokens, base tier)"]
        width = max(len(m["model"]) for m in view["api_models"])
        for m in view["api_models"]:
            price = (f"in {_price(m['prompt_usd_per_m'])} · out {_price(m['completion_usd_per_m'])}"
                     if m["priced"] else "NO PRICE SHEET")
            lines.append(f"    {m['model']:<{width}}  {price}")
    lines.append("")
    if view["problems"]:
        lines += ["  definition: INCOMPLETE"] + [f"    ✗ {p}" for p in view["problems"]]
    else:
        lines.append("  definition: complete")
    lines += [f"    ! {w}" for w in view["warnings"]]
    return "\n".join(lines)
