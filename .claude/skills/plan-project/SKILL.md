---
name: plan-project
description: Interview the user and write the planning docs for a new project (summary, features, tech stack, CLAUDE.md, implementation plan in harness format, harness.toml) so the autonomous harness can build it. Use when the user wants to start or plan a new project from this starter.
---

# Plan a new project

The output of this skill is what the harness builds from, unattended. Every vague line here turns
into a guess later. Spend the effort now, with the user in the loop.

## 1. Interview (conversation, not a form)
Ask in small batches (use AskUserQuestion where it's available) and follow up on vague answers.
Cover:
1. **What and who**: the problem, who uses it, and what "done" looks like for a first version.
   What's explicitly out of scope.
2. **Features**: walk through the main user journeys. For each one, what the user sees and does,
   on which devices, and any hard constraints (scale, offline, accessibility, languages).
3. **Tech stack**: the user's preferences and constraints (languages, frameworks, DB, hosting,
   containers, OS they develop on). Suggest a stack if they don't care, but make the choice
   explicit with one-line reasons.
4. **Quality bar**: testing expectations (unit, integration, e2e, coverage gate), linting, CI
   provider, release artifacts.
5. **Repo and licence**: repo name, public or private, licence.
6. **Anything the user already has**: existing scripts, designs, data, prior art. Read it if it's
   in the repo.

Record what you couldn't settle as open questions rather than inventing answers.

## 2. Write the docs (from `templates/` in this skill)
- `docs/SUMMARY.md`: one page covering purpose, users, scope, and non-goals.
- `docs/FEATURES.md`: features grouped by area, each with concrete, testable behaviour.
- `docs/TECHSTACK.md`: the stack, with reasons, plus dev environment and testing tools.
- `CLAUDE.md`: commands to build, test and run; repo layout; conventions the code must follow;
  and the harness rules section from the template, kept verbatim.
- `docs/IMPLEMENTATION_PLAN.md`: see below. Must follow `docs/harness/PLAN_FORMAT.md`.
- `harness.toml`: fill in `context_docs` and `[checks] local` (fast commands only), and leave
  `paused = true` until the user has done the routine setup.

## 3. The implementation plan: rules that make the harness work
- **M0 is always foundations**: scaffolding, build, the test setup for each layer, a CI workflow
  that runs on **every** pull request regardless of base branch (stacked PRs target other PR
  branches, so CI must not filter to `branches: [main]`), lint and format, and a smoke e2e test.
  Nothing else can be verified until M0 exists.
- **Milestones are vertical slices**: each one ends with something a user can do, plus its e2e test.
- **Tasks are PR-sized**: around 200-400 lines each, ordered so each builds on the previous one,
  backend before the frontend that uses it, and each with its own tests. Prefer more small tasks.
- **Every task has `Accept:` lines** that a reviewer can check against a diff. "Works well" is not
  a criterion. "Returns 409 when baseVersion is stale" is.
- **Decisions live in the plan**: architecture, data model, API shapes, key libraries. The harness
  implements and doesn't design. Anything undecided becomes `- [ ] **Qn** ... Blocks: <ids>`.
- Include a short testing-strategy section and a data-model section. The reviewer uses both.

## 4. Check and hand over
- `python3 scripts/harness/harness.py validate` must pass.
- Read the plan back to the user as a short summary: milestones, task count, and open questions
  with what they block. Make changes until they're happy.
- Tell them the next step is `docs/harness/ROUTINE_SETUP.md` (or the **harness-setup** skill),
  then set `paused = false`.
