# Agent experiment instructions and template audit

Checked on 2026-12-01 against starting revision
`6cc8f74a01e22fd1abe5b7680b479ecb3657ca90` and the accompanying working diff.
This is an instruction/template and viewer-access audit, not a fresh experiment
or a verification of every behavioral guard in the regression catalog.

## Findings and corrections

- The [critical regression catalog](../critical-regressions.md) had 47 rows;
  the PR template listed only 13. The template now covers every row, and a
  count-independent test rejects missing, duplicated or reordered row IDs.
  Another guard verifies explicit test-file and full test-node references;
  the audit found all 73 cited guard files and 73 direct node references present.
- A single [agent experiment guide](../agent-experiments.md) now connects the
  existing experiment, dispatch, regression and viewer contracts. Root agent
  instructions, the docs index, roster, experiment guide and viewer references
  link it. The guide includes structured MCP discovery/delegation, run ownership,
  bounded retries, time allocation, evidence and human gates.
- New dispatch and experiment brief templates capture checkout/source identity,
  selection and lock provenance, regression evidence, resource limits and
  observation/recovery handoffs. The dispatch template is exercised through the
  real validator. PR/commit and label-pass templates carry the same evidence
  requirements; label passes record their actual model instead of a fixed example.
- The shared framework was refreshed in all nine roster agent prompts and their
  Cursor adapters using project-only synchronization. Persona bodies were
  preserved. The provenance page now distinguishes upstream persona origins
  from locally managed tails/frontmatter and names the actual manifest.
- Eight missing list-spacing blank lines in the field-level review plan were
  corrected mechanically so the repository-wide Markdown gate passes. No plan
  behavior or acceptance was changed.

## Verification

Commands used Python 3.11 with `PYTHONPATH="$PWD/src"`; execution preflight
confirmed the package came from this checkout. `sandbox` was absent from PATH,
so CLI checks used `python -m mailroom_sandbox.cli`. The interpreter lacks
pytest-xdist; focused pytest ran in its single default process, without coverage.

| Check | Outcome |
| --- | --- |
| `python -m pytest -q tests/test_docs_drift.py tests/test_doc_paths.py tests/test_agent_dispatch.py tests/test_portable_paths.py --no-cov` | 69 passed |
| New PR parity guard against the starting revision's template, in a temporary copy | Negative control refused the old 13-item template; current template passed |
| `python scripts/check_cli_surface.py --check` | CLI reference current |
| `python -m mailroom_sandbox.cli subagents sync --harness project --check` | No drift in either adapter |
| `python -m mailroom_sandbox.cli subagents doctor --no-global --json` | No failures or framework drift; existing Node 22 versus eve's Node 24 requirement warning remains |
| `python -m ruff check tests/test_agent_dispatch.py tests/test_docs_drift.py` | Passed |
| `npx --yes markdownlint-cli2@0.18.1` and `git diff --check` | Passed |
| Seven viewer/observer command examples parsed through `build_parser()` | Accepted without executing commands |

The synthetic watcher was opened through T3 preview tools; its MOCK/no-inference
label, SSE state and pipeline panel rendered. A floor sample in a dedicated
gitignored scratch base loaded with DEBUG pressed; selecting `intake` updated
the node query and selected node. A terminal `watch --once --no-logs --no-bell`
rendered that labeled replay, and the command TUI accepted `help watch` and
`exit`. Both resident viewers exited normally on Ctrl-C and their preview tabs
were closed. No displayed replay metric is model evidence.

The offline frozen environment setup lacked a cached `pyarrow` wheel. Its newly
created incomplete environment was preserved inside the task's gitignored
directory, explicitly marked not for reuse; the initially absent `.venv` path
was restored to absence. The floor launcher prefers a checkout `.venv` when
present, which exposed this condition; the guide now explains that prerequisite.
No dependency, vendor pin or experiment lock was changed.

## Regression scope and remaining acceptance

- Row 6: checkout/import preflight verified execution identity; project-only
  sync preserved persona bodies and left global/sibling installations alone.
- Row 8: viewer checks used labeled simulated artifacts, with no measured
  model-quality, latency or spend claim.
- Row 11: the new template-parity guard preserves every catalog row at the PR
  entry point. Existing coverage and hosted merge gates remain unchanged.
- Rows 20, 21 and 24: viewer access/filter/source limitations are documented;
  the smoke proves access and node selection, not full viewer behavior coverage.
- Row 25: the label-pass template now requests actual model identity; label
  admission/export behavior is unchanged.
- Other catalog rows remain applicable at assignment/review time. This diff
  changes no selection, truth, transport, pricing, scoring, routing, retry or
  execution implementation. No rb1 campaign artifact or CP gate was changed;
  campaign reviewers are routed to the existing checklist and current contract.

Full hosted suites/coverage, live provider authentication, paid runs, remote
Modal parity and human campaign gates were not exercised. External release,
price, model-availability and issue-status facts were outside this audit; no
current claim about them is inferred. The next review should inspect the final
diff and run required hosted checks on its committed head before merge.
