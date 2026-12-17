# <Project> – Implementation Plan

Status is tracked by the checkboxes below. The harness ticks each task in the PR that implements it.

---

## 1. Architecture overview

<diagram or short description: components, how they talk, where data lives>

### Repository layout
```
<tree>
```

### Key technical decisions
| Area | Choice | Why |
|---|---|---|
| | | |

## 2. Data model (initial)
```
<tables / entities>
```

## 3. Delivery plan – milestones as PR stacks

Each milestone is a stack of small PRs (~200–400 lines), each with its own tests, merged bottom-up.

### M0 – Foundations
- [ ] **M0.1** Repo scaffolding: layout, .gitignore, .editorconfig, README
  - Accept: <...>
- [ ] **M0.2** <Backend/app> skeleton with test setup and a health check
  - Accept: <test command> runs at least one passing test
- [ ] **M0.3** CI workflow running build, lint and all tests on every pull request (any base branch)
  - Accept: workflow triggers on `pull_request` without a branch filter, and on pushes to main
  - Accept: jobs are named as in `docs/WORKFLOW.md`, plus a gate job `ci-ok` that `needs:` all of them, runs `if: always()`, and fails unless each succeeded or was skipped
- [ ] **M0.4** E2E harness with one smoke test, run in CI
  - Accept: CI job `e2e` runs it and is in `ci-ok`'s `needs`

### M1 – <First vertical slice>
- [ ] **M1.1** <...>
  - Accept: <...>

## 4. Testing strategy
- Unit: <...>
- Integration: <...>
- E2E: <...>
- CI runs everything on every PR. A PR merges only when green and reviewed.

## 5. Open questions
- [ ] **Q0** Turn on required checks: once M0.3 has merged, run phase 2 from `docs/harness/ROUTINE_SETUP.md` so GitHub requires `ci-ok`, then tick this.
  Blocks: M0.4
- [ ] **Q1** <question>
  Blocks: <milestone or task ids, or omit if it blocks nothing>
