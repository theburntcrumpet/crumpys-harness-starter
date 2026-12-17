#!/usr/bin/env bash
# One-time GitHub setup for the plan harness. Run locally with `gh` logged in as the repo owner.
#
#   scripts/harness/setup-github.sh owner/repo "Check name 1" "Check name 2" ...
#
# - creates the harness labels
# - turns on merge commits and auto-delete of merged branches (GitHub then retargets stacked PRs)
# - adds a ruleset on the default branch: PRs only, no force-push/deletion, required checks,
#   NO bypass actors (routines act as you, so a bypass for you is a bypass for the harness too)
# Safe to re-run: the ruleset is updated in place.
set -euo pipefail

REPO="${1:?usage: setup-github.sh owner/repo [required check names...]}"
shift
CHECKS=("$@")

# python3 on Linux/macOS; on Windows Git Bash `python3` is often the Store stub, so try `python`.
PY=python3
"$PY" -c 'import sys; assert sys.version_info >= (3, 8)' 2>/dev/null || PY=python
"$PY" -c 'import sys; assert sys.version_info >= (3, 8)' 2>/dev/null || { echo "needs Python 3" >&2; exit 1; }

echo "== labels"
for spec in "harness|5319e7|Managed by the plan harness" \
            "harness:approved|0e8a16|Harness reviewer approved the current head" \
            "harness:changes|d93f0b|Harness reviewer requested changes" \
            "harness:needs-human|b60205|Harness gave up; a human needs to look" \
            "harness:hold|fbca04|Human says: do not merge this yet" \
            "harness:lock|c5def5|The harness's run lock (one closed issue; don't edit)"; do
  IFS='|' read -r name color desc <<<"$spec"
  gh label create "$name" --repo "$REPO" --color "$color" --description "$desc" --force >/dev/null
done

echo "== repo merge settings"
gh api -X PATCH "repos/$REPO" -F allow_merge_commit=true -F delete_branch_on_merge=true >/dev/null

echo "== ruleset on default branch"
checks_json="[]"
if ((${#CHECKS[@]})); then
  checks_json=$(printf '%s\n' "${CHECKS[@]}" | "$PY" -c 'import json,sys; print(json.dumps([{"context": l.strip()} for l in sys.stdin if l.strip()]))')
fi
body=$("$PY" - "$checks_json" <<'PY'
import json, sys
checks = json.loads(sys.argv[1])
rules = [
    {"type": "deletion"},
    {"type": "non_fast_forward"},
    {"type": "pull_request", "parameters": {
        "required_approving_review_count": 0,  # you can't approve your own PRs, and the harness is you
        "dismiss_stale_reviews_on_push": False,
        "require_code_owner_review": False,
        "require_last_push_approval": False,
        "required_review_thread_resolution": False}},
]
if checks:
    rules.append({"type": "required_status_checks", "parameters": {
        "strict_required_status_checks_policy": False,
        "required_status_checks": checks}})
print(json.dumps({
    "name": "harness: protect default branch",
    "target": "branch",
    "enforcement": "active",
    "bypass_actors": [],
    "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
    "rules": rules}))
PY
)
existing=$(gh api "repos/$REPO/rulesets" --jq '.[] | select(.name=="harness: protect default branch") | .id' || true)
if [[ -n "$existing" ]]; then
  gh api -X PUT "repos/$REPO/rulesets/$existing" --input - <<<"$body" >/dev/null
  echo "updated ruleset $existing"
else
  gh api -X POST "repos/$REPO/rulesets" --input - <<<"$body" >/dev/null
  echo "created ruleset"
fi

echo "done. Required checks: ${CHECKS[*]:-(none - every reported check still has to pass for the harness to merge)}"
