# <Project>

<one paragraph: what it is>

## Commands
| What | Command |
|---|---|
| Build | |
| Unit/integration tests | |
| Lint / format | |
| E2E | |
| Run locally | |

## Layout
<where things live>

## Conventions
<patterns the code must follow: error handling, naming, layering, test style, migrations, etc.>

## Working with the plan harness
This repo is built from `docs/IMPLEMENTATION_PLAN.md` by an autonomous harness
(`docs/harness/README.md`). Whether you're the harness or a human-driven session:
- One plan task = one PR, stacked on the previous one. Tick the task in the plan in that PR.
- Don't push to `main`. Don't change `harness.toml` unless the human asks.
- Decisions the plan doesn't make: small and reversible, make them and say so in the PR.
  Otherwise ask (`harness.py ask`), don't guess.
- Tests come with the change, never later.
- A new CI job goes in `ci-ok`'s `needs` in the same PR. Job names and author checks are listed
  in `docs/WORKFLOW.md`; keep them in step.
