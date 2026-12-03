# Hosted CI: Azure Pipelines

The repository's hosted CI is configured for Azure Pipelines in
[`azure-pipelines.yml`](../azure-pipelines.yml) at the repository root, pending the
owner's [one-time setup](#one-time-owner-setup) and a first run
([verification status](#verification-status)). The file is
a port of the CircleCI configuration, which stays in [`.circleci/`](../.circleci/config.yml)
and defines the same jobs, so the owner can re-enable it; both can run side by side. GitHub Actions stays off by
repository policy: do not add `.github/workflows/`.

As of 2026-12-01, CircleCI still receives the repository webhook but rejects new pipelines
with a project-suspended permission error (pipeline `9087031b-d805-4231-97a2-62687a966245`).
Earlier current-head results remain historical evidence; for example, all six gates passed on
PR #537 at `1ef3117fc165579a94fe146cf74bc31295c54d0f`. Azure has no verified first run.
Restore a hosted provider before treating new full-suite or coverage checks as verified.

The scheduling, cache and coverage rationale in the
[CircleCI guide](../.circleci/README.md) applies unchanged to both services (file-level
xdist scheduling, `PER_TEST_XDIST_FILES`, the combined 84% floor, local verification
policy). This page records what is specific to Azure.

## Jobs

Job display names equal the CircleCI job names, so the checks are recognisable. Azure
job identifiers cannot contain hyphens, so two internal ids differ
(`no_session_links`, `notebook_regressions`).

| Job | Commands | Difference from CircleCI |
| --- | --- | --- |
| `lint` | `pip install -r .circleci/lint-requirements.txt`, then ruff, bandit, yamllint, shellcheck and `npx --yes markdownlint-cli2@0.18.1` | Python 3.11 and Node 24 from the `UsePythonVersion` and `UseNode` tasks; pip and npm caches through `Cache@2` |
| `checks` | `build_hub.py --check`, `sync_requirements.py --check`, `check_cli_surface.py --check`, `sandbox runbook check`, `sandbox report build --campaign rb1 --check`, `build_decisions_report.py --check`, `scripts/sand032/rerender.py --check`, `scripts/mislabel_catalogue.py --check` | None in the commands |
| `test` | `pytest -q -n "${SANDBOX_XDIST:-2}" --dist loadfile -m "not local_llm" ... --cov --cov-fail-under=0` on this shard's files | `parallel: 8`; files are split by [`scripts/ci/shard_tests.py`](../scripts/ci/shard_tests.py), not by recorded timings |
| `notebook-regressions` | notebook dependencies, then `pytest -q -n 0 --no-cov tests/test_notebook.py tests/test_notebooks.py tests/test_prep.py` | None in the commands |
| `coverage` | `coverage combine` of all 8 shard data files (fails unless all 8 are present), `coverage report` (enforces `fail_under = 84` from `pyproject.toml`), `coverage xml` | Shard data arrives as pipeline artifacts instead of a CircleCI workspace |
| `no-session-links` | [`scripts/ci/check_no_session_links.sh`](../scripts/ci/check_no_session_links.sh) | Reads Azure's predefined variables; see below |

Triggers: pushes to `main` (`trigger`) and every pull request, whatever its target
branch (`pr`). Every job checks out the full history (`fetchDepth: 0`), as CircleCI's
checkout does; the guard needs the commits not yet on the base branch.

Test results are published with `PublishTestResults@2` and stored as pipeline
artifacts even when a shard fails; coverage is published with
`PublishCodeCoverageResults@2` and stored as the `coverage-attempt<n>` artifact.

### Re-running after a failure

Use **Rerun failed jobs**, not **Rerun all jobs**. Each successful shard publishes its
coverage data once, as `coverage-data-<shard>`, and the `coverage` job needs exactly one
file per shard. Re-running a shard that already succeeded would publish that name again
and fail. A failed shard published nothing, so re-running it is safe. To run everything
again, queue a new run instead.

### Coverage paths

Shards run on separate agents, so their checkouts need not share a path.
`relative_files = true` under `[tool.coverage.run]` in `pyproject.toml` records file names
relative to the checkout, so `coverage combine` merges each source file into one entry.
Without it, data from two different checkout paths lists every file twice and understates
the total that `fail_under = 84` is checked against.

### Test shards

Azure has no equivalent of `circleci tests split --split-by=timings`.
`scripts/ci/shard_tests.py --shard <n> --total 8` (called with
`System.JobPositionInPhase` and `System.TotalJobsInPhase`) assigns every
`tests/test_*.py` file to exactly one shard, largest files first, to the shard with
the smallest byte total. The union of the shards is the whole suite, no file is split
between shards (`--dist loadfile` relies on that), and an empty shard fails instead of
letting pytest fall back to the whole suite. `tests/test_ci_scripts.py` checks the
partition. Byte size is only a proxy for run time, so shards are less even than
CircleCI's timing split.

Each shard keeps two xdist workers (`SANDBOX_XDIST=2`), as on CircleCI's `medium`
resource class. A Microsoft-hosted Linux agent has more cores; raise the worker count
with the `SANDBOX_XDIST` pipeline variable only after comparing completed hosted runs.

### Dependency sources

No job fetches sibling checkouts. On CircleCI the checkout sits in `~/project` with no
`llm-dojo-scoring` or `llm-mailroom` beside it, so `tests/test_vendor_drift.py` skips
its standalone comparison there; the Azure checkout (`$(Pipeline.Workspace)/s`) has no
siblings either, so it skips the same way. Byte identity of `vendor/` against the pins is
therefore checked by the vendor refresh tooling, not by hosted CI, on both services.

### no-session-links

The guard is CI-agnostic. On Azure it reads `TF_BUILD`, `BUILD_REASON`,
`BUILD_SOURCEBRANCH`, `BUILD_SOURCEVERSION`, `SYSTEM_PULLREQUEST_TARGETBRANCH`,
`SYSTEM_PULLREQUEST_PULLREQUESTNUMBER` and `BUILD_REPOSITORY_NAME`:

- a push to `main` checks the commit at `HEAD` (the squash-merge message);
- a pull request build checks every commit in `origin/<target branch>..HEAD` and the
  pull request's title and description through the public GitHub API.

When the API cannot be reached (or rate-limits the shared hosted IP), the description
check prints a warning and is skipped; the commit check still gates. Azure does not
rebuild when a pull request's title or description is edited: re-run the
`no-session-links` job by hand after such an edit. CircleCI runs the same script through
the shim [`.circleci/check_no_session_links.sh`](../.circleci/check_no_session_links.sh).

### Secrets and forks

The pipeline uses no secrets, service connections or variable groups, and
`SANDBOX_LOCAL_LLM` and `SANDBOX_SERVICE_SMOKE` stay unset. Pull requests from forks
therefore run it without exposing anything. Keep the pipeline setting that makes
secrets available to fork builds turned off.

## One-time owner setup

Only a human with the repository's admin rights can do these steps.

1. Create an Azure DevOps organization, and in it a **public** project (free
   Microsoft-hosted parallel jobs apply to public projects).
2. Install the Azure Pipelines app from the GitHub Marketplace on this repository
   only, and authorize it for the new project.
3. In the project, create a pipeline from GitHub, pick this repository and choose
   the existing `azure-pipelines.yml`. Name it after the repository.
4. Submit the free parallelism grant request at `aka.ms/azpipelines-parallelism-request`
   for the organization. Approval can take several business days; until it is granted,
   hosted jobs queue and do not start.
5. After the first completed run, read the check names GitHub shows for the jobs and
   optionally mark `lint`, `checks`, `test`, `notebook-regressions`, `coverage` and
   `no-session-links` as required in the branch protection rule for `main`. Remove
   the `ci/circleci: *` required checks if CircleCI is not re-enabled, or merges stay
   blocked.

## Verification status

The pipeline file parses and every command in it was run locally (focused tests only
for `test` and `coverage`). No Azure run has executed it yet, so no hosted gate runs
until the owner finishes the setup above. The task names, the artifact hand-off between
shards and `coverage`, the cache keys and the GitHub check names stay unverified until
the first hosted run. Record that run's id and results
before relying on it as a merge gate.
