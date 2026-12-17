# The plan harness

An autonomous loop that builds a project from `docs/IMPLEMENTATION_PLAN.md` as a stack of small,
reviewed, tested PRs. It runs as a **Claude Code cloud scheduled task** (routine) on your Claude
subscription, and stops when the plan is done or it needs you.

It's meant for hobby projects in their initial build. Once a project gets through its plan, plan
the next phase yourself with the `plan-milestone` skill. For anything that matters, put a human
back in the loop.

## How a run works
Every hour (or however often you schedule it) a fresh cloud session starts with no memory, clones
the repo, and runs the `harness-tick` skill. That session is a **dispatcher**: it loops, asking
`harness.py tick --run <id>` for the next step and giving each heavy action to a **fresh
subagent**, until harness.py says stop:

```
harness.py tick ──► takes the run lock (one run at a time; expires if a run dies)
                ──► merges an approved+green bottom PR, retargets the next one   (cheap, automatic)
                ──► opens "your turn" issues: question, manual milestone, stuck PR, plan complete
                ──► returns ONE heavy action:
                      implement     next task → new PR stacked on top          (implement-task)
                      review        fresh-context review → approve/changes      (review-pr)
                      address-review / fix-ci / fix-conflicts → push + restack  (address-review)
                      idle          nothing to do (waiting on you, or paused) → stop
                                    or waiting on CI → `harness.py wait` blocks, then tick again
                ──► stop once the run budget is used:
                      max_actions_per_run actions, or run_budget_minutes minutes
harness.py release ─► frees the lock for the next run
```

While CI runs on one PR, the next task is already being implemented on top of it (up to
`max_open_prs`), so a run usually does several tasks' worth of steps: implement, review, merge,
implement the next, and so on.

State lives only in the repo and on GitHub, so you can always see it:

| What | Where |
|---|---|
| Which tasks are done | `[x]` in the plan on `main`. Each PR ticks its own task. |
| What's in flight | open PRs labelled `harness`, titled `[M8.2] ...`, each based on the one below |
| Review verdicts | PR comments with a hidden `<!-- harness:verdict sha=... -->` marker, tied to the exact head commit |
| What needs you | open issues labelled `harness`, and PRs labelled `harness:needs-human` |

**Independence of review.** The author and the reviewer are always different subagents (or, if a
session can't start subagents, different runs) with no shared memory. The dispatcher passes each
one only a task or PR number. The reviewer sees only the diff, the task, the docs and CI, never
the author's reasoning.
A new push invalidates the old verdict, because verdicts are per commit.

**What blocks a merge.** All of these must hold: CI green on the head commit (before
the project has any `.github/workflows/`, "no checks" counts as green, so M0 can bootstrap CI), a reviewer
`approve` for that commit, no unaddressed comment from you, and no `harness:hold` label. The PR
must also tick its task. The bottom of the stack merges first, with a merge commit, so every
task stays one bisectable merge on `main`.

**When it stops and asks.**
- The next task is blocked by an unanswered `Qn`.
- The author raised a question (`ask-<task>` issue).
- The next milestone is `manual`.
- A PR has failed review or CI `max_*_rounds` times.
- The stack is in a shape it won't guess about.
- The plan is complete.

## Your controls
| You want to... | Do this |
|---|---|
| Stop everything | `paused = true` in `harness.toml`, or pause the routine in claude.ai/code/routines |
| Stop one PR merging | add the `harness:hold` label |
| Give feedback on a PR | just comment on it. The next tick treats your comment as review feedback and fixes it. |
| Unstick a `needs-human` PR | fix it or comment, then remove the label |
| Answer a question | tick `Qn` in the plan, write the decision, and merge to main |
| Do a milestone yourself | add it to `manual`. The harness waits until its tasks are ticked. |
| See what's happening | `python3 scripts/harness/harness.py status`, or ask Claude to use the `harness-status` skill |
| Plan more work | the `plan-milestone` skill |

On a public repo, only comments from `trusted` accounts (default: the repo owner) count. Anyone
else's comments, including fake verdict markers, are ignored.

## Files
- `docs/WORKFLOW.md` (written by `plan-project`): the project's CI jobs, author checks, cloud
  environment, harness settings and checkpoints. The source for everything below that
  `harness-setup` generates.
- `harness.toml`: configuration
- `scripts/harness/harness.py`: the deterministic state engine (stdlib Python, tested:
  `python3 -m unittest discover -s scripts/harness/tests`)
- `scripts/harness/setup-github.sh`: labels, merge settings and branch ruleset (generic)
- `scripts/harness/setup-project.sh` / `.ps1`, `cloud-env-setup.sh`, `verify-env.sh`: generated
  per project by `harness-setup`
- `.claude/skills/`: `harness-tick`, `implement-task`, `review-pr`, `address-review` (used by the
  routine); `plan-project`, `harness-setup`, `plan-milestone`, `harness-status` (for you)
- `docs/harness/PLAN_FORMAT.md`: the plan syntax
- `docs/harness/ROUTINE_SETUP.md`: setting up the routine (generated per project by
  `harness-setup`)

## Costs and limits
Cloud scheduled tasks draw on your normal Claude subscription usage, the same pool as your
interactive Claude Code. A run does up to `max_actions_per_run` heavy actions; waiting for CI
and idle runs are cheap. A faster harness doesn't use less: it does the same work in fewer hours,
so on a busy day your usage window is usually what limits it. Lower `max_actions_per_run` to
spread the work out.
When you hit your usage limit, runs are rejected until the window resets, and the harness just
carries on afterwards.
