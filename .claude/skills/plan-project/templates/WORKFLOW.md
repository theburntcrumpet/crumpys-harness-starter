# <Project> – Workflow, checks and environment

The decisions the harness needs before it can run. `plan-project` writes this file with you;
`harness-setup` turns it into `harness.toml`, the setup scripts and `docs/harness/ROUTINE_SETUP.md`.
Change a decision here first, then re-run `harness-setup`.

## Repository
| Decision | Value |
|---|---|
| GitHub repo | `<owner>/<name>` |
| Visibility | public / private (private needs a paid GitHub plan for the branch ruleset) |
| Trusted logins (comments that count) | `<owner>` |
| Where you run one-off setup commands | PowerShell + Git Bash / WSL / macOS / Linux, with `gh` logged in |

## CI
Every job, the task that adds it, and whether a merge waits for it. All jobs run on
`pull_request` with **no branch filter** (stacked PRs target other PR branches).

| Job (`name:` as GitHub shows it) | Runs | Runner | Added by | Gates merge |
|---|---|---|---|---|
| `ci-ok` | aggregate: passes only if every job in `needs` passed or was skipped | ubuntu-24.04 | <CI task id> | yes (the only required check) |
| `<job>` | `<commands>` | ubuntu-24.04 | <task id> | via `ci-ok` |

- **Gate job:** `ci-ok` is the one check GitHub and the harness require. Every task that adds a
  job adds it to `ci-ok`'s `needs`. The required check never has to change as jobs are added.
- **Slow or flaky jobs:** <e.g. e2e runs on every PR, or only on the top of the stack; retries>
- **Not gating:** <jobs that report but don't block merges, if any, and why>

## Checks the author runs before pushing (in the cloud session)
Fast commands only; CI is still the gate. `After` = the task that creates what the command
needs; the harness skips it until that task is ticked.

| Command | After | Needs in the cloud environment |
|---|---|---|
| `<command>` | — | <tool> |
| `<command>` | <task id> | <tool> |

Checks that **can't** run in the cloud session (OS-specific, GPU, hardware) and stay CI-only:
- <e.g. Windows job>

## Cloud environment
| Decision | Value |
|---|---|
| Environment name | `<project>-harness` |
| Base image already has | Python 3, Node 22/24, OpenJDK 21 + Maven/Gradle, Docker, uv/poetry/pytest/ruff |
| Install in the setup script | <runtimes, compilers, CLIs, with pinned versions> |
| Pre-fetch / warm caches | <dependency downloads, docker images> |
| Network access | Limited + package managers, plus these hosts: <hosts> |
| Environment variables | `BASH_DEFAULT_TIMEOUT_MS=<ms>`, `BASH_MAX_TIMEOUT_MS=<ms>` (at least (`ci_wait_minutes` + 5) × 60000, for `harness.py wait`), <others> |
| Secrets | none (the harness needs none; never put tokens here) |

## Harness behaviour
| Setting | Value | Why |
|---|---|---|
| Schedule | hourly | <usage vs speed> |
| Model | <strongest coding model> | review quality is the point |
| `max_actions_per_run` | 6 | actions per run; lower spreads usage out |
| `run_budget_minutes` | 45 | under the schedule interval |
| `ci_wait_minutes` | 20 | longest a run waits for CI before ending |
| `max_open_prs` | 3 | how far implementation runs ahead of CI and review |
| `max_review_rounds` / `max_fix_rounds` | 3 / 3 | |
| `merge_method` | merge | one bisectable merge per task |
| `manual` | [] | <milestones or tasks a human does> |
| `branch_prefix` | "" | |

## Human checkpoints
Where the harness stops and opens an issue for you, beyond the built-in ones (questions,
`ask` issues, stuck PRs, plan complete):
- **Turn on required checks** (`Q<n>`, blocks the task after the CI task): run
  `harness-setup`'s phase 2 command so GitHub enforces `ci-ok`, then tick the question.
- <e.g. look at the app at the end of M1 before the harness continues: `Q<n>` blocking M2>
