#!/usr/bin/env bash
# Fails CI when a commit message or the pull request title/description carries a
# claude.ai link, a Claude-Session trailer or a "Generated with Claude Code"
# footer. Run by the `no-session-links` job on Azure Pipelines
# (azure-pipelines.yml) and on CircleCI (.circleci/config.yml, through the shim
# .circleci/check_no_session_links.sh). Outside CI it checks origin/main..HEAD.
#
#   On main: checks the commit at HEAD (the squash-merge message).
#   On a branch or pull request: checks every commit not yet on the base branch
#   (origin/<target branch> for an Azure PR build, origin/main otherwise), and
#   the pull request's title and description when the CI reports a pull request.
#
# Pull request text is read from the public GitHub API without credentials
# (GITHUB_TOKEN is used when set). When the API cannot be reached the
# description check warns and is skipped; the commit check still gates.
# SESSION_LINKS_GITHUB_API overrides the API base URL (tests use it).
set -euo pipefail

PATTERN='https?://(www\.)?claude\.ai|claude\.ai/[[:alnum:]]|claude\.com/(code|project|chat|artifact|share)|^[[:space:]]*Claude-Session:|Generated (with|by) \[Claude Code\]|^[[:space:]>*_]*(🤖[[:space:]]*)?Generated (with|by) Claude Code'
API_BASE="${SESSION_LINKS_GITHUB_API:-https://api.github.com}"
status=0

# --- Which CI, which branch, which pull request ---------------------------
on_main=false
base=main
pr_apis=()     # GitHub API URLs of the pull request(s) to check
if [ -n "${TF_BUILD:-}" ]; then
  # Azure Pipelines (predefined variables, exposed as environment variables).
  if [ "${BUILD_REASON:-}" = "PullRequest" ]; then
    target="${SYSTEM_PULLREQUEST_TARGETBRANCH:-main}"
    base="${target#refs/heads/}"
    if [ -n "${SYSTEM_PULLREQUEST_PULLREQUESTNUMBER:-}" ] && [ -n "${BUILD_REPOSITORY_NAME:-}" ]; then
      pr_apis+=("$API_BASE/repos/${BUILD_REPOSITORY_NAME}/pulls/${SYSTEM_PULLREQUEST_PULLREQUESTNUMBER}")
    fi
  elif [ "${BUILD_SOURCEBRANCH:-}" = "refs/heads/main" ]; then
    on_main=true
  fi
  head="${BUILD_SOURCEVERSION:-HEAD}"
else
  # CircleCI, or a local run (no CI variables: a branch check against origin/main).
  [ "${CIRCLE_BRANCH:-}" = "main" ] && on_main=true
  head=HEAD
  # CircleCI exposes every PR that contains the build in CIRCLE_PULL_REQUESTS (comma
  # separated); CIRCLE_PULL_REQUEST names only one of them. Check them all.
  prs="${CIRCLE_PULL_REQUESTS:-${CIRCLE_PULL_REQUEST:-}}"
  if [ -n "$prs" ]; then
    IFS=',' read -ra pr_list <<< "$prs"
    for pr_url in "${pr_list[@]}"; do
      api="$API_BASE/repos/${pr_url#https://github.com/}"
      pr_apis+=("${api/\/pull\//\/pulls\/}")
    done
  fi
fi

# --- Commit messages ------------------------------------------------------
if [ "$on_main" = true ]; then
  range=("$head" -1)
else
  if ! git fetch -q origin "$base:refs/remotes/origin/$base"; then
    echo "error: cannot fetch origin/$base" >&2
    exit 1
  fi
  range=("origin/$base..$head")
fi

if ! commits=$(git rev-list "${range[@]}"); then
  echo "error: cannot read commits in ${range[*]}" >&2
  exit 1
fi
bad=()
for c in $commits; do
  if git log -1 --format=%B "$c" | grep -Ei "$PATTERN" >/dev/null; then bad+=("$(git log -1 --format='%h' "$c")"); fi
done
if [ ${#bad[@]} -gt 0 ]; then
  # Name the commits only: printing the matched text would leak it into public CI logs.
  echo "error: ${#bad[@]} commit message(s) in ${range[*]} carry a claude.ai link, session trailer or Claude Code footer:" >&2
  printf '  %s\n' "${bad[@]}" >&2
  echo "Reword them before they are pushed (see .gitmessage); for pushed commits, ask the owner." >&2
  status=1
else
  echo "ok: no session links or footers in commits (${range[*]})"
fi

# --- Pull request title and description (they become the squash-merge message)
if [ ${#pr_apis[@]} -gt 0 ]; then
  auth=()
  [ -n "${GITHUB_TOKEN:-}" ] && auth=(-H "Authorization: Bearer $GITHUB_TOKEN")
  for api in "${pr_apis[@]}"; do
    if body=$(curl -fsSL --connect-timeout 10 --max-time 30 "${auth[@]}" -H "Accept: application/vnd.github+json" "$api" \
        | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("title") or ""); print(d.get("body") or "")'); then
      if printf '%s\n' "$body" | grep -Ei "$PATTERN" >/dev/null; then
        echo "error: the title or description of $api carries a claude.ai link or a Claude Code footer. Edit it, then re-run this job." >&2
        status=1
      else
        echo "ok: no session links or footers in the title or description of $api"
      fi
    else
      echo "warning: could not read $api from the GitHub API; description not checked" >&2
    fi
  done
else
  echo "note: no pull request for this build; description not checked"
fi

exit $status
