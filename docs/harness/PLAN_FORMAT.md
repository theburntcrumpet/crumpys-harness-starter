# Plan format

The harness reads one markdown file (`plan` in `harness.toml`, default
`docs/IMPLEMENTATION_PLAN.md`). Everything else in that file is free-form prose for humans and for
Claude's context. The harness only cares about three kinds of line.

Check a plan with `python3 scripts/harness/harness.py validate`.

## Milestones
A heading at level 2-4 that starts with `M<number>` and a dash or colon:
```markdown
### M8 – Import & export of notes
```
Each milestone becomes one stack of PRs. Any other heading ends the current milestone section.

## Tasks
A checkbox list item under a milestone, with the id in bold. The id must belong to that milestone.
```markdown
- [ ] **M8.1** Notes import API: accept a .zip of markdown files
  - Accept: POST /api/books/{id}/notes/import creates one note per file; duplicate titles get a suffix
  - Accept: rejects archives over 20 MB or with paths outside the archive root
  - Notes: reuse StorageService; no new tables
```
- `[ ]` means to do and `[x]` means done. The PR that implements a task ticks it, so a task counts
  as done once that PR is merged.
- Indented lines belong to the task. Put acceptance criteria on `Accept:` lines. The reviewer
  checks each one.
- Tasks run **in order**, one PR each, stacked on the previous PR. Write them so each builds on the
  last and each fits in a ~200-400 line PR with its own tests.
- Ids may get a letter suffix (`M8.2a`, `M8.2b`) when the harness splits a task that turned out
  too big.

## Open questions
Anywhere in the file (usually a final "Open questions" section):
```markdown
- [ ] **Q3** Pen name: per user, per book, or both?
  Blocks: M7
- [x] **Q1** Retention: keep the newest N versions. Decided 2026-11-02.
```
- An unticked question with `Blocks:` (milestone or task ids) stops the harness before it starts
  any blocked task, and opens an issue asking you. Tick it and write the answer to unblock it.
- Questions without `Blocks:` are just notes.

## harness.toml controls that interact with the plan
- `manual = ["M7"]`: milestones or tasks a human is doing. The harness waits until they're
  ticked and never works on them.
- `paused = true`: the harness does nothing.
- `[checks] local` entries like `{ run = "cargo test", after = "M0.5" }` only run once that task
  is ticked. `validate` fails if `after` names a task that isn't in the plan.
- `required_checks` only apply once a branch contains `.github/workflows/`.
