# Harness starter

A starting point for projects that Claude builds autonomously from a written plan, as stacks of
small, independently reviewed PRs, running on your Claude subscription as a Claude Code routine.

## New project
1. Create a repo from this template (GitHub "Use this template") and clone it.
2. Open it in Claude Code or Claude Desktop and say **"plan this project"** (the `plan-project`
   skill). It interviews you and writes `docs/`, `CLAUDE.md` and the implementation plan,
   including `docs/WORKFLOW.md`: the CI jobs, the checks, the cloud toolchain and where the
   harness stops for you. Those are decided now, not at setup time.
3. Say **"set up the harness"** (the `harness-setup` skill). It writes `harness.toml`, the
   GitHub and cloud environment setup scripts, and a `docs/harness/ROUTINE_SETUP.md` checklist
   with this project's exact values. Merge all of it to `main`.
4. Follow your `docs/harness/ROUTINE_SETUP.md`: GitHub phase 1, cloud environment, a check of
   that environment, the routine, and a dry run.
5. Set `paused = false`. The harness builds M0, M1, ... and opens an issue whenever it needs you,
   including when the plan is done.
6. When it's done, use the `plan-milestone` skill for the next phase. Once the project has users,
   take over the reviews yourself.

## Existing project
Copy these into the repo, then use the `plan-milestone` skill to convert your plan:
```
harness.toml
scripts/harness/
.claude/skills/{harness-tick,implement-task,review-pr,address-review,plan-milestone,plan-project,harness-setup,harness-status}/
docs/harness/
```
Add the "Working with the plan harness" section from
`.claude/skills/plan-project/templates/CLAUDE.md` to your `CLAUDE.md`, then use `harness-setup`:
it writes `docs/WORKFLOW.md` with you first if it doesn't exist.

## How it works
See [`docs/harness/README.md`](docs/harness/README.md).
