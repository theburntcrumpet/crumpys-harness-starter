# Harness starter

A starting point for projects that Claude builds autonomously from a written plan, as stacks of
small, independently reviewed PRs, running on your Claude subscription as a Claude Code routine.

## New project
1. Create a repo from this template (GitHub "Use this template") and clone it.
2. Open it in Claude Code or Claude Desktop and say **"plan this project"** (the `plan-project`
   skill). It interviews you and writes `docs/`, `CLAUDE.md`, the implementation plan and
   `harness.toml`. Merge that to `main`.
3. Follow [`docs/harness/ROUTINE_SETUP.md`](docs/harness/ROUTINE_SETUP.md): run the GitHub setup
   script, create a cloud environment, and create the hourly routine.
4. Set `paused = false`. The harness builds M0, M1, ... and opens an issue whenever it needs you,
   including when the plan is done.
5. When it's done, use the `plan-milestone` skill for the next phase. Once the project has users,
   take over the reviews yourself.

## Existing project
Copy these into the repo, then use the `plan-milestone` skill to convert your plan:
```
harness.toml
scripts/harness/
.claude/skills/{harness-tick,implement-task,review-pr,address-review,plan-milestone,plan-project,harness-status}/
docs/harness/
```
Add the "Working with the plan harness" section from
`.claude/skills/plan-project/templates/CLAUDE.md` to your `CLAUDE.md`.

## How it works
See [`docs/harness/README.md`](docs/harness/README.md).
