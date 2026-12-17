# Setting up the routine

> **This is the generic guide.** Use the `harness-setup` skill after planning: it replaces this
> file with a checklist for your project (exact commands, hosts, setup script, check rollout),
> generated from `docs/WORKFLOW.md`.

About 15 minutes, once per project. You need a Pro or Max plan with Claude Code on the web enabled,
and the Claude GitHub app connected to the repo.

## 1. GitHub (locally, with `gh` logged in)
```bash
scripts/harness/setup-github.sh <owner>/<repo> "<CI check name>" "<another check name>"
```
The check names are your CI jobs' `name:` values, exactly as a PR's checks list shows them.
**No CI yet (new project)?** Run it with just the repo: `scripts/harness/setup-github.sh <owner>/<repo>`.
The harness copes: until a branch contains `.github/workflows/`, "no checks" counts as passing,
and once CI exists every reported check has to be green before it merges. When the M0 CI task
has merged, run the script again with the job names so GitHub enforces them too.

This:
- creates the labels
- turns on merge commits and auto-deleting merged branches
- adds a ruleset so the default branch only changes through PRs with green required checks

The ruleset has **no bypass**: routines push as you, so a bypass for you would be a bypass for
the harness. Plan edits go through a PR too. Rulesets need a public repo, or a paid plan for
private ones.

Make sure CI runs on `pull_request` **without** a `branches:` filter. Stacked PRs target other
PR branches, not `main`.

## 2. Cloud environment (claude.ai/code → environments, or Desktop → Code → environments)
Create an environment for the project:
- **Network access**: Limited, with "Allow package managers" ticked. Add any hosts your toolchain
  downloads from (e.g. a JDK vendor). If CI log fetching fails in fix-ci runs, also add the
  hosts that show up in the error.
- **Setup script**: install the toolchain the image doesn't have, and pre-fetch dependencies, so
  each run starts warm. It must finish in about 5 minutes to be cached. Example skeleton:
  ```bash
  #!/usr/bin/env bash
  set -euo pipefail
  # apt-get install -y <packages>
  # install language runtimes the base image lacks (base has Python 3, Node 22/24, JDK 21, Docker)
  # docker pull <images your tests use>
  ```
- **Environment variables**: `BASH_DEFAULT_TIMEOUT_MS=600000` and
  `BASH_MAX_TIMEOUT_MS=1800000` if your test suites are slow.
- Leave `GH_TOKEN` unset. The built-in GitHub proxy authenticates `gh api` and git for you.

## 3. The routine (claude.ai/code/routines → New, choose Cloud)
- **Repository**: the project.
- **Environment**: the one above.
- **Connectors**: remove them all. The harness doesn't need any.
- **Trigger**: schedule, hourly. Ticks are idempotent, so a missed one doesn't matter.
- **Model**: your strongest coding model. Review quality is the point.
- **Prompt**:
  ```
  Use the harness-tick skill in this repository and follow it exactly: loop until harness.py
  says stop, giving each action to a fresh subagent, then release the run lock.
  Push to the branch names harness.py gives you (not claude/...).
  ```

## 4. Dry run, then go
1. Locally: `python3 scripts/harness/harness.py validate`, then
   `python3 scripts/harness/harness.py next`. This is read-only and shows what the first tick
   would do.
2. With `paused = true` still set, click **Run now** once. The run should report "paused" and
   stop. That proves the environment, clone and Python work.
3. Set `paused = false` (via a PR), then **Run now**. Watch the session: it should implement the
   first task and open a PR.
4. After that it runs itself. Check in with the `harness-status` skill, or just look at the
   `harness` issues.
