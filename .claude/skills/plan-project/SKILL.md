---
name: plan-project
description: Interview the user and write the planning docs for a new project (summary, features, tech stack, workflow and checks, CLAUDE.md, implementation plan in harness format) so the autonomous harness can build it. Use when the user wants to start or plan a new project from this starter.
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
7. **Workflow and checks** (do this *after* the plan's M0 is drafted, so the jobs are concrete).
   These decide what the harness can verify and when it stops. Don't leave them for setup time:
   - **CI jobs**: each job's name, what it runs, its runner OS, and the task that adds it.
     Which jobs gate a merge, and which (if any) only report. Slow or flaky jobs (e2e,
     cross-OS) and how to handle them.
   - **Author checks**: the fast commands the harness runs before pushing, and for each one the
     task that creates what it needs (a `cargo test` check is useless until the Rust workspace
     task lands). Which checks can't run in a Linux cloud session at all and stay CI-only.
   - **Cloud environment**: every tool the author and its checks need that the base image lacks
     (base: Python 3, Node 22/24, JDK 21 + Maven/Gradle, Docker), with pinned versions; the
     hosts those downloads come from (network allowlist); slow test suites (Bash timeouts).
   - **Harness behaviour**: schedule (hourly by default; slower saves usage), model,
     `max_open_prs`, review/fix rounds, merge method, milestones the user will do by hand.
   - **Human checkpoints**: where they want the harness to stop for them beyond the built-in
     ones. Always include the required-checks checkpoint (see section 3). Offer one at the end of
     the first user-visible milestone ("look at it before it carries on").
   - **Repo**: `owner/name`, public or private (a branch ruleset on a private repo needs a paid
     GitHub plan), which logins are trusted, and where the user runs one-off setup commands
     (PowerShell with Git Bash or WSL, macOS, Linux).

Record what you couldn't settle as open questions rather than inventing answers.

## 2. Write the docs (from `templates/` in this skill)
- `docs/SUMMARY.md`: one page covering purpose, users, scope, and non-goals.
- `docs/FEATURES.md`: features grouped by area, each with concrete, testable behaviour.
- `docs/TECHSTACK.md`: the stack, with reasons, plus dev environment and testing tools.
- `docs/WORKFLOW.md`: every decision from interview step 7, in the template's tables. This is
  what `harness-setup` builds the scripts and setup guide from, so no `<placeholders>` left: an
  undecided row becomes an open question instead.
- `CLAUDE.md`: commands to build, test and run; repo layout; conventions the code must follow;
  and the harness rules section from the template, kept verbatim.
- `docs/IMPLEMENTATION_PLAN.md`: see below. Must follow `docs/harness/PLAN_FORMAT.md`.
- `harness.toml`: only `context_docs` (include `docs/WORKFLOW.md`). Leave `paused = true`. The
  rest is filled in from `docs/WORKFLOW.md` by `harness-setup`.

## 3. The implementation plan: rules that make the harness work
- **M0 is always foundations**: scaffolding, build, the test setup for each layer, a CI workflow
  that runs on **every** pull request regardless of base branch (stacked PRs target other PR
  branches, so CI must not filter to `branches: [main]`), lint and format, and a smoke e2e test.
  Nothing else can be verified until M0 exists.
- **CI has one gate job** with a fixed name (`ci-ok` by default) that `needs:` every other job,
  runs with `if: always()`, and fails unless each needed job succeeded or was skipped. The CI
  task creates it; every later task that adds a job adds that job to its `needs` (say so in that
  task's `Accept:` lines). Then the required check is one name, decided now, that never changes.
- **Add the required-checks checkpoint**: an open question that blocks the task right after the
  CI task, e.g. `- [ ] **Q1** Turn on required checks: run harness-setup phase 2, then tick this.`
  with `Blocks: M0.5`. GitHub can't require `ci-ok` before it exists (it would block every PR
  before the CI task), so the harness stops there for the user to switch it on.
- **Each job is added by the task that creates what it tests**, and the job names in the plan
  match `docs/WORKFLOW.md` exactly.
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
- Cross-check the plan against `docs/WORKFLOW.md`: every CI job and author check names the task
  that adds it, that task's `Accept:` lines create it, and every tool those commands need is in
  the cloud environment section.
- Read the plan back to the user as a short summary: milestones, task count, CI jobs and when
  each arrives, checkpoints, and open questions with what they block. Make changes until
  they're happy.
- Tell them the next step is the **harness-setup** skill: it writes `harness.toml`, the setup
  scripts and a project-specific `docs/harness/ROUTINE_SETUP.md`.
