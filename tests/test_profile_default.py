"""The default profile is OpenRouter; Modal and other cloud-GPU profiles are explicit choices."""
from __future__ import annotations

import pytest

from mailroom_sandbox import cli, profile_view, providers
from mailroom_sandbox.job.spec import RunSpec
from mailroom_sandbox.overlay import load_profile


@pytest.fixture
def no_selection(monkeypatch):
    monkeypatch.delenv("SANDBOX_PROFILE", raising=False)
    monkeypatch.setattr(providers, "_dotenv_profile", lambda: "")


def test_with_no_selection_the_default_is_openrouter(no_selection):
    assert providers.default_profile_source() == ("openrouter", "package default")
    assert providers.resolve_profile_name("default") == "openrouter"
    assert load_profile("default")["name"] == "openrouter"


def test_the_default_says_where_it_came_from(no_selection, monkeypatch):
    monkeypatch.setattr(providers, "_dotenv_profile", lambda: "modal-vllm")
    assert providers.default_profile_source() == ("modal-vllm", "SANDBOX_PROFILE in .env")
    monkeypatch.setenv("SANDBOX_PROFILE", "vllm-remote")
    assert providers.default_profile_source() == ("vllm-remote", "SANDBOX_PROFILE environment variable")
    monkeypatch.setenv("SANDBOX_PROFILE", "default")
    assert providers.default_profile_source() == ("openrouter", "package default")


def test_profile_default_on_the_command_line_is_the_concrete_profile(no_selection):
    assert cli.build_parser().parse_args(["--profile", "default", "profiles"]).profile == "openrouter"
    assert cli.build_parser().parse_args(["profiles", "--profile", "default"]).profile == "openrouter"


def test_a_bare_run_spec_runs_on_openrouter_with_the_profile_model(no_selection):
    spec = RunSpec()
    assert (spec.profile, spec.engine.kind) == ("openrouter", "openrouter")
    assert spec.engine.model == load_profile("openrouter")["default_model"]


@pytest.mark.parametrize("named", ["modal-vllm", "vllm-remote", "vllm-local"])
def test_a_gpu_provider_is_an_explicit_choice_and_profile_and_engine_follow_each_other(named):
    assert RunSpec(profile=named).engine.kind == named
    assert RunSpec(engine={"kind": named}).profile == named


def test_explicit_profile_and_engine_are_never_changed(no_selection):
    spec = RunSpec(profile="lmstudio", engine={"kind": "vllm-remote", "model": "m"})
    assert (spec.profile, spec.engine.kind, spec.engine.model) == ("lmstudio", "vllm-remote", "m")
    assert RunSpec(profile="openrouter", engine={"kind": "openrouter", "model": "x/y"}).engine.model == "x/y"


def test_profile_default_in_a_run_spec_locks_the_concrete_name(no_selection, monkeypatch):
    assert RunSpec(profile="default").profile == "openrouter"
    monkeypatch.setenv("SANDBOX_PROFILE", "modal-vllm")
    spec = RunSpec(profile="default")
    assert (spec.profile, spec.engine.kind) == ("modal-vllm", "modal-vllm")


def test_the_openrouter_profile_is_fully_defined(no_selection):
    view = profile_view.describe("default")
    assert view["name"] == "openrouter" and view["alias"] and view["is_default"]
    assert view["complete"], view["problems"]
    assert view["default_model"] in {m["model"] for m in view["api_models"]}
    assert view["judge_model"] in {m["model"] for m in view["api_models"]}
    assert all(m["priced"] for m in view["api_models"])


def test_every_profile_is_complete():
    for name in providers.available_profiles():
        assert profile_view.describe(name)["complete"], name


def test_an_unpriced_model_or_missing_key_makes_a_profile_incomplete(monkeypatch):
    import mailroom_sandbox.overlay as overlay

    monkeypatch.setattr(overlay, "load_profile", lambda name: {
        "name": "x", "provider": "openrouter", "base_url": "https://example.test/v1",
        "default_model": "nope/unpriced", "api_models": ["nope/unpriced"], "requires_api_key": True})
    view = profile_view.describe("x")
    assert not view["complete"]
    assert any("no price sheet" in p for p in view["problems"])
    assert any("api_key_env" in p for p in view["problems"])


def test_an_unset_key_is_a_warning_not_a_gap(no_selection, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    view = profile_view.describe("openrouter")
    assert view["complete"] and view["api_key_set"] is False
    assert any("OPENROUTER_API_KEY is not set" in w for w in view["warnings"])
    text = profile_view.render(view)
    assert "definition: complete" in text and "sk-" not in text


def test_profiles_lists_and_names_the_default_source(no_selection, capsys):
    assert cli.main(["profiles"]) == 0
    out = capsys.readouterr()
    assert "openrouter  (default)" in out.out
    assert "default: openrouter (from package default)" in out.err


def test_an_engine_instance_gets_the_same_provider_defaults_as_a_mapping(no_selection):
    """Regression (#599 review): EngineSpec(kind="openrouter") must not keep the Modal default model."""
    from mailroom_sandbox.job.spec import EngineSpec

    model = load_profile("openrouter")["default_model"]
    assert RunSpec(engine=EngineSpec(kind="openrouter")).engine.model == model
    assert RunSpec(engine={"kind": "openrouter"}).engine.model == model
    assert RunSpec(engine=EngineSpec(kind="vllm-local")).profile == "vllm-local"
    assert RunSpec(engine=EngineSpec(kind="openrouter", model="x/y")).engine.model == "x/y"


def test_a_profile_set_only_in_dotenv_is_labelled_as_dotenv(no_selection, monkeypatch):
    """Regression (#599 review): load_env_file copies .env into os.environ; the label must still say .env."""
    from mailroom_sandbox import runtime

    monkeypatch.setattr(providers, "_dotenv_profile", lambda: "modal-vllm")
    monkeypatch.setenv("SANDBOX_PROFILE", "modal-vllm")
    monkeypatch.setitem(runtime.DOTENV_LOADED, "SANDBOX_PROFILE", "modal-vllm")
    assert providers.default_profile_source() == ("modal-vllm", "SANDBOX_PROFILE in .env")


def test_a_base_url_override_never_shows_its_credentials(monkeypatch):
    """Regression (#599 review): userinfo or query values in a base URL override are masked."""
    import mailroom_sandbox.overlay as overlay

    monkeypatch.setattr(overlay, "load_profile", lambda name: {
        "name": "x", "provider": "openrouter", "base_url": "https://example.test/v1",
        "base_url_env": "X_BASE_URL", "default_model": "m"})
    monkeypatch.setenv("X_BASE_URL", "https://user:s3cret@proxy.test:8443/v1?api_key=t0ken&region=eu")
    view = profile_view.describe("x")
    assert "s3cret" not in view["base_url"] and "t0ken" not in view["base_url"] and "user" not in view["base_url"]
    assert view["base_url"].startswith("https://***@proxy.test:8443/v1?") and "region=***" in view["base_url"]
    assert "s3cret" not in profile_view.render(view)
