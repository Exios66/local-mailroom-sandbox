<div align="center">

# 🌐 Provider Profiles

**Serving profiles for the local-mailroom-sandbox package.**

</div>

---

## Files

| File | Purpose |
| :--- | :--- |
| [`modal-vllm.yaml`](modal-vllm.yaml) | Explicit GPU option — Modal-deployed vLLM endpoint |
| [`ollama.yaml`](ollama.yaml) | Offline/CPU fallback, local Ollama (`:11434/v1`) |
| [`vllm-local.yaml`](vllm-local.yaml) | Local vLLM (`:8000/v1`) |
| [`vllm-remote.yaml`](vllm-remote.yaml) | Remote vLLM (tunneled/SSH) |
| [`llamacpp.yaml`](llamacpp.yaml) | llama.cpp server (`:8080/v1`) |
| [`lmstudio.yaml`](lmstudio.yaml) | LM Studio local server |
| [`openrouter.yaml`](openrouter.yaml) | **Default** experimental/deployment provider — OpenRouter cloud API |

## Usage

The default profile is `openrouter`. Set `OPENROUTER_API_KEY` privately before
live calls; experiment launch retains human initials and API budget gates.
A Modal or other cloud-GPU provider is an explicit choice: `--profile modal-vllm`,
`--profile vllm-remote` (any OpenAI-compatible vLLM host, its URL in `VLLM_BASE_URL`),
`SANDBOX_PROFILE` in the environment or `.env`, or `profile:` in a run YAML.
Existing `.env` selections, locks and run YAMLs that name a `profile` or `engine.kind` retain
their provider; `sandbox profiles` says which selection set the default. An older run YAML that
names neither now runs on OpenRouter (see below), not Modal.

`default` is an alias for the active default: `--profile default`, `sandbox profiles default`
and `profile: default` in a run YAML (which locks the concrete name). A run YAML that names
neither `profile` nor `engine.kind` runs on OpenRouter with this profile's `default_model`;
naming one fills the other when they share a name, so `profile: openrouter` never gets a
Modal engine.
For an explicitly selected Modal GPU, `sandbox runbook show serve` is the
deploy → point → verify → teardown script; set `VLLM_BASE_URL` (or
`MODAL_WORKSPACE`) after the first `modal deploy`.

Select another profile with **`--profile`** (before or after the subcommand) or the
**`SANDBOX_PROFILE`** environment variable:

```bash
SANDBOX_PROFILE=ollama sandbox up --compose-profile ollama
sandbox tunnel --profile vllm-remote plan
```

Decision-reviewer runs choose their profile per run. The `api` reviewer backend
needs an `openrouter` route (`openrouter.yaml`), and the `local` backend
needs the run's `modal-vllm` or `vllm` route. See
`config/experiments/decision-pilot/README.md`.

`sandbox profiles` lists the profiles and marks the active default; `sandbox profiles NAME`
shows one in full (base URL and its source, key variable and whether it is set, default and
judge models, every API model with its price) and exits 1 when the definition has a gap.

See `docs/SANDBOX-GUIDE.md` (profiles + tunnel sections) for the full flow.

## Related Files

- `../` — Configuration root
- `../../src/` — Source code
