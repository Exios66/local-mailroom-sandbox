<div align="center">

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/readme/hero-mobile.svg"/>
  <img src="docs/assets/readme/hero.svg" alt="local-mailroom-sandbox: seven provider profiles feed the vendored 13-node llm-mailroom graph, whose runs are scored by the vendored llm-dojo-scoring and traced to Langfuse" width="100%"/>
</picture>

<br/>

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](pyproject.toml)
[![Pipeline](https://img.shields.io/badge/pipeline-llm--mailroom_0.9.3_%40_8cebcd8-2563EB?style=for-the-badge)](vendor/llm-mailroom/VENDOR.md)
[![Scoring](https://img.shields.io/badge/scoring-llm--dojo--scoring_0.30.1_%40_7d69bbd-8B5CF6?style=for-the-badge)](vendor/llm-dojo-scoring/VENDOR.md)
[![Tracing](https://img.shields.io/badge/tracing-Langfuse_v4-F5A623?style=for-the-badge)](docs/tracing.md)

[![Hub](https://img.shields.io/badge/🏛️_hub-Digital--Mailroom-000?style=flat-square)](https://github.com/LLM-Mailroom-Services/Digital-Mailroom)
[![Quickstart](https://img.shields.io/badge/📘_guide-QUICKSTART-555?style=flat-square)](docs/setting-up/QUICKSTART.md)
[![Providers](https://img.shields.io/badge/🔌_providers-seven_profiles-555?style=flat-square)](docs/setting-up/providers.md)

**[Quickstart](#quickstart)** · **[How it works](#how-it-works)** · **[At a glance](#at-a-glance)** · **[CLI](#cli)** · **[Docs](#docs)** · **[Where it fits](#where-it-fits)**

</div>

---

<!-- readme-v2.1 -->
<details>
<summary><b>📑 Contents</b></summary>

- [🧪 What is this?](#what-is-this)
- [🤔 When to reach for it](#when-to-reach-for-it)
- [🚀 Quickstart](#quickstart)
- [🧭 How it works](#how-it-works)
- [📟 At a glance](#at-a-glance)
- [🎚️ Model tiers](#model-tiers)
- [⌨️ CLI](#cli)
- [🩹 Hotfixes](#hotfixes)
- [📚 Docs](#docs)
- [🗂️ Layout](#layout)
- [📦 Vendored dependencies](#vendored-dependencies)
- [🐳 Offline Docker and notebooks](#offline-docker--notebooks)
- [🌌 Where it fits](#where-it-fits)
- [❓ FAQ](#faq)
- [🙏 Built on](#built-on)
- [🤝 Contributing, security and license](#contributing-security-and-license)

</details>

<a id="what-is-this"></a>

## 🧪 What is this?

A local-first experiment sandbox for the LLM-Mailroom pipeline. It runs the
full classify → extract → report → archive graph through OpenRouter (the default
experimental/deployment provider), on a Modal GPU, or on your own machine with
Ollama, vLLM, llama.cpp or LM Studio.

This repository does **not** fork the pipeline. It ships the family code it
needs as **tracked snapshots under `vendor/`** (DMR-057): the pipeline
(`llm-mailroom`) and the scoring engine (`llm-dojo-scoring`) are self-contained
copies, each pinned to an exact source commit in its `VENDOR.md`, with config,
serving, eval and scoring overlays on top. Fixes the experiments need before
upstream ships them are [hotfixes](#hotfixes) in `src/`, never edits to `vendor/`.

<div align="center">
<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/readme/stats-mobile.svg"/>
  <img src="docs/assets/readme/stats.svg" alt="By the numbers: seven provider profiles, two vendored snapshots, a 13-node graph, five document classes, a 3,302-row pinned dataset pull, and a mock mode that needs no LLM" width="100%"/>
</picture>
</div>

<a id="when-to-reach-for-it"></a>

## 🤔 When to reach for it

| ✅ Reach for it when… | ↪️ Look elsewhere when… |
| :--- | :--- |
| You want to run the real mailroom graph against a local or self-hosted model, offline, before you spend anything | You want to change the pipeline itself. Its source is [llm-mailroom](https://github.com/Exios66/llm-mailroom); the copy under `vendor/` is a snapshot |
| You need to compare providers, models and prompt versions on the same documents and score them the same way | You want to change a metric. Scoring lives in [llm-dojo-scoring](https://github.com/Exios66/llm-dojo-scoring) |
| You are bringing up vLLM locally, over an SSH tunnel or on Modal, and want health checks, run specs and a watch view | You want to train a classifier. Training lives in [mailroom-ml](https://github.com/LLM-Mailroom-Services/mailroom-ml) |

<a id="quickstart"></a>
<a id="quick-start"></a>
<a id="one-command-local-path"></a>

## 🚀 Quickstart

<div align="center">
<img src="docs/assets/readme/terminal.svg" alt="Animated terminal: create and activate a virtualenv, install, copy the env file, bring up Langfuse, deploy the Modal vLLM endpoint, check health, then run the pilot with the mock and with the live model" width="90%"/>
</div>

```bash
python3 -m venv .venv              # repo-local env; deps never touch the machine Python
source .venv/bin/activate          # puts `sandbox` on PATH (re-run in every new shell)
pip install -e ".[dev]"
# without activating, call .venv/bin/sandbox directly; it uses its own venv's modal either way
cp config/.env.example .env   # sandbox loads .env at startup; exported vars win
# family code is already vendored under vendor/ (self-contained); fetch-deps
# only refreshes the snapshots (workspace packages first; reviewed standalone
# commit/release refs frozen to SHAs otherwise, requiring network). Moved refs are rejected
# before tracked vendor files are replaced:
# Stop every sandbox process using this checkout before refreshing vendor trees.
# sandbox fetch-deps               # optional: refresh tracked snapshots (may require network)
# sandbox deps fetch --check --offline  # read-only: vendor pin, verified caches, selected source
sandbox up -d                      # Langfuse; configure OPENROUTER_API_KEY privately for live calls
sandbox runbook show serve         # explicit Modal GPU option: prewarm → deploy → point → verify → teardown
sandbox health                     # probes the selected provider (OpenRouter by default)
sandbox pilot --mock               # machinery only, no LLM
sandbox pilot --local              # real call to the selected provider; API billing applies
```

The default experimental/deployment provider is **OpenRouter**. New experiments
write OpenRouter explicitly and require API budgets and human initials before
launch. Existing run YAMLs and immutable locks retain their provider. The legacy
run schema keeps its Modal defaults for older specs that omitted fields.

For an explicitly selected **Modal vLLM** GPU, `sandbox runbook show serve`
prints the lifecycle as a copy-pasteable script:

1. `modal profile activate` + pre-warm the weights into the Modal volume
2. `modal deploy deploy/modal_vllm.py` (prints the endpoint URL)
3. export `VLLM_BASE_URL=…/v1` + `VLLM_API_KEY` (or just `MODAL_WORKSPACE`)
4. `sandbox health`, then any eval or suite against the same warm endpoint
5. `./deploy/teardown_vllm.sh` when the last eval finishes

Offline and CPU-only work remains first-class — opt out explicitly:

| Situation | Command |
| --- | --- |
| No Modal account / no network | `--profile ollama` (or `SANDBOX_PROFILE=ollama`) |
| NVIDIA GPU in front of you | `sandbox up --compose-profile vllm` + `--profile vllm-local` |
| GPU box over SSH | `sandbox tunnel --profile vllm-remote up` |
| Machinery-only checks | `sandbox pilot --mock` (no endpoint at all) |

<details>
<summary>CPU-only configuration check (Ollama fallback)</summary>

Pull `llama3.2:3b`, select it, then probe the provider:

```bash
sandbox cutover --profile ollama --model llama3.2:3b   # prints the assignment
sandbox health --profile ollama                        # probes the offline profile
```

`cutover` does not call the model. A GPU is recommended for the default Qwen3.5-9B.

</details>

<a id="how-it-works"></a>

## 🧭 How it works

<div align="center">
<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/readme/flow-mobile.svg"/>
  <img src="docs/assets/readme/flow.svg" alt="Historical Modal path from install to a scored run: install, bring up Langfuse, deploy the Modal vLLM endpoint with the serve runbook, probe the provider and trace sinks, run the pilot with the mock and then against the deployed endpoint, and score with the vendored dojo; matrix, run specs, Modal workers, comparisons and the watch TUI branch off it" width="100%"/>
</picture>
</div>

Start with `--mock` to prove the machinery, switch to `--local` for a real
model, then score with `sandbox eval`. When you scale out, `sandbox matrix`
sweeps providers × models × prompts, `sandbox run` drives spec files under
`config/runs/`, `--job-mode modal` hands a run to a Modal GPU worker, and
`sandbox watch` follows it in the mailroom TUI.

Live-or-loud: a vLLM/Modal profile without `--local` warns instead of silently
mocking (DMR-048); live eval errors are recorded per item instead of being
replaced by mock answers (DMR-044), and a task that has no live predictor is
explicitly flagged `offline_fallback`.

Two eval tasks are primary (SAND-074): `sandbox eval specialist [TARGET]` scores
the five live-class specialists (or one), and `sandbox eval pipeline [--class C]`
runs the full connected graph. Every other task still runs and is listed by
`sandbox eval --all-tasks`. A `task: pipeline` run records each graph node a
document enters in `nodes.jsonl` (SAND-076), so `sandbox watch` and
`watch --web` show the live route, latency, routed agent and model per node.

<a id="at-a-glance"></a>

## 📟 At a glance

<div align="center">
<img src="docs/assets/readme/tui.svg" alt="Dashboard: the seven provider profiles with what each targets, and a log of a mock pilot run on the explicitly selected Modal vLLM profile" width="90%"/>
</div>

<div align="center">

| Component | Default | Notes |
| :--- | :--- | :--- |
| **Default provider** | OpenRouter (`openrouter`) | `qwen/qwen3.5-9b`; live calls require a private API key and experimental spend approval |
| **GPU comparison** | Modal vLLM (explicit) | `Qwen/Qwen3.5-9B`, the same weights as the OpenRouter default |
| **Judge** | `Qwen/Qwen3.5-27B` on Modal | Its own L40S app in Modal pipeline experiments; `deepseek/deepseek-v4-flash` on OpenRouter |
| **Specialists** | the base model | `--specialist-tier mid` or `full` moves all five onto a stronger model |
| **Scoring** | `llm-dojo-scoring` (vendored) | Deterministic, field-type-aware |
| **Pipeline** | `llm-mailroom` (vendored) | 13-node LangGraph state machine |
| **Tracing** | Langfuse 3 / SDK v4 | `document-pipeline` traces |
| **Storage** | SQLite under `./data` | Mailroom default |

</div>

<a id="model-tiers"></a>

## 🎚️ Model tiers

The judge and the five specialists are the critical roles, so the sandbox can
give them a stronger model than the base agents. The base and specialist tiers
use the same weights on Modal and on OpenRouter, so those comparisons isolate
serving. The judge does not: OpenRouter runs keep the DeepSeek judge, so a judge
score compares different models.
`config/models.yaml` (`openrouter_preference`, `critical_tier`) defines them.

| Role | Modal + vLLM | OpenRouter | Extra Modal GPU |
| :--- | :--- | :--- | :--- |
| Base agents | `Qwen/Qwen3.5-9B` (fp8, L4) | `qwen/qwen3.5-9b` | the base engine |
| Judge (SAND-078) | `Qwen/Qwen3.5-27B` (fp8) | `deepseek/deepseek-v4-flash` | one L40S app |
| Specialists, `mid` (SAND-079) | `Qwen/Qwen3.5-35B-A3B` MoE (fp8) | `qwen/qwen3.5-35b-a3b` | one `L4:2` app |
| Specialists, `full` (SAND-079) | `Qwen/Qwen3.5-27B`, the judge's own app | `qwen/qwen3.5-27b` | none |

```bash
sandbox experiment create pipeline-full --task pipeline --specialist-tier full --samples 2 --seed 42
```

`sandbox experiment create --provider modal-vllm --task pipeline` adds the
judge route unless `--agent-route judge=…` or `--agent-model judge=…` sets it.
An explicit route or model for one specialist overrides its tier, and the
frozen `sand42` study refuses `--specialist-tier`. The paired comparison is
committed as `config/experiments/tiers-{base,mid,full}/`: 10 documents each,
the same dataset slice and seed. Launch each with `sandbox experiment preflight`
and then `sandbox experiment launch`, which asks for your initials before any
spend. See [Providers](docs/setting-up/providers.md) and
[Experiment workflow](docs/experiments.md).

<a id="cli"></a>

## ⌨️ CLI

Every top-level command, grouped. Flags and every subcommand are in the generated
[CLI reference](docs/cli-reference.md).

```bash
# Setup and serving
sandbox runbook show serve     # explicit GPU path: Modal vLLM deploy → point → verify → teardown
sandbox runbook list|show <id>|check|write              # operator runbooks (catalog → docs/runbooks/)
sandbox up | down | health | doctor | pull-models | cutover | profiles | agents
sandbox fetch-deps | deps fetch [--check]               # refresh vendor snapshots | verified release cache
sandbox modal deploy|prewarm|status|stop|logs|url|raw   # guarded Modal passthrough (status lists scoped sandbox-* apps too)
sandbox modal-matrix list|show|env                      # Modal+vLLM model/GPU rows from config/models.yaml
sandbox vllm probe|command|serve|metrics                # endpoint probe + local serving
sandbox tunnel --profile vllm-remote plan|up|status|down
sandbox hf whoami|download|cache|raw                    # pinned revision by default
sandbox pipeline watcher | pipeline api
sandbox api status | api eval [--mock|--submit]         # client for a running mailroom API + the Dojo

# Smoke and evals
sandbox pilot --mock|--local
sandbox hf-pilot --check|--mock|--local
sandbox eval specialist [TARGET] [--mock|--local]      # all five specialists, or one
sandbox eval pipeline [--class CLASS] [--mock|--local] # full pipeline, every class or one
sandbox eval --all-tasks                               # other (non-primary) eval tasks
sandbox eval local_vs_api --from-log   # compare experiment_log local vs API-key runs
sandbox eval sorter --prompt-version sorter_v4        # run any version: docs/prompts/
sandbox matrix --providers modal-vllm --models Qwen/Qwen3.5-9B --prompts sorter_v1 --local   # explicit GPU serving
sandbox matrix --providers openrouter --models qwen/qwen3.5-9b --prompts sorter_v1 --local   # API serving
sandbox modernbert status|eval                          # mailroom-ml ModernBERT feeder

# Data, splits and labels
sandbox datasets pull          # LIVE pinned FULL Hub pull (3302 rows) → data/cache/
sandbox datasets sample --per-class 40  # offline 20/40/100… per live class from that cache
sandbox datasets prepare   # offline clean → data/runtime/prepared/
sandbox splits build|audit|show                         # frozen dev / calibration / held-out split (offline)
sandbox schemas build|show                              # per-subclass extraction schemas vs the truth layers

# Experiments and runs (paid steps ask for initials)
sandbox experiment designs|create|review|preflight|launch|watch|report
sandbox experiment create NAME --task pipeline --specialist-tier base|mid|full   # stronger specialists
sandbox experiment create NAME --task pipeline --decision-reviewer decisions:openai/gpt-6-luna-decisions --decision-class contract=0.90   # frozen Decisions reviewer, lineage frontrunner question set
sandbox run preflight|start|status|resume|cancel|list --config config/runs/<name>.yaml
sandbox run start --config <run.yaml> --job-mode modal --watch   # Modal worker
sandbox run routing|gate|card|suite|benchmark-check     # audits, gates and cards for finished runs
sandbox run deploy-env|scrape-metrics|export-bt|dispose # Modal env exports, /metrics sampling, offline BT rows
sandbox autoresearch plan|step|run|status|holdout --study PATH   # config-only lever search (docs/autoresearch.md)
sandbox review list|show|resolve                        # human review of parked documents (needs a running API)

# Scoring and reports (no model calls)
sandbox rescore <run> [--revision v9.3 | --dataset-file F] [--dry-run]   # re-score stored answers against new truth (docs/rescore.md)
sandbox pain-points                                     # pain-point composites per document and experiment
sandbox scorecard                                       # TUI scorecard for a finished run
sandbox report build --run <id> | --campaign rb1 [--check]   # campaign report tree under reports/campaigns/
sandbox metrics compare|extrapolate|serving-record|estimate-suite   # serving metrics, cost extrapolation, GPU estimates

# Watching and tracing
sandbox web [TARGET]            # themed browser watcher; no TARGET = the SAND-032 current run if published, else the newest run, switching live (= watch --web)
sandbox watch [TARGET]          # same in the terminal; TARGET = run ID | run YAML | run name | experiment.yaml (see docs/pretty-logging/mailroom-themed-logging.md)
sandbox floor [RUN] [--base DIR] [--replay]   # live pipeline floor + offline replay on :8769 (docs/floor.md)
sandbox floor --replay-run <run-dir|id>      # replay a recorded Modal/OpenRouter/Ollama run, any provider
sandbox floor --register-run <run-dir>       # load previous logs in place; also available in the browser
sandbox web --demo [--pipeline] # themed watch UI on a synthetic run (no Modal, no spend; = sandbox dev)
sandbox board [--tui]           # persistent job board for every mailroom.beacon/v1 job
sandbox beacon update --job ID --package P --done N --total M   # shell jobs publish to the board
sandbox traces export | traces pack                     # trace bookmark | zip a run's local span mirror
sandbox tui                     # interactive operator terminal (spend gates stay on)

# Prompts, agents and CI
sandbox prompts list | show <agent> [--variant X]
sandbox prompts list-versions [--role R] | show <key> [--diff <other-key> | --memo]   # every eval-environment prompt version
sandbox subagents list|show|packages|sync --harness project [--check]|doctor|preflight|dispatch-check|checkpoint|propagate|materialize
sandbox circleci logs                                   # fetch failed CircleCI steps for a job or pipeline
sandbox doctor [--service NAME] [--live] [--publish]   # one status table for every external CLI/service; --live adds the Modal account check
```

Named datasets live in [`config/datasets.yaml`](config/datasets.yaml). Run
preflight records the exact prepared subset hash and, for local inputs, its
source-file hash; registry names and pull notes are provenance. Read
[dataset identity](docs/jobs.md#dataset-identity) before reproducing a draw.
The [Hugging Face guidance](.cursor/skills/huggingface/SKILL.md) distinguishes
raw downloads, normalized corpus cache, fixture prep and locked run subsets.
For floor UI work, `sandbox floor --replay --base <scratch-data-dir>` creates
a persistent simulated sample run on `127.0.0.1:8769`; its results are not
model measurements. A foreign or symlinked replay directory is refused.
See the [floor operator guide](docs/floor.md) for refresh behavior, figures,
options and troubleshooting, and the [named-dataset reference](docs/datasets/named-datasets.md)
for registry fields and migration.

`SANDBOX_DEBUG=1` traces CHTC/Modal scripts (DMR-053). The complete generated
reference — every command, subcommand and argument — is
[`docs/cli-reference.md`](docs/cli-reference.md) (regenerate with
`python scripts/check_cli_surface.py`); the curated on-ramp is the
[Quickstart guide](docs/setting-up/QUICKSTART.md).

<a id="hotfixes"></a>

## 🩹 Hotfixes

The vendored pipeline and scoring engine are never edited. When an experiment
needs a fix before the owning repository ships it, the fix is a **hotfix**: a
wrapper in `src/` with an id, bound by sha256 to the source it
corrects, recorded in every run lock and checked by `sandbox run preflight`. A
vendor refresh that changes the target marks the hotfix `stale`, and preflight
fails until it is re-validated or retired.

| Registry | Ids | Corrects | Docs |
| :--- | :--- | :--- | :--- |
| `src/mailroom_sandbox/vendor_hotfixes.py` | `HF-*` | Pipeline behaviour in the vendored llm-mailroom (judge retries, intake reads, arbiter roles, …) | [Vendor hotfixes](docs/vendor-hotfixes.md) |
| `src/mailroom_sandbox/scoring_hotfixes.py` | `SHF-*` | Scoring in the vendored Dojo; every scored row also keeps the raw Dojo value under `raw_dojo` | [Scoring hotfixes](docs/scoring-hotfixes.md) |

Each page lists every id with its status. When upstream ships the fix and the
vendor pin moves past it, the hotfix is retired: its code goes, and its row
stays in the docs, marked retired.

<a id="docs"></a>

## 📚 Docs

| Guide | Description |
| :--- | :--- |
| [**Docs index**](docs/README.md) | **Every page under `docs/`**, grouped: guides, references, hotfixes, design records, audits, archive |
| [Experiment workflow](docs/experiments.md) | Paired designs, pipeline/hybrid agent models, initials-gated spend, smoke, observer, and reports |
| [Autoresearch](docs/autoresearch.md) | Config-only greedy lever search over locked runs: weakness table, paired bootstrap, ledger, held-out confirmation |
| [Quickstart](docs/setting-up/QUICKSTART.md) | **Start here** — install, first runs, canonical workflows |
| [Providers](docs/setting-up/providers.md) | Ollama, vLLM, Modal, llama.cpp, LM Studio, OpenRouter |
| [Evals](docs/evals.md) | Runners, matrix, scoring, experiment log |
| [Experiment figures](docs/experiment-figures.md) | Per-run and H5 sorter-vs-decision figures: commands, how to read each figure, the cost rule, the linter |
| [Decision model inputs](docs/decision-model-inputs.md) | Decisions API reference for Luna, how each role formats its request, proposed changes for question set 4.2.0, split integrity and statistical power. A draft 4.2.0 set locks its routing-code digest; resume refuses a changed digest ([design](docs/decision-model-input-design.md)) |
| [Pipeline floor](docs/floor.md) | Live history, simulated replay, digest figures and troubleshooting |
| [Rescore](docs/rescore.md) | Re-score a finished run against new truth, no model calls |
| [Staged label overlay](docs/staged-label-overlay.md) | The production label overlay and its pinned versions |
| [Merger reads](docs/jobs.md) | Section reads for merger extraction, and the offline entity check beside MAUD (`scripts/merger_entity_check.py`; the 17 entity fields plus consideration; never the headline) |
| [Critical regressions](docs/critical-regressions.md) | The silent-failure classes every PR is checked against |
| [Extraction rules](config/prompts/README.md#extraction-rules-in-the-re-frozen-v1-stems) | Frozen specialist extraction rules and the registered communication types |
| [Extraction gate](docs/EXTRACTION_GATE_VETTING.md) | The Decisions-API extraction reviewer (`task: extraction_gate`) and its vetting |
| [Named datasets](docs/datasets/named-datasets.md) | Registry schema, paths, selection, hashes and lock migration |
| [Hosted CI](docs/ci.md) | Azure Pipelines jobs, test shards and one-time setup |
| [CI verification](.circleci/README.md) | Worker scheduling, caches, gates, artifacts and hosted runtime evidence |
| [Tracing](docs/tracing.md) | Langfuse v4 data model, tags, The-Mailroom |
| [Docker offline](docs/setting-up/docker-offline.md) | Dockerfile, Compose `jupyter` profile, prep notebooks |
| [Sister repos](docs/setting-up/sister-repos.md) | Family map |
| [Layout contract](docs/setting-up/LAYOUT.md) | **Which folder owns what** — the two config trees, frozen surfaces, junk policy |
| [Agent skills](.cursor/skills/README.md) | Langfuse, Phoenix, Braintrust, Ollama, Modal, Hugging Face |

<a id="layout"></a>

## 🗂️ Layout

```text
src/mailroom_sandbox/  the sandbox package: CLI, runtime overlay, eval, jobs, hotfixes, TUI and web viewers
vendor/                tracked family snapshots (llm-mailroom + llm-dojo-scoring); never hand-edited
config/                profiles, models, prices, datasets, run specs (runs/), prompts, decision question sets,
                       splits, experiments, autoresearch studies, runbook catalog
tests/                 the network-free suite (CI runs it all; run named files locally)
scripts/               maintenance tools and per-campaign scripts (see scripts/README.md)
docs/                  guides and references; design records, audits, research and archive (see docs/README.md)
reports/               committed reports, figures and the reports hub (see reports/README.md)
data/                  fixtures, labels, handoff sets (tracked); cache and runtime state (gitignored)
deploy/                Dockerfile + compose + Modal vLLM and job worker + htcondor/ + conda/
notebooks/             offline env setup + data prep + mock smoke + log explorer
api-evals/             OpenRouter API cost harness: its own config/runs/, reports/ and CLI, not packaged
governance/            SAND-* board (README / PREFIX / TASKS / archive)
requirements/          generated pip mirrors of pyproject.toml extras
```

[`docs/setting-up/LAYOUT.md`](docs/setting-up/LAYOUT.md) is the full contract:
which folder owns what, why the two `config/runs/` trees stay separate, and
which paths a test freezes.

<a id="vendored-dependencies"></a>

## 📦 Vendored dependencies

| Vendored tree | Version | Source commit | Notes |
| --- | --- | --- | --- |
| `vendor/llm-mailroom/` | 0.9.3 | `8cebcd8` (`main` after llm-mailroom #287; untagged) | Upstream changes since the last tag are listed in [`VENDOR.md`](vendor/llm-mailroom/VENDOR.md) |
| `vendor/llm-dojo-scoring/` | 0.30.1 | `7d69bbd` (`main` after llm-dojo-scoring #185; untagged, pre-release) | Includes the unreleased 0.30.2 fixes and the pain-point composites; see [`VENDOR.md`](vendor/llm-dojo-scoring/VENDOR.md) |

Both pins are reviewed, untagged commits; each moves to a release tag once one
is cut. `tests/test_vendor.py` keeps this table, the badges and the paragraph
below in step with each `VENDOR.md`.

### Reviewed dependency refreshes (DMR-111)

The tracked snapshots contain pipeline 0.9.3 (llm-mailroom `main` after #287, `8cebcd8`) and
Dojo 0.30.1 plus the unreleased 0.30.2 fixes (llm-dojo-scoring `main` after #185, `7d69bbd`), from the exact commits in their `VENDOR.md` files. `sandbox fetch-deps` remains optional: it
uses workspace packages when available and retrieves the reviewed immutable
commit or frozen release tag in standalone checkouts. Ref movement, fetch,
layout and copy failures leave the previous snapshot intact. If installation
and rollback both fail, the command prints the preserved recovery directory.

`--visualizer` retrieves a separately reviewed exact visualizer commit. An
existing checkout with local files or a different HEAD is preserved and rejected;
review it and move it aside before requesting a fresh pinned checkout. Large LFS
assets are not downloaded. Selecting a verified release cache instead of the
snapshot is covered in [stable dependency snapshots](docs/dependency-snapshots.md).

<a id="offline-docker--notebooks"></a>

## 🐳 Offline Docker and notebooks

```bash
pip install -e ".[dev,notebooks]"
sandbox up -d --compose-profile langfuse --compose-profile ollama --compose-profile jupyter
# Lab → http://127.0.0.1:8888/lab
sandbox datasets prepare
```

See [`docs/setting-up/docker-offline.md`](docs/setting-up/docker-offline.md).

<a id="where-it-fits"></a>

## 🌌 Where it fits

<div align="center">
<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/readme/constellation-mobile.svg"/>
  <img src="docs/assets/readme/constellation.svg" alt="Data-flow map of the Mailroom constellation with local-mailroom-sandbox highlighted: it pulls the pinned dataset, executes the pipeline and scores with llm-dojo-scoring" width="100%"/>
</picture>
</div>

| | Neighbour | Relationship |
| :---: | :--- | :--- |
| 🏛️ | [`Digital-Mailroom`](https://github.com/LLM-Mailroom-Services/Digital-Mailroom) | The integration hub. It imports this repository as a workspace member and regenerates its `vendor/` snapshots |
| 🧠 | [`llm-mailroom`](https://github.com/Exios66/llm-mailroom) | The pipeline this sandbox executes, vendored under `vendor/llm-mailroom/` |
| 🥋 | [`llm-dojo-scoring`](https://github.com/Exios66/llm-dojo-scoring) | The scoring engine behind `sandbox eval`, vendored under `vendor/llm-dojo-scoring/` |
| 🎞️ | [`The-Mailroom`](https://github.com/Exios66/The-Mailroom) | The visualizer that reads the Langfuse traces; `sandbox fetch-deps --visualizer` clones it |
| 🤗 | [`mailroom-dataset`](https://huggingface.co/datasets/Lucius-Morningstar/mailroom-dataset) | The corpus behind `sandbox datasets pull`: a pinned 3,302-row pull |

<a id="faq"></a>

## ❓ FAQ

<details>
<summary><b>Do I need a GPU?</b></summary>

Not on your machine. `sandbox pilot --mock` exercises the machinery with no
model at all, and a small model such as `llama3.2:3b` runs on CPU through Ollama
(see the CPU-only smoke test above). A GPU is recommended for the default Qwen3.5-9B.
`vllm-local` needs a local GPU; `vllm-remote` reaches a GPU box over an SSH
tunnel and `modal-vllm` rents one on Modal.

</details>

<details>
<summary><b>Is the code under <code>vendor/</code> mine to edit?</b></summary>

No. The snapshots are copies of `llm-mailroom` and `llm-dojo-scoring` pinned to
the commits in each `VENDOR.md`. Change the standalone repository; the snapshot
moves when the Digital-Mailroom hub imports that commit and regenerates `vendor/`,
or when the SHA pins that `sandbox fetch-deps` uses are bumped (it rejects a
moved ref rather than following it).

</details>

<details>
<summary><b>What happens when a live provider is unreachable?</b></summary>

It fails loudly instead of quietly mocking. `sandbox run start --job-mode modal`
probes the engine first and stops with `engine_unreachable`, and errors during a
live eval are recorded per item. Run `sandbox health` beforehand to probe the
active provider and the trace sinks.

</details>

<details>
<summary><b>Does anything cost money by default?</b></summary>

Not silently. The default profile is `openrouter`: live calls need a private API
key, and experiment launch requires human initials and API spend caps. Explicit
`modal-vllm` configurations rent a GPU: its container scales to zero
after 120s idle, and the runbook tears the app down when the last eval finishes,
so you pay only for warm GPU-minutes on your own Modal account (L4 ≈ $0.80/hr).
A Modal pipeline experiment also deploys the judge's L40S app (≈ $1.95/hr), and
`--specialist-tier mid` adds an `L4:2` app. Each run's cost cap prices every
app it keeps warm, and `sandbox experiment launch` asks for your initials
before it spends. Every paid run needs `job.max_wall_seconds`; a run that warms a
Modal GPU (or has no API model) also needs `job.cost_cap_usd`, and a run that
sends any agent to OpenRouter needs `job.api_cost_cap_usd` and a known token price for each API
model. The GPU cap does not limit OpenRouter spend. `sandbox experiment create`
recommends all three from the design.
The offline opt-out (`--profile ollama`) costs nothing; OpenRouter is the default,
and the `api-evals/` harness is the real-spend API path, kept outside the package.

</details>

<details>
<summary><b>Is the mailroom API safe to run behind a proxy?</b></summary>

Set a token. With no API token, the guard serves token-protected routes only on
a loopback listener and answers 503 to requests carrying `Forwarded`,
`X-Forwarded-For` or `X-Real-IP`. `/health` and the API docs have no token check
and stay open. The guard reads the listener address, not the remote client, so
a same-host proxy that adds none of those headers looks local.

</details>

<details>
<summary><b>Where do I see a run?</b></summary>

Traces land in Langfuse under the `document-pipeline` root name; see
[`docs/tracing.md`](docs/tracing.md). The-Mailroom draws them as a conveyor, and
`sandbox watch` shows a run live in the mailroom TUI.

</details>

<a id="built-on"></a>

## 🙏 Built on

The sandbox drives the vendored family code through these open-source projects.

| Project | What it does here |
| :--- | :--- |
| [vLLM](https://github.com/vllm-project/vllm) | The serving engine behind the explicitly selected Modal and vLLM profiles |
| [Modal](https://modal.com/) | The default GPU host: Modal vLLM serving and job workers under `deploy/` (the `[deploy]` extra) |
| [Ollama](https://github.com/ollama/ollama) | The offline/CPU fallback provider (`qwen3:8b`, `--profile ollama`) |
| [LangGraph](https://github.com/langchain-ai/langgraph) | Runs the vendored 13-node pipeline graph (the `[pipeline]` extra) |
| [Langfuse](https://github.com/langfuse/langfuse) | The canonical trace sink (the `[observability]` extra; Phoenix and Braintrust are alternatives) |
| [OpenAI Python SDK](https://github.com/openai/openai-python) | Talks to every OpenAI-compatible endpoint, local or remote |
| [Pydantic](https://github.com/pydantic/pydantic) | Validates run specs (`RunSpec`) |

<a id="contributing-security-and-license"></a>

## 🤝 Contributing, security and license

| | |
| :--- | :--- |
| **Contributing** | Read [`AGENTS.md`](AGENTS.md) and the SAND-* board under [`governance/`](governance/). Pipeline and scoring changes go to their standalone repositories, never into `vendor/`. The hub [contributing guide](https://github.com/LLM-Mailroom-Services/Digital-Mailroom/blob/main/CONTRIBUTING.md) covers the import into Digital-Mailroom. |
| **Security** | Report vulnerabilities, including leaked tokens, privately as described in the hub [security policy](https://github.com/LLM-Mailroom-Services/Digital-Mailroom/blob/main/SECURITY.md), which also routes package-code issues to this repository. |
| **License** | The code is under the [MIT License](LICENSE), as in the Digital-Mailroom hub. If you use it in research or teaching, please cite it with [`CITATION.cff`](CITATION.cff) (GitHub's "Cite this repository" button). Fixture attributions are in [`data/fixtures/ATTRIBUTION.md`](data/fixtures/ATTRIBUTION.md). |

---

<div align="center">

**[Digital-Mailroom](https://github.com/LLM-Mailroom-Services/Digital-Mailroom)** ·
**[llm-mailroom](https://github.com/Exios66/llm-mailroom)** ·
**[llm-dojo-scoring](https://github.com/Exios66/llm-dojo-scoring)** ·
**[The-Mailroom](https://github.com/Exios66/The-Mailroom)** ·
**[local-mailroom-sandbox](https://github.com/Exios66/local-mailroom-sandbox)** ·
**[Mailroom-Corpus-EDA](https://github.com/Exios66/Mailroom-Corpus-EDA)** ·
**[mailroom-ml](https://github.com/LLM-Mailroom-Services/mailroom-ml)**

<sub>local-mailroom-sandbox · one of the Mailroom constellation's independent source repositories, with shared interfaces.</sub>
<br/>
<sub>Core packages integrate in Digital-Mailroom; mailroom-ml is a standalone contractor.</sub>
<br/>
<sub>🧪 <i>Mock first, then local, then scored.</i> · Artwork: <a href="docs/assets/readme/README.md">design and regeneration</a></sub>

</div>
