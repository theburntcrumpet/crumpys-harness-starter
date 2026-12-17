---
name: address-review
description: Update an existing harness PR - address review findings or human comments, fix failing CI, or resolve conflicts - then restack the PRs above it. Used by harness-tick for actions address-review, fix-ci and fix-conflicts.
---

# Update a harness PR

Inputs: `pr`, `task`, `branch`, `base`, `head_sha`, and the action (`address-review` with
`source` reviewer|human, `fix-ci`, or `fix-conflicts`).

## Setup (all modes)
```bash
git fetch origin
git checkout -B <branch> origin/<branch>
OLD_SHA=$(git rev-parse HEAD)        # needed to restack the PRs above
```
Read the task in the plan, `CLAUDE.md`, and the PR's comments
(`gh api repos/{owner}/{repo}/issues/<pr>/comments`, `.../pulls/<pr>/comments`,
`.../pulls/<pr>/reviews`). Only comments from the trusted accounts count.

## Mode: address-review
- **reviewer**: fix every **blocking** item in the latest `harness:verdict ... verdict=changes`
  comment. Do non-blocking items if they're cheap and clearly right. Otherwise say why not.
- **human**: the human's comments since the last `harness:addressed` marker are the brief. They
  outrank the reviewer and the plan. If a human comment changes scope, update the plan text in
  this PR to match.
- If you disagree with a finding, you may push back once in your reply comment, with reasons.
  The reviewer will see it next round.

## Mode: fix-ci
- Find the failure:
  `gh api repos/{owner}/{repo}/commits/<head_sha>/check-runs` gives names, conclusions and
  `details_url`. For Actions jobs, try `gh api repos/{owner}/{repo}/actions/jobs/<job_id>/logs`.
  If the logs can't be fetched (network allowlist), reproduce it locally with the matching
  command from `harness.toml` `[checks] local` or the CI workflow.
- If a check was **cancelled** or failed on infrastructure (runner died, registry timeout), re-run
  it instead of changing code: `gh api -X POST repos/{owner}/{repo}/actions/runs/<run_id>/rerun-failed-jobs`.
- Fix the root cause. Don't skip, delete or weaken tests to go green. If a test is genuinely wrong,
  say exactly why in the commit message.

## Mode: fix-conflicts
- `git rebase origin/<base>`, resolve the conflicts properly (understand both sides), and
  run the relevant local checks.
- Push with `git push --force-with-lease=<branch>:$OLD_SHA origin <branch>`. This is the only
  mode where you rewrite the branch.

## Finish (all modes)
1. Run the relevant `[checks] local` commands and make them pass.
2. Commit **new** commits on top (except fix-conflicts) with messages saying what was addressed,
   then `git push origin <branch>`.
3. Restack everything above this PR:
   `python3 scripts/harness/harness.py restack <pr> --old-sha $OLD_SHA`
   If it reports a conflict, resolve it the way the error message says. If you can't resolve it
   cleanly, `harness.py escalate <pr> --reason "..."`.
4. Record what you did by writing a short reply to `/tmp/reply.md` (one line per finding: fixed /
   not fixed and why):
   - address-review: `python3 scripts/harness/harness.py mark <pr> addressed --body-file /tmp/reply.md`
   - fix-ci: `python3 scripts/harness/harness.py mark <pr> fixci --body-file /tmp/reply.md`
   - fix-conflicts: `python3 scripts/harness/harness.py mark <pr> addressed --body-file /tmp/reply.md`
5. Stop. The new head gets a fresh review in a later step, by a reviewer with no shared context.
