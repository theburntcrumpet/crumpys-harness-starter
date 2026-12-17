---
name: plan-milestone
description: Plan further work for a project the harness is building - add milestones and tasks, answer open questions, or convert an existing plan into harness format. Use when the harness says the plan is complete or blocked, or the user wants to change what gets built next.
---

# Plan the next milestones

## First, look at where things are
- `python3 scripts/harness/harness.py status` (needs `gh` authenticated locally), or read the plan
  and the open `harness` issues and PRs.
- Read `CLAUDE.md`, `docs/SUMMARY.md`, `docs/FEATURES.md`, and the plan's architecture and
  data-model sections, so new work fits what exists. Skim the code for the areas the new work touches.

## Then, depending on what the user wants

**Answer a blocking question**: write the decision under the question, tick it
(`- [x] **Q3** ... Decided: per book, defaulting from the user's profile`), and update any task
`Accept:` lines the answer affects. If the harness opened an `ask-<task>` issue, put the answer
in the plan under that task, then close the issue.

**Add work**: interview the user about the next slice (the same questions as the **plan-project**
skill, scoped to the new features), then append milestones with the next free `M` number. Follow
`docs/harness/PLAN_FORMAT.md` and the plan rules in plan-project: PR-sized tasks, in build order,
each with `Accept:` lines and its own tests. Decisions go in the plan, and unknowns become
blocking questions. Update `docs/FEATURES.md` to match.

**Change course**: edit or remove unticked tasks freely. Never untick a merged task. Add a new
task to change something that already exists. If PRs are in flight for tasks you're changing,
tell the user to close them first (the harness won't touch closed PRs).

**Convert an existing plan**: rewrite its delivery section into milestone headings and
`- [ ] **Mx.y**` tasks, keeping the wording. Tick what's already built (check the code and
git history, don't assume). Turn open questions into `**Qn**` items with `Blocks:`. List
anything a human is doing in `manual` in `harness.toml`.

**New CI jobs, checks or tools**: if the new work adds a CI job, an author check or a tool the
cloud environment lacks, update `docs/WORKFLOW.md` (with the task that adds each one) and the
tasks' `Accept:` lines, then use the **harness-setup** skill to regenerate `harness.toml`, the
setup scripts and `docs/harness/ROUTINE_SETUP.md`. Tell the user what to change in the cloud
environment.

## Always finish with
- `python3 scripts/harness/harness.py validate` passes.
- A short read-back for the user: what's next, how many tasks, and what's still blocked.
- These edits go to `main` through a normal PR the user merges (or a direct commit if they say
  so). The harness reads the plan from `main` only, so nothing changes until it lands.
- If `paused = true`, remind them to flip it when they're ready.
