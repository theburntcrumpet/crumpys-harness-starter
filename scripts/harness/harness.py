#!/usr/bin/env python3
"""harness.py - the deterministic core of the plan harness.

The routine's Claude session never decides *what* to do next by reading GitHub
itself. It runs `harness.py tick`, which:

  1. reads harness.toml and the implementation plan from the base branch,
  2. reads the open harness PR stack, CI results and verdict comments via `gh api`
     (REST only, so it works through the Claude cloud GitHub proxy),
  3. does any cheap bookkeeping itself (merging an approved bottom PR,
     retargeting the next PR, opening "your turn" issues), and
  4. prints ONE heavy action as JSON for Claude to carry out
     (implement / review / address-review / fix-ci / fix-conflicts), or idle.

Standard library only (Python 3.11+). Run `harness.py --help`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

LABEL = "harness"
LABEL_APPROVED = "harness:approved"
LABEL_CHANGES = "harness:changes"
LABEL_NEEDS_HUMAN = "harness:needs-human"
LABEL_HOLD = "harness:hold"
LABEL_LOCK = "harness:lock"
ALL_LABELS = {
    LABEL: ("5319e7", "Managed by the plan harness"),
    LABEL_APPROVED: ("0e8a16", "Harness reviewer approved the current head"),
    LABEL_CHANGES: ("d93f0b", "Harness reviewer requested changes"),
    LABEL_NEEDS_HUMAN: ("b60205", "Harness gave up; a human needs to look"),
    LABEL_HOLD: ("fbca04", "Human says: do not merge this yet"),
    LABEL_LOCK: ("c5def5", "The harness's run lock (one closed issue; don't edit)"),
}
LOCK_RE = re.compile(r"<!-- harness:lock run=(\S+) started=(\S+) actions=(\d+) released=([01]) -->")

MARKER = "<!-- harness:"
VERDICT_RE = re.compile(r"<!-- harness:verdict sha=([0-9a-f]{7,40}) verdict=(approve|changes) -->")
FIXCI_RE = re.compile(r"<!-- harness:fixci sha=([0-9a-f]{7,40}) -->")
ADDRESSED_RE = re.compile(r"<!-- harness:addressed -->")
ISSUE_KEY_RE = re.compile(r"<!-- harness:issue key=(\S+) -->")

MILESTONE_RE = re.compile(r"^#{2,4}\s+(M\d+)\s*[–—:-]\s*(.+?)\s*$")
TASK_RE = re.compile(r"^- \[([ xX])\] \*\*(M\d+\.\d+[a-z]?)\*\*\s*(.*)$")
QUESTION_RE = re.compile(r"^- \[([ xX])\] \*\*(Q\d+)\*\*\s*(.*)$")
BLOCKS_RE = re.compile(r"blocks:\s*([A-Za-z0-9.,\s]+)", re.I)
ANY_HEADING_RE = re.compile(r"^#{1,6}\s")
TITLE_TASK_RE = re.compile(r"^\[(M\d+\.\d+[a-z]?)\]")

DEFAULT_CONFIG = {
    "plan": "docs/IMPLEMENTATION_PLAN.md",
    "base_branch": "main",
    "paused": False,
    "max_open_prs": 3,
    "max_review_rounds": 3,
    "max_fix_rounds": 3,
    "merge_method": "merge",
    "manual": [],
    "required_checks": [],
    "trusted": [],
    "branch_prefix": "",
    "repo": "",
    "checks": {"local": []},
    "context_docs": [],
    # One routine run loops tick -> action until one of these runs out (see harness-tick).
    "max_actions_per_run": 6,
    "run_budget_minutes": 45,
    "ci_wait_minutes": 20,
    "wait_poll_seconds": 60,
}


class HarnessError(Exception):
    pass


# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #

def load_config(path: str = "harness.toml") -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    p = Path(path)
    if p.exists():
        with p.open("rb") as fh:
            user = tomllib.load(fh)
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    if cfg["merge_method"] not in ("merge", "squash", "rebase"):
        raise HarnessError(f"merge_method must be merge|squash|rebase, got {cfg['merge_method']!r}")
    return cfg


# --------------------------------------------------------------------------- #
# Plan parsing
# --------------------------------------------------------------------------- #

@dataclass
class Task:
    id: str
    milestone: str
    title: str
    done: bool
    line: int
    body: list[str] = field(default_factory=list)


@dataclass
class Question:
    id: str
    answered: bool
    text: str
    line: int
    blocks: list[str] = field(default_factory=list)


@dataclass
class Plan:
    milestones: list[tuple[str, str]]
    tasks: list[Task]
    questions: list[Question]
    errors: list[str]

    def task(self, tid: str) -> Task | None:
        return next((t for t in self.tasks if t.id == tid), None)


def parse_plan(text: str) -> Plan:
    milestones: list[tuple[str, str]] = []
    tasks: list[Task] = []
    questions: list[Question] = []
    errors: list[str] = []
    current_ms: str | None = None
    current_item: Task | Question | None = None

    for n, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip()
        m = MILESTONE_RE.match(line)
        if m:
            current_ms = m.group(1)
            milestones.append((m.group(1), m.group(2)))
            current_item = None
            continue
        if ANY_HEADING_RE.match(line):
            # A heading that is not a milestone ends the milestone section.
            current_ms = None
            current_item = None
            continue
        m = TASK_RE.match(line)
        if m:
            done, tid, title = m.group(1) in "xX", m.group(2), m.group(3).strip()
            ms = tid.split(".")[0]
            if current_ms is None:
                errors.append(f"line {n}: task {tid} is not under a milestone heading")
            elif ms != current_ms:
                errors.append(f"line {n}: task {tid} is under milestone {current_ms}")
            if not title:
                errors.append(f"line {n}: task {tid} has no title")
            current_item = Task(tid, ms, title, done, n)
            tasks.append(current_item)
            continue
        m = QUESTION_RE.match(line)
        if m:
            current_item = Question(m.group(2), m.group(1) in "xX", m.group(3).strip(), n)
            questions.append(current_item)
            continue
        if current_item is not None and (line.startswith("  ") or line.startswith("\t")):
            if isinstance(current_item, Task):
                current_item.body.append(line.strip())
            else:
                current_item.text += " " + line.strip()
            continue
        if line.strip() == "":
            continue
        current_item = None

    seen: set[str] = set()
    for t in tasks:
        if t.id in seen:
            errors.append(f"line {t.line}: duplicate task id {t.id}")
        seen.add(t.id)
    ms_ids = [m for m, _ in milestones]
    if len(ms_ids) != len(set(ms_ids)):
        errors.append("duplicate milestone ids")
    known = set(seen) | set(ms_ids)
    for q in questions:
        bm = BLOCKS_RE.search(q.text)
        if bm:
            q.blocks = [b for b in re.split(r"[,\s]+", bm.group(1)) if b and b.lower() != "none"]
            for b in q.blocks:
                if b not in known:
                    errors.append(f"line {q.line}: {q.id} blocks unknown id {b}")
    if not tasks:
        errors.append("plan has no tasks (expected lines like '- [ ] **M1.1** Title')")
    return Plan(milestones, tasks, questions, errors)


def local_checks(cfg: dict) -> list[tuple[str, str | None]]:
    """[checks] local as (command, after-task-id or None).

    Entries are either a plain command string, or a table {run = "...", after = "M0.5"} for a
    command that only works once that task is done (the tooling it needs doesn't exist before).
    """
    out = []
    for i, item in enumerate(cfg.get("checks", {}).get("local", [])):
        if isinstance(item, str):
            out.append((item, None))
        elif isinstance(item, dict) and isinstance(item.get("run"), str):
            after = item.get("after")
            out.append((item["run"], str(after) if after else None))
        else:
            raise HarnessError(f"[checks] local entry {i} must be a string or {{run = ..., after = ...}}")
    return out


def applicable_checks(cfg: dict, plan: Plan) -> tuple[list[str], list[tuple[str, str]]]:
    """Split local checks into (run now, [(skipped, needs task)]) by what's ticked in `plan`."""
    done = {t.id for t in plan.tasks if t.done}
    ids = {t.id for t in plan.tasks}
    run_now, skipped = [], []
    for cmd, after in local_checks(cfg):
        # A split task (M0.5 -> M0.5a, M0.5b) counts as done when all its parts are.
        parts = [i for i in ids if i == after or (after and i.startswith(after) and i[len(after):].isalpha())]
        if after is None or (parts and all(p in done for p in parts)):
            run_now.append(cmd)
        else:
            skipped.append((cmd, after))
    return run_now, skipped


def is_manual(cfg: dict, task: Task) -> bool:
    manual = set(cfg.get("manual", []))
    return task.id in manual or task.milestone in manual


def blocking_questions(plan: Plan, task: Task) -> list[Question]:
    return [q for q in plan.questions if not q.answered and (task.id in q.blocks or task.milestone in q.blocks)]


def slugify(text: str, limit: int = 40) -> str:
    s = re.sub(r"[`*_]", "", text.lower())
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:limit].rstrip("-") or "task"


def branch_name(cfg: dict, task_id: str, title: str) -> str:
    ms, num = task_id.split(".")
    m = re.match(r"(\d+)([a-z]?)", num)
    assert m
    return f"{cfg.get('branch_prefix', '')}{ms.lower()}/{int(m.group(1)):02d}{m.group(2)}-{slugify(title)}"


# --------------------------------------------------------------------------- #
# Stack model and the decision function (pure, unit tested)
# --------------------------------------------------------------------------- #

@dataclass
class PR:
    number: int
    title: str
    head: str
    head_sha: str
    base: str
    labels: list[str]
    task: str | None = None
    ci: str = "pending"            # success | failure | pending
    verdict: str | None = None     # verdict for the CURRENT head sha
    review_rounds: int = 0         # number of 'changes' verdicts so far
    fix_rounds: int = 0            # number of fix-ci attempts so far
    human_feedback: bool = False   # unaddressed comments from a human
    mergeable_state: str | None = None


def order_stack(prs: list[PR], base_branch: str) -> list[PR]:
    """Return PRs bottom -> top, or raise if they don't form one linear stack."""
    if not prs:
        return []
    by_base: dict[str, list[PR]] = {}
    for p in prs:
        by_base.setdefault(p.base, []).append(p)
    heads = {p.head for p in prs}
    for base, items in by_base.items():
        if len(items) > 1:
            raise HarnessError(f"stack forks: PRs {[i.number for i in items]} all target {base}")
        if base != base_branch and base not in heads:
            raise HarnessError(f"PR #{items[0].number} targets {base}, which is neither {base_branch} nor a harness PR")
    if base_branch not in by_base:
        raise HarnessError(f"no harness PR targets {base_branch}")
    ordered, cur = [], base_branch
    while cur in by_base:
        p = by_base[cur][0]
        ordered.append(p)
        cur = p.head
    if len(ordered) != len(prs):
        raise HarnessError("harness PRs contain a cycle or detached part")
    return ordered


def ok_to_merge(pr: PR) -> bool:
    return (
        pr.ci == "success"
        and pr.verdict == "approve"
        and not pr.human_feedback
        and LABEL_HOLD not in pr.labels
        and LABEL_NEEDS_HUMAN not in pr.labels
        and pr.mergeable_state not in ("dirty",)
    )


def decide(cfg: dict, plan: Plan, stack: list[PR] | None, stack_error: str | None = None,
           asked: set[str] | frozenset = frozenset()) -> dict:
    """Pure function: given the world, return the next action as a dict.

    asked: task ids with an open `ask-<task>` issue (the harness asked the human something).
    """
    if cfg.get("paused"):
        return {"action": "idle", "summary": "paused = true in harness.toml"}
    if plan.errors:
        return {
            "action": "issue",
            "key": "plan-invalid",
            "title": "Harness: the implementation plan doesn't parse",
            "body": "Fix these and the harness will carry on:\n\n" + "\n".join(f"- {e}" for e in plan.errors),
            "summary": "plan invalid",
        }
    if stack_error:
        return {
            "action": "issue",
            "key": "stack-broken",
            "title": "Harness: the PR stack is in a state I won't guess about",
            "body": f"{stack_error}\n\nTidy the `{LABEL}` PRs into one linear stack (or remove the label from strays).",
            "summary": "stack broken",
        }
    stack = stack or []
    max_review = int(cfg["max_review_rounds"])
    max_fix = int(cfg["max_fix_rounds"])

    # 1. Cheap: merge the bottom PR when it's ready.
    if stack and ok_to_merge(stack[0]):
        return {"action": "merge", "pr": stack[0].number, "summary": f"merge #{stack[0].number} ({stack[0].task})"}

    # 2. Heavy work on existing PRs, bottom-up (lower layers first so fixes flow up).
    for i, pr in enumerate(stack):
        ctx = {"pr": pr.number, "task": pr.task, "branch": pr.head, "base": pr.base, "head_sha": pr.head_sha}
        if LABEL_NEEDS_HUMAN in pr.labels:
            return {"action": "idle", "summary": f"#{pr.number} is labelled {LABEL_NEEDS_HUMAN}; waiting for you", **ctx}
        if i == 0 and pr.mergeable_state == "dirty":
            return {"action": "fix-conflicts", "summary": f"#{pr.number} conflicts with {pr.base}", **ctx}
        if pr.human_feedback:
            return {"action": "address-review", "source": "human", "summary": f"address your comments on #{pr.number}", **ctx}
        if pr.ci == "failure":
            if pr.fix_rounds >= max_fix:
                return escalate(pr, f"CI is still failing after {pr.fix_rounds} fix attempts.")
            return {"action": "fix-ci", "summary": f"fix CI on #{pr.number} (attempt {pr.fix_rounds + 1})", **ctx}
        if pr.ci == "success" and pr.verdict is None:
            return {"action": "review", "summary": f"review #{pr.number} at {pr.head_sha[:7]}", **ctx}
        if pr.verdict == "changes":
            if pr.review_rounds >= max_review:
                return escalate(pr, f"Reviewer still wants changes after {pr.review_rounds} rounds.")
            return {"action": "address-review", "source": "reviewer", "summary": f"address review on #{pr.number} (round {pr.review_rounds})", **ctx}

    # 3. New work, stacked on top.
    if len(stack) < int(cfg["max_open_prs"]):
        in_flight = {p.task for p in stack if p.task}
        # A PR may split its task (M5.1 -> M5.1a + M5.1b) in its own copy of the plan, while we read
        # the base branch's plan, which still has M5.1. Treat the parent as in flight too, or we'd
        # implement it again on top of the PR that is already doing it.
        in_flight |= {t[:-1] for t in in_flight if t[-1].isalpha()}
        remaining = [t for t in plan.tasks if not t.done and t.id not in in_flight]
        if not remaining:
            if not stack:
                done = sum(1 for t in plan.tasks if t.done)
                return {
                    "action": "issue",
                    "key": "plan-complete",
                    "title": "Harness: the plan is complete - over to you",
                    "body": f"All {done} tasks in `{cfg['plan']}` are merged. Plan the next milestones "
                            "(the `plan-milestone` skill helps) and the harness will pick them up. "
                            "Pause the routine in the meantime if you like.",
                    "summary": "plan complete",
                }
            return {"action": "idle", "summary": "every remaining task is in flight; waiting on CI/review/merge"}
        nxt = remaining[0]
        if is_manual(cfg, nxt):
            if stack:
                return {"action": "idle", "summary": f"next task {nxt.id} is manual; finishing the open stack first"}
            return {
                "action": "issue",
                "key": f"manual-{nxt.milestone}",
                "title": f"Harness: waiting for you to finish {nxt.milestone}",
                "body": f"`{nxt.id}` is marked manual in harness.toml. Tick its tasks in the plan when they're done "
                        "(or remove it from `manual`) and the harness will continue.",
                "summary": f"waiting on manual task {nxt.id}",
            }
        if nxt.id in asked:
            return {"action": "idle", "summary": f"waiting for your answer on the {nxt.id} question issue"}
        qs = blocking_questions(plan, nxt)
        if qs:
            if stack:
                return {"action": "idle", "summary": f"{nxt.id} is blocked by {', '.join(q.id for q in qs)}"}
            q = qs[0]
            return {
                "action": "issue",
                "key": f"question-{q.id}",
                "title": f"Harness: {q.id} needs an answer before {nxt.id}",
                "body": f"> {q.text}\n\nAnswer it in the plan (tick `{q.id}` and write the decision under it) "
                        "and the harness will continue.",
                "summary": f"blocked on {q.id}",
            }
        base = stack[-1].head if stack else cfg["base_branch"]
        return {
            "action": "implement",
            "task": nxt.id,
            "title": nxt.title,
            "base": base,
            "branch": branch_name(cfg, nxt.id, nxt.title),
            "summary": f"implement {nxt.id} on top of {base}",
        }
    return {"action": "idle", "summary": f"stack is at max_open_prs={cfg['max_open_prs']}; waiting on CI/review/merge"}


def escalate(pr: PR, reason: str) -> dict:
    return {
        "action": "issue",
        "key": f"needs-human-pr-{pr.number}",
        "pr": pr.number,
        "label": LABEL_NEEDS_HUMAN,
        "title": f"Harness: #{pr.number} ({pr.task}) needs a human",
        "body": f"{reason}\n\nHave a look at #{pr.number}. Remove the `{LABEL_NEEDS_HUMAN}` label to let the harness "
                "carry on (it will treat any comments you leave as review feedback).",
        "summary": f"escalated #{pr.number}",
    }


# --------------------------------------------------------------------------- #
# Interpreting GitHub data (pure, unit tested)
# --------------------------------------------------------------------------- #

GOOD = {"success", "neutral", "skipped"}


def ci_state(check_runs: list[dict], statuses: list[dict], required: list[str], has_ci: bool = True) -> str:
    """Overall CI result for a commit.

    has_ci=False means the commit has no CI workflows at all (a new project before its CI task
    lands). Then "no checks reported" counts as success rather than waiting forever, and
    `required` is not enforced yet, so required_checks can be set during planning, before the
    jobs exist. Once a workflow exists on the branch, its checks are required like any other.
    """
    if not has_ci:
        required = []
    results: dict[str, tuple[int, str]] = {}
    for cr in check_runs:
        if cr.get("status") != "completed":
            s = "pending"
        elif cr.get("conclusion") in GOOD:
            s = "success"
        else:
            s = "failure"
        key, rid = cr.get("name", "?"), int(cr.get("id", 0))
        if key not in results or rid > results[key][0]:
            results[key] = (rid, s)
    for st in statuses:
        s = {"success": "success", "pending": "pending"}.get(st.get("state", ""), "failure")
        key, rid = st.get("context", "?"), int(st.get("id", 0))
        if key not in results or rid > results[key][0]:
            results[key] = (rid, s)
    if required:
        states = [results[n][1] if n in results else "pending" for n in required]
    else:
        states = [s for _, s in results.values()]
    if not states:
        return "success" if not has_ci else "pending"
    if "failure" in states:
        return "failure"
    if "pending" in states:
        return "pending"
    return "success"


def analyse_comments(head_sha: str, comments: list[dict], trusted: set[str]) -> dict:
    """comments: dicts with 'body', 'user', 'created_at' from issue comments, review comments and reviews."""
    verdict, review_rounds, fix_rounds = None, 0, 0
    last_addressed = ""
    human: list[str] = []
    for c in sorted(comments, key=lambda c: c.get("created_at", "")):
        if c.get("user") not in trusted:
            continue  # public repo: only trusted accounts count, everyone else is ignored
        body = c.get("body") or ""
        vm = VERDICT_RE.search(body)
        if vm:
            if vm.group(2) == "changes":
                review_rounds += 1
            if head_sha.startswith(vm.group(1)) or vm.group(1).startswith(head_sha):
                verdict = vm.group(2)
            continue
        if FIXCI_RE.search(body):
            fix_rounds += 1
            continue
        if ADDRESSED_RE.search(body):
            last_addressed = c.get("created_at", "")
            continue
        if MARKER in body or not body.strip():
            continue
        human.append(c.get("created_at", ""))
    return {
        "verdict": verdict,
        "review_rounds": review_rounds,
        "fix_rounds": fix_rounds,
        "human_feedback": any(t > last_addressed for t in human),
    }


# --------------------------------------------------------------------------- #
# Process helpers
# --------------------------------------------------------------------------- #

def run(cmd: list[str], check: bool = True, input_text: str | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, input=input_text)
    if check and proc.returncode != 0:
        raise HarnessError(f"$ {' '.join(cmd)}\n{proc.stdout}\n{proc.stderr}".strip())
    return proc


def git(*args: str, check: bool = True) -> str:
    return run(["git", *args], check=check).stdout.strip()


def gh_command() -> list[str]:
    """`gh`, or a stand-in for tests: HARNESS_GH names a program (a .py file runs with this Python)."""
    override = os.environ.get("HARNESS_GH")
    if not override:
        return ["gh"]
    return [sys.executable, override] if override.endswith(".py") else [override]


class GitHub:
    """Thin REST wrapper over `gh api` (GraphQL is blocked by the cloud proxy, so REST only)."""

    def __init__(self, repo: str):
        self.repo = repo

    def call(self, method: str, path: str, body: dict | None = None, accept: str | None = None,
             ok_codes: tuple[int, ...] = ()) -> object:
        cmd = [*gh_command(), "api", "-X", method, path.replace("{repo}", self.repo), "-i"]
        if accept:
            cmd += ["-H", f"Accept: {accept}"]
        if body is not None:
            cmd += ["--input", "-"]
        proc = run(cmd, check=False, input_text=json.dumps(body) if body is not None else None)
        head, _, payload = proc.stdout.replace("\r\n", "\n").partition("\n\n")
        sm = re.match(r"HTTP/\S+ (\d+)", head)
        code = int(sm.group(1)) if sm else (0 if proc.returncode else 200)
        if proc.returncode != 0 and code not in ok_codes:
            raise HarnessError(f"gh api {method} {path} failed ({code}): {payload or proc.stderr}".strip())
        if accept and "json" not in accept:
            return payload
        try:
            return json.loads(payload) if payload.strip() else None
        except json.JSONDecodeError:
            return payload

    def pages(self, path: str) -> list[dict]:
        out, page = [], 1
        sep = "&" if "?" in path else "?"
        while True:
            items = self.call("GET", f"{path}{sep}per_page=100&page={page}")
            if isinstance(items, dict):  # e.g. check-runs wrapper
                items = items.get("check_runs") or items.get("statuses") or []
            out.extend(items or [])
            if not items or len(items) < 100:
                return out
            page += 1


def detect_repo(cfg: dict) -> str:
    if cfg.get("repo"):
        return cfg["repo"]
    url = git("remote", "get-url", "origin")
    m = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$", url)
    if not m:
        raise HarnessError(f"can't work out owner/repo from origin URL {url!r}; set repo in harness.toml")
    return f"{m.group(1)}/{m.group(2)}"


# --------------------------------------------------------------------------- #
# Collecting state from GitHub
# --------------------------------------------------------------------------- #

@dataclass
class World:
    cfg: dict
    gh: GitHub
    trusted: set[str]
    plan: Plan
    stack: list[PR]
    stack_error: str | None
    issues: list[dict]

    @property
    def asked(self) -> set[str]:
        keys = [ISSUE_KEY_RE.search(i.get("body") or "") for i in self.issues]
        return {m.group(1)[4:] for m in keys if m and m.group(1).startswith("ask-")}


def read_plan_from_base(cfg: dict) -> str:
    base, path = cfg["base_branch"], cfg["plan"]
    run(["git", "fetch", "--quiet", "origin", base], check=False)
    proc = run(["git", "show", f"origin/{base}:{path}"], check=False)
    if proc.returncode == 0:
        return proc.stdout
    return Path(path).read_text(encoding="utf-8")


def collect(cfg: dict) -> World:
    gh = GitHub(detect_repo(cfg))
    trusted = set(cfg.get("trusted") or [])
    if not trusted:
        trusted = {gh.call("GET", "repos/{repo}")["owner"]["login"]}
    plan = parse_plan(read_plan_from_base(cfg))

    raw = [p for p in gh.pages("repos/{repo}/pulls?state=open")
           if LABEL in {lb["name"] for lb in p.get("labels", [])} and p["user"]["login"] in trusted]
    prs: list[PR] = []
    for p in raw:
        sha = p["head"]["sha"]
        pr = PR(
            number=p["number"], title=p["title"], head=p["head"]["ref"], head_sha=sha, base=p["base"]["ref"],
            labels=[lb["name"] for lb in p.get("labels", [])],
        )
        tm = TITLE_TASK_RE.match(p["title"])
        pr.task = tm.group(1) if tm else None
        runs = gh.call("GET", f"repos/{{repo}}/commits/{sha}/check-runs?per_page=100").get("check_runs", [])
        statuses = gh.call("GET", f"repos/{{repo}}/commits/{sha}/status").get("statuses", [])
        pr.ci = ci_state(runs, statuses, cfg.get("required_checks") or [], has_ci=has_workflows(sha, pr.head))
        comments = []
        for c in gh.pages(f"repos/{{repo}}/issues/{pr.number}/comments"):
            comments.append({"body": c.get("body"), "user": c["user"]["login"], "created_at": c["created_at"]})
        for c in gh.pages(f"repos/{{repo}}/pulls/{pr.number}/comments"):
            comments.append({"body": c.get("body"), "user": c["user"]["login"], "created_at": c["created_at"]})
        for r in gh.pages(f"repos/{{repo}}/pulls/{pr.number}/reviews"):
            if r.get("submitted_at"):
                comments.append({"body": r.get("body"), "user": r["user"]["login"], "created_at": r["submitted_at"]})
        a = analyse_comments(sha, comments, trusted)
        pr.verdict, pr.review_rounds, pr.fix_rounds, pr.human_feedback = (
            a["verdict"], a["review_rounds"], a["fix_rounds"], a["human_feedback"])
        prs.append(pr)

    stack, stack_error = [], None
    try:
        stack = order_stack(prs, cfg["base_branch"])
    except HarnessError as e:
        stack_error = str(e)
    if stack:
        detail = gh.call("GET", f"repos/{{repo}}/pulls/{stack[0].number}")
        stack[0].mergeable_state = detail.get("mergeable_state")
    issues = [i for i in gh.pages(f"repos/{{repo}}/issues?state=open&labels={LABEL}") if "pull_request" not in i]
    return World(cfg, gh, trusted, plan, stack, stack_error, issues)


# --------------------------------------------------------------------------- #
# Side-effecting operations
# --------------------------------------------------------------------------- #

def ensure_labels(gh: GitHub) -> None:
    existing = {lb["name"] for lb in gh.pages("repos/{repo}/labels")}
    for name, (colour, desc) in ALL_LABELS.items():
        if name not in existing:
            gh.call("POST", "repos/{repo}/labels", {"name": name, "color": colour, "description": desc})


def ensure_issue(w: World, key: str, title: str, body: str) -> str:
    for i in w.issues:
        m = ISSUE_KEY_RE.search(i.get("body") or "")
        if m and m.group(1) == key:
            return f"issue #{i['number']} already open"
    ensure_labels(w.gh)
    created = w.gh.call("POST", "repos/{repo}/issues",
                        {"title": title, "body": f"<!-- harness:issue key={key} -->\n{body}", "labels": [LABEL]})
    return f"opened issue #{created['number']}"


def add_label(gh: GitHub, pr: int, label: str) -> None:
    ensure_labels(gh)
    gh.call("POST", f"repos/{{repo}}/issues/{pr}/labels", {"labels": [label]})


def remove_label(gh: GitHub, pr: int, label: str) -> None:
    gh.call("DELETE", f"repos/{{repo}}/issues/{pr}/labels/{label}", ok_codes=(404,))


def has_workflows(sha: str, branch: str) -> bool:
    """Does this commit contain any CI workflow? Unknown counts as yes (the safe answer)."""
    run(["git", "fetch", "--quiet", "origin", branch], check=False)
    proc = run(["git", "ls-tree", "--name-only", sha, ".github/workflows/"], check=False)
    if proc.returncode != 0:
        return True
    return bool(proc.stdout.strip())


def plan_task_done_at(cfg: dict, ref: str, task_id: str) -> bool:
    proc = run(["git", "show", f"{ref}:{cfg['plan']}"], check=False)
    if proc.returncode != 0:
        return False
    t = parse_plan(proc.stdout).task(task_id)
    return bool(t and t.done)


def restack(cfg: dict, lower_ref: str, old_sha: str, uppers: list[PR]) -> list[str]:
    """Replay each upper PR's own commits onto its (rewritten or extended) lower branch.

    lower_ref: branch the first upper should now sit on (e.g. the PR you just changed, or base after a squash merge)
    old_sha:   where that lower branch's head was before the change
    """
    log = []
    run(["git", "fetch", "--quiet", "origin"])
    for up in uppers:
        old_up = git("rev-parse", f"origin/{up.head}")
        git("checkout", "--quiet", "-B", up.head, f"origin/{up.head}")
        proc = run(["git", "rebase", "--onto", f"origin/{lower_ref}", old_sha, up.head], check=False)
        if proc.returncode != 0:
            run(["git", "rebase", "--abort"], check=False)
            raise HarnessError(
                f"restack conflict rebasing {up.head} (#{up.number}) onto {lower_ref}. Resolve by hand: "
                f"git checkout {up.head} && git rebase --onto origin/{lower_ref} {old_sha} {up.head}, "
                f"then push --force-with-lease and run `harness.py restack {up.number} --old-sha {old_up}`."
            )
        run(["git", "push", "--quiet", f"--force-with-lease={up.head}:{old_up}", "origin", up.head])
        log.append(f"restacked {up.head} onto {lower_ref}")
        run(["git", "fetch", "--quiet", "origin"])
        lower_ref, old_sha = up.head, old_up
    return log


def do_merge(w: World, number: int) -> str:
    cfg, gh = w.cfg, w.gh
    idx = next((i for i, p in enumerate(w.stack) if p.number == number), None)
    if idx != 0:
        raise HarnessError(f"#{number} is not the bottom of the harness stack")
    pr = w.stack[0]
    if not ok_to_merge(pr):
        raise HarnessError(f"#{number} is not ready to merge")
    run(["git", "fetch", "--quiet", "origin", pr.head], check=False)
    if pr.task and not plan_task_done_at(cfg, pr.head_sha, pr.task):
        add_label(gh, number, LABEL_NEEDS_HUMAN)
        return ensure_issue(w, f"needs-human-pr-{number}", f"Harness: #{number} doesn't tick {pr.task}",
                            f"#{number} is approved but its branch doesn't mark `{pr.task}` done in the plan, "
                            "so merging it would make the harness redo the task.")
    try:
        gh.call("PUT", f"repos/{{repo}}/pulls/{number}/merge", {"merge_method": cfg["merge_method"], "sha": pr.head_sha})
    except HarnessError as e:
        add_label(gh, number, LABEL_NEEDS_HUMAN)
        return ensure_issue(w, f"needs-human-pr-{number}", f"Harness: couldn't merge #{number}", f"```\n{e}\n```")
    notes = [f"merged #{number}"]
    uppers = w.stack[1:]
    if uppers:
        # Retarget BEFORE the branch goes away, or GitHub closes the dependent PR.
        gh.call("PATCH", f"repos/{{repo}}/pulls/{uppers[0].number}", {"base": cfg["base_branch"]})
        notes.append(f"retargeted #{uppers[0].number} to {cfg['base_branch']}")
        if cfg["merge_method"] != "merge":
            notes += restack(cfg, cfg["base_branch"], pr.head_sha, uppers)
    # Best effort: the merge is done, so nothing below may fail the tick. With the repo's
    # delete_branch_on_merge on (setup-github.sh sets it) GitHub has usually deleted the branch
    # already, and the cloud GitHub proxy refuses branch deletes (403) anyway.
    try:
        gh.call("DELETE", f"repos/{{repo}}/git/refs/heads/{pr.head}", ok_codes=(404, 422))
    except HarnessError as e:
        notes.append(f"left branch {pr.head} for GitHub's auto-delete (delete refused: {str(e)[:120]})")
    return "; ".join(notes)


# --------------------------------------------------------------------------- #
# Run lock and budget (multi-action runs)
# --------------------------------------------------------------------------- #

def now_utc() -> datetime:
    """Current time; HARNESS_NOW (ISO 8601) overrides it in tests."""
    fixed = os.environ.get("HARNESS_NOW")
    return datetime.fromisoformat(fixed) if fixed else datetime.now(timezone.utc)


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Lock:
    issue: int | None = None
    run: str | None = None
    started: datetime | None = None
    actions: int = 0
    released: bool = True


def read_lock(gh: GitHub, trusted: set[str]) -> Lock:
    """The lock is the body of one closed issue labelled harness:lock, written by a trusted login."""
    for i in gh.pages(f"repos/{{repo}}/issues?state=all&labels={LABEL_LOCK}"):
        if "pull_request" in i or (i.get("user") or {}).get("login") not in trusted:
            continue
        m = LOCK_RE.search(i.get("body") or "")
        if not m:
            return Lock(issue=i["number"])
        return Lock(i["number"], m.group(1), datetime.fromisoformat(m.group(2).replace("Z", "+00:00")),
                    int(m.group(3)), m.group(4) == "1")
    return Lock()


def write_lock(gh: GitHub, lock: Lock, run: str, started: datetime, actions: int, released: bool) -> Lock:
    body = (f"<!-- harness:lock run={run} started={iso(started)} actions={actions} released={int(released)} -->\n"
            "The plan harness keeps its run lock here, so only one routine run works at a time. "
            "Don't edit it. If a crashed run left it held, it expires on its own after "
            "`run_budget_minutes` + 30 minutes.")
    if lock.issue is None:
        ensure_labels(gh)
        created = gh.call("POST", "repos/{repo}/issues",
                          {"title": "Harness run lock", "body": body, "labels": [LABEL_LOCK]})
        gh.call("PATCH", f"repos/{{repo}}/issues/{created['number']}", {"state": "closed"})
        number = created["number"]
    else:
        gh.call("PATCH", f"repos/{{repo}}/issues/{lock.issue}", {"body": body})
        number = lock.issue
    return Lock(number, run, started, actions, released)


def lock_expiry(cfg: dict, lock: Lock) -> datetime:
    return lock.started + timedelta(minutes=int(cfg["run_budget_minutes"]) + 30)


def acquire_lock(cfg: dict, gh: GitHub, trusted: set[str], run: str) -> tuple[Lock | None, str]:
    """Take or keep the run lock for `run`. Returns (lock, "") or (None, why not)."""
    lock = read_lock(gh, trusted)
    if lock.run == run and not lock.released:
        return lock, ""
    if lock.run == run and lock.released:
        return None, f"run {run} already released the lock; start a new run"
    if lock.run and not lock.released and now_utc() < lock_expiry(cfg, lock):
        return None, (f"run {lock.run} holds the lock (started {iso(lock.started)}, "
                      f"expires {iso(lock_expiry(cfg, lock))}); not starting a second run")
    mine = write_lock(gh, lock, run, now_utc(), 0, False)
    time.sleep(float(os.environ.get("HARNESS_LOCK_SETTLE_SECONDS", "3")))
    check = read_lock(gh, trusted)
    if check.run != run:
        return None, f"lost the race for the lock to run {check.run}"
    return mine, ""


def budget_left(cfg: dict, lock: Lock) -> str:
    """'' if this run may start another heavy action, else why not."""
    used = (now_utc() - lock.started).total_seconds() / 60
    if lock.actions >= int(cfg["max_actions_per_run"]):
        return f"run budget used: {lock.actions} actions (max_actions_per_run)"
    if used >= int(cfg["run_budget_minutes"]):
        return f"run budget used: {used:.0f} minutes (run_budget_minutes)"
    return ""


def worktree_dirty() -> str:
    return git("status", "--porcelain", check=False)


# --------------------------------------------------------------------------- #
# CLI commands
# --------------------------------------------------------------------------- #

def emit(obj: dict) -> None:
    print(json.dumps(obj, indent=2))


def cmd_validate(args, cfg) -> int:
    text = Path(cfg["plan"]).read_text(encoding="utf-8") if not args.file else Path(args.file).read_text(encoding="utf-8")
    plan = parse_plan(text)
    errors = list(plan.errors)
    ids = {t.id for t in plan.tasks}
    for cmd, after in local_checks(cfg):
        if after and not any(i == after or (i.startswith(after) and i[len(after):].isalpha()) for i in ids):
            errors.append(f"[checks] local: {cmd!r} has after = {after!r}, which isn't a task in the plan")
    for e in errors:
        print(f"ERROR {e}")
    done = sum(t.done for t in plan.tasks)
    print(f"{len(plan.milestones)} milestones, {len(plan.tasks)} tasks ({done} done), "
          f"{sum(not q.answered for q in plan.questions)} open questions")
    for t in plan.tasks:
        if not t.done:
            flags = []
            if is_manual(cfg, t):
                flags.append("manual")
            if blocking_questions(plan, t):
                flags.append("blocked by " + ",".join(q.id for q in blocking_questions(plan, t)))
            print(f"  next: {t.id} {t.title}" + (f"  [{'; '.join(flags)}]" if flags else ""))
            break
    return 1 if errors else 0


def cmd_checks(args, cfg) -> int:
    """Local checks that apply to the working tree (its plan says which tasks are done)."""
    text = Path(args.file or cfg["plan"]).read_text(encoding="utf-8")
    run_now, skipped = applicable_checks(cfg, parse_plan(text))
    if args.json:
        emit({"run": run_now, "skipped": [{"run": c, "after": a} for c, a in skipped]})
        return 0
    for c in run_now:
        print(c)
    for c, a in skipped:
        print(f"# skipped until {a} is done: {c}", file=sys.stderr)
    return 0


def cmd_next(args, cfg) -> int:
    w = collect(cfg)
    emit(decide(cfg, w.plan, w.stack, w.stack_error, w.asked))
    return 0


def cmd_status(args, cfg) -> int:
    w = collect(cfg)
    done = sum(t.done for t in w.plan.tasks)
    print(f"Plan: {done}/{len(w.plan.tasks)} tasks done; paused={cfg['paused']}")
    for ms, title in w.plan.milestones:
        ts = [t for t in w.plan.tasks if t.milestone == ms]
        mark = "manual" if ms in cfg.get("manual", []) else ""
        print(f"  {ms} {title}: {sum(t.done for t in ts)}/{len(ts)} {mark}")
    open_q = [q for q in w.plan.questions if not q.answered]
    if open_q:
        print("Open questions:")
        for q in open_q:
            print(f"  {q.id} {q.text[:100]}" + (f" (blocks {', '.join(q.blocks)})" if q.blocks else ""))
    print("Stack (bottom first):" if w.stack else "Stack: empty")
    for p in w.stack:
        print(f"  #{p.number} {p.title}  ci={p.ci} verdict={p.verdict} rounds={p.review_rounds} "
              f"fixes={p.fix_rounds} feedback={p.human_feedback} labels={','.join(p.labels)}")
    if w.stack_error:
        print(f"Stack problem: {w.stack_error}")
    for i in w.issues:
        print(f"Open harness issue #{i['number']}: {i['title']}")
    print("Next:", json.dumps(decide(cfg, w.plan, w.stack, w.stack_error, w.asked)))
    return 0


def cmd_tick(args, cfg) -> int:
    """Do the cheap bookkeeping, then print the single heavy action for Claude.

    With --run, this is one step of a multi-action run: it holds the run lock, counts actions
    against the run budget, and says whether the caller should stop (`stop`) or wait for CI
    (`wait`) instead of ending the run.
    """
    notes: list[str] = []
    lock = None
    if args.run:
        dirty = worktree_dirty()
        if dirty:
            emit({"action": "idle", "stop": True, "wait": False, "notes": notes,
                  "summary": "the working tree has uncommitted changes after the last action; stopping. "
                             f"Files:\n{dirty[:500]}"})
            return 0
    for _ in range(10):
        w = collect(cfg)
        if args.run and lock is None:
            lock, why = acquire_lock(cfg, w.gh, w.trusted, args.run)
            if lock is None:
                emit({"action": "idle", "stop": True, "wait": False, "summary": why, "notes": notes})
                return 0
        d = decide(cfg, w.plan, w.stack, w.stack_error, w.asked)
        if d["action"] == "merge":
            notes.append(do_merge(w, d["pr"]))
            continue
        if d["action"] == "issue":
            if d.get("pr") and d.get("label"):
                add_label(w.gh, d["pr"], d["label"])
            notes.append(ensure_issue(w, d["key"], d["title"], d["body"]))
            d = {"action": "idle", "summary": d["summary"]}
        d["notes"] = notes
        if args.run:
            if d["action"] == "idle":
                # Worth waiting only if a CI result could turn into work.
                d["wait"] = (not cfg.get("paused")) and any(p.ci == "pending" for p in w.stack)
                d["stop"] = not d["wait"]
            else:
                why = budget_left(cfg, lock)
                if why:
                    d = {"action": "idle", "stop": True, "wait": False, "notes": notes,
                         "summary": f"{why}; next would have been: {d['summary']}"}
                else:
                    lock = write_lock(w.gh, lock, args.run, lock.started, lock.actions + 1, False)
                    d["stop"], d["wait"] = False, False
                    d["run"] = {"id": args.run, "action_number": lock.actions,
                                "max_actions": int(cfg["max_actions_per_run"])}
        emit(d)
        return 0
    emit({"action": "idle", "summary": "merged 10 PRs this tick; stopping here", "notes": notes,
          "stop": False, "wait": False})
    return 0


def cmd_wait(args, cfg) -> int:
    """Block until a CI result gives this run work to do, CI stops pending, or time runs out."""
    poll = float(cfg["wait_poll_seconds"])
    deadline = now_utc() + timedelta(minutes=int(cfg["ci_wait_minutes"]))
    while True:
        w = collect(cfg)
        lock = read_lock(w.gh, w.trusted)
        if lock.run != args.run or lock.released:
            emit({"ready": False, "summary": f"run {args.run} doesn't hold the lock"})
            return 0
        why = budget_left(cfg, lock)
        if why:
            emit({"ready": False, "summary": why})
            return 0
        d = decide(cfg, w.plan, w.stack, w.stack_error, w.asked)
        if d["action"] != "idle":
            emit({"ready": True, "summary": f"ready: {d['summary']}"})
            return 0
        if not any(p.ci == "pending" for p in w.stack):
            emit({"ready": False, "summary": f"nothing pending to wait for: {d['summary']}"})
            return 0
        if now_utc() >= deadline:
            emit({"ready": False, "summary": f"CI still pending after ci_wait_minutes={cfg['ci_wait_minutes']}"})
            return 0
        time.sleep(poll)


def cmd_release(args, cfg) -> int:
    gh = GitHub(detect_repo(cfg))
    trusted = set(cfg.get("trusted") or []) or {gh.call("GET", "repos/{repo}")["owner"]["login"]}
    lock = read_lock(gh, trusted)
    if lock.run != args.run or lock.released:
        emit({"released": False, "summary": f"run {args.run} doesn't hold the lock"})
        return 0
    write_lock(gh, lock, args.run, lock.started, lock.actions, True)
    emit({"released": True, "summary": f"run {args.run} released the lock after {lock.actions} actions"})
    return 0


def cmd_branch(args, cfg) -> int:
    print(branch_name(cfg, args.task, args.title))
    return 0


def cmd_open_pr(args, cfg) -> int:
    gh = GitHub(detect_repo(cfg))
    run(["git", "fetch", "--quiet", "origin", args.branch])
    if not plan_task_done_at(cfg, f"origin/{args.branch}", args.task):
        raise HarnessError(f"origin/{args.branch} doesn't tick {args.task} in {cfg['plan']}; tick it, commit, push, retry")
    body = Path(args.body_file).read_text(encoding="utf-8")
    pr = gh.call("POST", "repos/{repo}/pulls", {
        "title": f"[{args.task}] {args.title}", "head": args.branch, "base": args.base, "body": body})
    add_label(gh, pr["number"], LABEL)
    emit({"pr": pr["number"], "url": pr["html_url"]})
    return 0


def _head_sha(gh: GitHub, number: int) -> str:
    return gh.call("GET", f"repos/{{repo}}/pulls/{number}")["head"]["sha"]


def cmd_verdict(args, cfg) -> int:
    gh = GitHub(detect_repo(cfg))
    sha = args.sha or _head_sha(gh, args.pr)
    body = Path(args.body_file).read_text(encoding="utf-8")
    gh.call("POST", f"repos/{{repo}}/issues/{args.pr}/comments",
            {"body": f"<!-- harness:verdict sha={sha} verdict={args.verdict} -->\n{body}"})
    keep, drop = (LABEL_APPROVED, LABEL_CHANGES) if args.verdict == "approve" else (LABEL_CHANGES, LABEL_APPROVED)
    remove_label(gh, args.pr, drop)
    add_label(gh, args.pr, keep)
    emit({"pr": args.pr, "sha": sha, "verdict": args.verdict})
    return 0


def cmd_mark(args, cfg) -> int:
    gh = GitHub(detect_repo(cfg))
    body = Path(args.body_file).read_text(encoding="utf-8") if args.body_file else ""
    if args.kind == "fixci":
        marker = f"<!-- harness:fixci sha={args.sha or _head_sha(gh, args.pr)} -->"
    else:
        marker = "<!-- harness:addressed -->"
    gh.call("POST", f"repos/{{repo}}/issues/{args.pr}/comments", {"body": f"{marker}\n{body}".strip()})
    remove_label(gh, args.pr, LABEL_CHANGES)
    emit({"pr": args.pr, "marked": args.kind})
    return 0


def cmd_restack(args, cfg) -> int:
    w = collect(cfg)
    idx = next((i for i, p in enumerate(w.stack) if p.number == args.pr), None)
    if idx is None:
        raise HarnessError(f"#{args.pr} is not in the harness stack")
    emit({"restacked": restack(cfg, w.stack[idx].head, args.old_sha, w.stack[idx + 1:])})
    return 0


def cmd_escalate(args, cfg) -> int:
    w = collect(cfg)
    add_label(w.gh, args.pr, LABEL_NEEDS_HUMAN)
    emit({"result": ensure_issue(w, f"needs-human-pr-{args.pr}", f"Harness: #{args.pr} needs a human", args.reason)})
    return 0


def cmd_ask(args, cfg) -> int:
    w = collect(cfg)
    body = Path(args.body_file).read_text(encoding="utf-8")
    body += (f"\n\n---\nAnswer by writing the decision into the plan under `{args.task}` (on {cfg['base_branch']}), "
             "then close this issue. The harness won't start the task while this issue is open.")
    emit({"result": ensure_issue(w, f"ask-{args.task}", f"Harness: question before {args.task}", body)})
    return 0


def cmd_labels(args, cfg) -> int:
    ensure_labels(GitHub(detect_repo(cfg)))
    print("labels ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="harness.toml")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("validate", help="check the plan parses (offline)")
    s.add_argument("--file")
    s.set_defaults(fn=cmd_validate)
    s = sub.add_parser("checks", help="print the [checks] local commands that apply to this working tree")
    s.add_argument("--file", help="plan file (default: the plan in harness.toml, as checked out)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_checks)
    sub.add_parser("next", help="print the next action without doing anything").set_defaults(fn=cmd_next)
    sub.add_parser("status", help="human-readable state of plan, stack and issues").set_defaults(fn=cmd_status)
    s = sub.add_parser("tick", help="do bookkeeping (merges, issues) and print the heavy action")
    s.add_argument("--run", help="run id: hold the run lock and count this against the run budget")
    s.set_defaults(fn=cmd_tick)
    s = sub.add_parser("wait", help="wait (read-only) until pending CI gives this run work, or time runs out")
    s.add_argument("--run", required=True)
    s.set_defaults(fn=cmd_wait)
    s = sub.add_parser("release", help="release the run lock at the end of a run")
    s.add_argument("--run", required=True)
    s.set_defaults(fn=cmd_release)
    sub.add_parser("labels", help="create the harness labels").set_defaults(fn=cmd_labels)

    s = sub.add_parser("branch-name", help="branch name for a task")
    s.add_argument("task")
    s.add_argument("title")
    s.set_defaults(fn=cmd_branch)

    s = sub.add_parser("open-pr", help="open a labelled harness PR (task must be ticked on the branch)")
    s.add_argument("--task", required=True)
    s.add_argument("--title", required=True)
    s.add_argument("--branch", required=True)
    s.add_argument("--base", required=True)
    s.add_argument("--body-file", required=True)
    s.set_defaults(fn=cmd_open_pr)

    s = sub.add_parser("verdict", help="post the reviewer's verdict for the PR's head sha")
    s.add_argument("pr", type=int)
    s.add_argument("verdict", choices=["approve", "changes"])
    s.add_argument("--body-file", required=True)
    s.add_argument("--sha")
    s.set_defaults(fn=cmd_verdict)

    s = sub.add_parser("mark", help="record that review feedback was addressed, or a CI fix attempt")
    s.add_argument("pr", type=int)
    s.add_argument("kind", choices=["addressed", "fixci"])
    s.add_argument("--body-file")
    s.add_argument("--sha")
    s.set_defaults(fn=cmd_mark)

    s = sub.add_parser("restack", help="rebase every PR above PR onto its new head")
    s.add_argument("pr", type=int)
    s.add_argument("--old-sha", required=True, help="PR's head sha before you changed it")
    s.set_defaults(fn=cmd_restack)

    s = sub.add_parser("ask", help="ask the human a question that blocks a task (opens an issue)")
    s.add_argument("--task", required=True)
    s.add_argument("--body-file", required=True)
    s.set_defaults(fn=cmd_ask)

    s = sub.add_parser("escalate", help="label a PR needs-human and open an issue")
    s.add_argument("pr", type=int)
    s.add_argument("--reason", required=True)
    s.set_defaults(fn=cmd_escalate)

    args = ap.parse_args(argv)
    try:
        return args.fn(args, load_config(args.config))
    except HarnessError as e:
        print(f"harness error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
