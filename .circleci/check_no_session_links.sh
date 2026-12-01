#!/usr/bin/env bash
# Shim: the guard moved to scripts/ci/check_no_session_links.sh, shared by
# Azure Pipelines (azure-pipelines.yml) and this CircleCI config.
set -euo pipefail
exec bash "$(dirname "$0")/../scripts/ci/check_no_session_links.sh" "$@"
