---
name: harness-status
description: Explain what the autonomous plan harness is doing on this repo - progress, the PR stack, what it's waiting for, and what the user needs to do. Use when the user asks how the harness or build is going, or why it's stuck.
---

# Harness status

1. Run `python3 scripts/harness/harness.py status`. It needs `gh` authenticated with access to the
   repo. If that isn't possible, read the plan and use whatever GitHub access you have to list
   open PRs and issues labelled `harness`.
2. Tell the user, briefly:
   - progress: tasks done out of total, by milestone
   - the stack: each open PR, bottom first, with what it's waiting for (CI / review / fixes /
     you), as links
   - **anything waiting on them**: open `harness` issues (questions, needs-human, manual
     milestones, plan complete) and PRs labelled `harness:needs-human` or `harness:hold`
   - what the next step will do (the `Next:` line)
3. If it looks stuck, say why in plain words and give the one action that unsticks it, e.g.
   "Answer Q3 in the plan", "Remove harness:needs-human from #57 after reading the CI failure",
   "Set paused = false", or "The stack forked: close #61".

For quick drive-by reviews: point the user at PRs labelled `harness:approved` that haven't merged
yet. Adding `harness:hold` stops a merge, and any comment they leave is treated as feedback.
