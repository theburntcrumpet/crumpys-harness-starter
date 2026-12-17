---
name: implement-task
description: Implement one task from the implementation plan as a single stacked PR. Used by the harness-tick skill when harness.py returns action=implement.
---

# Implement one plan task

Inputs from `harness.py tick`: `task` (e.g. `M8.2`), `title`, `branch`, `base`.

## 1. Understand the task
- Read the task's entry in the plan (`plan` in `harness.toml`), including its indented
  `Accept:` / `Notes:` lines, and the milestone around it.
- Read `CLAUDE.md` and every file in `context_docs`.
- Look at how the previous task(s) in this milestone were built (`git log --oneline -15`, and the
  code they touched). Match the existing patterns. Don't invent new structure without a reason.

## 2. Branch
```bash
git fetch origin
git checkout -B <branch> origin/<base>
```

## 3. Build it
- Scope is the task and **only** the task. No drive-by refactors or bonus features. If you spot
  something worth doing, mention it under "Follow-ups" in the PR body instead.
- Aim for a PR a person could review in 10 minutes: roughly 200-400 changed lines excluding
  lockfiles and generated files.
- If the task clearly can't fit one PR, **split it in the plan**: replace `M8.2` with `M8.2a`,
  `M8.2b`, ... (each with its share of the acceptance criteria, none lost), implement only `M8.2a`
  now, and use that as the task id from here on. Say so in the PR body.
- Tests are part of the task: unit/integration tests for logic, plus e2e where the plan's testing
  strategy calls for it. A task without meaningful tests is not done.
- If the task depends on a decision the plan doesn't make and it isn't cheap to reverse later
  (data model, public API shape, licensing, anything user-visible the plan is silent on), don't
  guess. Write the question, the options and your recommendation to `/tmp/ask.md`, run
  `python3 scripts/harness/harness.py ask --task <task> --body-file /tmp/ask.md`, discard your
  branch, and stop. The harness won't start this task while that issue is open. For small,
  reversible choices, just make them and list them under "Decisions made" in the PR body.

## 4. Check
- `python3 scripts/harness/harness.py checks` lists the `[checks] local` commands that apply
  at this point in the plan (it reads the plan in your working tree, so tick your task first if
  your task is the one that makes a check available). Run the ones relevant to what you
  touched, and make them pass. CI is the final gate, but don't push known-red code.
- If a check fails because a tool is missing from the cloud environment (not because of your
  code), don't work around it: say so in the PR body under "Environment", so the human can fix
  `docs/WORKFLOW.md` and re-run `harness-setup`.
- If you add a CI job, add it to the gate job's `needs` in the same PR.
- Read `git diff origin/<base>` start to finish once, as if you were the reviewer.

## 5. Tick the task, commit, push
- In the plan, change `- [ ] **<task>**` to `- [x] **<task>**`. This is how the harness knows the
  task is done once merged. The PR can't be opened without it.
- Commit with a message that says what changed and why (imperative mood, no "WIP"). Several
  commits are fine if they tell a story.
- `git push -u origin <branch>`

## 6. Open the PR
Write the body to a temp file:
```markdown
## <task>: <title>

**What changed**
- ...

**How to test**
- ...

**Decisions made** (small calls the plan didn't specify)
- ...

**Follow-ups** (noticed, deliberately not done)
- ...

Stacked on: <base>
```
Then:
```bash
python3 scripts/harness/harness.py open-pr --task <task> --title "<title>" \
  --branch <branch> --base <base> --body-file /tmp/pr-body.md
```
Stop there. **Don't review your own PR.** A later step reviews it, in a fresh context.
