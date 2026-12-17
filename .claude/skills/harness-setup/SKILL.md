---
name: harness-setup
description: After planning, turn the project's workflow and check decisions (docs/WORKFLOW.md) into harness.toml, the cloud environment and GitHub setup scripts, and a project-specific docs/harness/ROUTINE_SETUP.md. Use when plan-project has finished, when the user says "set up the harness / routine", or after CI jobs, checks or the toolchain change.
---

# Set up the harness for this project

Input: the finished plan. Output: everything the user needs to switch the harness on, specific
to this project, so they follow one checklist instead of working it out from a generic guide.
You write files; the user runs the commands that touch GitHub and claude.ai.

## 1. Read and check the decisions
Read `docs/WORKFLOW.md`, `docs/TECHSTACK.md`, `CLAUDE.md`, the plan and `harness.toml`.

`docs/WORKFLOW.md` must exist and be complete. If it's missing (a project planned before this
skill existed) or has `<placeholders>`, fill the gaps with the user now, using the questions in
step 7 of the **plan-project** skill, and write them into `docs/WORKFLOW.md` first.

Then check it against the plan, and fix or ask about every mismatch before generating anything:
- Each CI job and author check names an `After`/`Added by` task that exists, and that task's
  `Accept:` lines create it. Job names match the plan word for word.
- A gate job (`ci-ok` or whatever WORKFLOW names) exists in the CI task, and later job-adding
  tasks add their job to its `needs`.
- The required-checks checkpoint question exists and blocks the task after the CI task.
- Every command in the author checks only uses tools the cloud environment section installs or
  the base image has. Every download host is in the allowlist.
- Checks that need another OS or hardware are CI-only, not author checks.

## 2. Write `harness.toml`
Keep its comments. Set from `docs/WORKFLOW.md`:
- `repo`, `trusted`, `max_open_prs`, `max_review_rounds`, `max_fix_rounds`, `merge_method`,
  `manual`, `branch_prefix`, `context_docs` (must include `docs/WORKFLOW.md`).
- The run loop: `max_actions_per_run`, `run_budget_minutes` (must be under the schedule
  interval), `ci_wait_minutes`. The cloud environment's `BASH_MAX_TIMEOUT_MS` must be at least
  (`ci_wait_minutes` + 5) × 60000, or `harness.py wait` gets cut off.
- `required_checks = ["ci-ok"]` (the gate job's name). This is safe from day one: the harness
  ignores required checks until a branch contains `.github/workflows/`.
- `[checks] local`: one entry per author check, in the order they should run (fast first). A
  command needed from the start is a plain string; one that needs a task is
  `{ run = "<command>", after = "<task id>" }`. The harness skips it until that task is ticked.
- Leave `paused = true`.

Run `python3 scripts/harness/harness.py validate` and `python3 scripts/harness/harness.py checks`.
Both must work.

## 3. Write the scripts (`scripts/harness/`)
Use the templates in this skill's `templates/` folder. Replace every `<placeholder>`; don't
leave commented-out examples for things the project doesn't need.

- **`cloud-env-setup.sh`**: the cloud environment's setup script. Installs exactly the tools in
  WORKFLOW's cloud environment section at the pinned versions (official binaries or apt; verify
  checksums where the project already pins them, e.g. reuse its toolchain fetcher once that task
  has merged, by guarding on the file existing). Warms dependency caches only for files that
  exist. It must finish in about 5 minutes to be cached, so no full builds. Idempotent. Ends by
  printing each tool's version.
- **`verify-env.sh`**: run in the cloud during the dry run. For each tool the author checks need,
  prints its version or `MISSING`; for each allowlisted host, tries an HTTPS HEAD request and
  prints `ok`/`BLOCKED`; runs `python3 scripts/harness/harness.py checks` and `validate`. Exits
  non-zero if anything is missing or blocked. Never prints environment variables.
- **`setup-project.sh`**: wraps the generic `setup-github.sh` with this repo's values:
  `phase1` (labels, merge settings, ruleset with no required checks) and `phase2` (the same,
  requiring the gate job). If the user runs setup from Windows, also write
  **`setup-project.ps1`** that finds Git Bash (`$env:ProgramFiles\Git\bin\bash.exe`) or WSL and
  runs `setup-project.sh` with the same argument, and checks `gh auth status` first.

Mark the `.sh` files executable in git: `git update-index --chmod=+x <file>` after adding them.

## 4. Write `docs/harness/ROUTINE_SETUP.md`
From `templates/ROUTINE_SETUP.md`: a numbered checklist with this project's real values: the
exact commands (in the user's shell), environment name, the allowlist hosts as a copyable list,
env vars, the setup script to paste, routine name, schedule, model and prompt, the dry run, and
the check rollout table (which job arrives with which task, and the phase 2 step at the
checkpoint question). Overwrite the generic file the starter shipped with. Say at the top that it
was generated from `docs/WORKFLOW.md`.

## 5. Hand over
- Show the user the list of files written, and anything you changed in the plan or WORKFLOW.
- These go to `main` through a PR like any plan change (the ruleset isn't on yet, so a direct
  commit also works if they prefer: ask).
- Walk them to step 1 of their `ROUTINE_SETUP.md`. Don't run `setup-project` or anything else
  that changes GitHub settings yourself unless they ask you to.
- Remind them: re-run this skill whenever a CI job, author check, toolchain or harness setting
  changes, after updating `docs/WORKFLOW.md`.
