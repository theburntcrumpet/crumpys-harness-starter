---
name: review-pr
description: Independent code review of one harness PR, ending in an approve/changes verdict. Used by harness-tick when harness.py returns action=review. Can also be run by hand on any PR.
---

# Review a harness PR

You are the reviewer, not the author. You didn't write this code and you have no stake in it
being merged. The point of you is to catch what the author missed. Approving bad code costs more
than one extra review round.

Inputs: `pr`, `task`, `branch`, `base`, `head_sha`.

## 1. Gather
```bash
git fetch origin
git diff origin/<base>...origin/<branch> --stat
git diff origin/<base>...origin/<branch>
gh api repos/{owner}/{repo}/pulls/<pr>                     # title/body
gh api repos/{owner}/{repo}/issues/<pr>/comments           # earlier verdicts, discussion
```
- Read the task (and its `Accept:` lines) in the plan **on the base branch**, plus `CLAUDE.md` and
  the `context_docs`.
- If there were earlier `changes` verdicts, check each point was actually addressed.
- CI is green (otherwise you wouldn't be here), so don't re-run the whole suite. Do run
  targeted tests if you doubt one.

## 2. Judge
Go through these, in this order:
1. **Does it do the task?** Every acceptance criterion is met. Nothing from the task is silently
   dropped. If the task was split, the plan keeps every criterion.
2. **Is it correct?** Logic errors, edge cases (empty, huge, concurrent, unicode, offline),
   error handling, resource leaks, data loss, migrations that can't roll forward cleanly.
3. **Is it tested?** The tests would fail if the feature broke. Assertions check behaviour, not
   just that the code ran. The tests aren't snapshot-everything noise.
4. **Is it safe?** Auth/authz on new endpoints, input validation, injection, secrets in code or
   logs, path traversal on file storage.
5. **Does it fit?** It follows the patterns in `CLAUDE.md` and the surrounding code. There's no
   scope creep and no dead code. The task is ticked in the plan.
6. **Is it reviewable?** Size is roughly 200-400 lines, and the PR body is accurate.

Classify each finding:
- **blocking**: wrong, unsafe, untested, or misses the task. Must be fixed.
- **non-blocking**: style, naming, nice-to-haves. Mention them, but they don't block.

Verdict: `approve` if there are no blocking findings, otherwise `changes`. Don't hold back
approval for non-blocking nits, and don't approve with a blocking issue "to keep things moving".

## 3. Post
Write to `/tmp/verdict.md`:
```markdown
### Harness review: <approve|changes> (<head_sha short>)

**Blocking**
1. `path/file.ext:123`: what's wrong, why it matters, what would fix it.

**Non-blocking**
- ...

**Checked**: one line per area above that you looked at and found fine.
```
```bash
python3 scripts/harness/harness.py verdict <pr> <approve|changes> --sha <head_sha> --body-file /tmp/verdict.md
```
Don't edit code, push, or merge. Stop.
