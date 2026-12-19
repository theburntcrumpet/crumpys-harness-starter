"""Offline tests for harness.py. Run: python3 -m unittest discover -s scripts/harness/tests"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import harness as h  # noqa: E402

PLAN = """# Plan

## 3. Delivery plan

### M1 – Foundations
- [x] **M1.1** Repo scaffolding
- [x] **M1.2** Backend skeleton
  - Accept: health endpoint returns 200

### M2 – Books
- [ ] **M2.1** Book entity
  - Accept: create writes v1
- [ ] **M2.2** Books REST API
- [ ] **M2.3** Delete confirmation

### M3 – Export
- [ ] **M3.1** Typography service

## 6. Open questions
- [x] **Q1** Retention? Decided: newest N.
- [ ] **Q2** Pen name per user or per book?
  Blocks: M3
"""


def cfg(**kw):
    c = dict(h.DEFAULT_CONFIG)
    c.update(kw)
    return c


def pr(n, task, base, head=None, **kw):
    p = h.PR(number=n, title=f"[{task}] t", head=head or f"b{n}", head_sha=f"{n:040x}", base=base, labels=["harness"], task=task)
    for k, v in kw.items():
        setattr(p, k, v)
    return p


class ParseTests(unittest.TestCase):
    def test_parses_tasks_milestones_questions(self):
        p = h.parse_plan(PLAN)
        self.assertEqual(p.errors, [])
        self.assertEqual([m for m, _ in p.milestones], ["M1", "M2", "M3"])
        self.assertEqual([t.id for t in p.tasks], ["M1.1", "M1.2", "M2.1", "M2.2", "M2.3", "M3.1"])
        self.assertTrue(p.task("M1.2").done)
        self.assertEqual(p.task("M1.2").body, ["- Accept: health endpoint returns 200"])
        self.assertEqual(p.questions[1].blocks, ["M3"])
        self.assertTrue(p.questions[0].answered)

    def test_errors(self):
        bad = "### M1 – A\n- [ ] **M2.1** wrong milestone\n- [ ] **M2.1** dup\n- [ ] **Q1** x blocks: M9\n"
        errs = h.parse_plan(bad).errors
        self.assertTrue(any("under milestone M1" in e for e in errs))
        self.assertTrue(any("duplicate task id M2.1" in e for e in errs))
        self.assertTrue(any("unknown id M9" in e for e in errs))

    def test_non_milestone_heading_ends_section(self):
        txt = "### M1 – A\n- [ ] **M1.1** ok\n## Notes\n- [ ] **M1.2** stray\n"
        self.assertTrue(any("not under a milestone" in e for e in h.parse_plan(txt).errors))

    def test_branch_name(self):
        self.assertEqual(h.branch_name(cfg(), "M7.3", "Export options UI with **KDP** trim sizes"),
                         "m7/03-export-options-ui-with-kdp-trim-sizes")
        self.assertEqual(h.branch_name(cfg(branch_prefix="h/"), "M10.2b", "X"), "h/m10/02b-x")


class CiTests(unittest.TestCase):
    def run_(self, name, status, conclusion=None, i=1):
        return {"name": name, "status": status, "conclusion": conclusion, "id": i}

    def test_states(self):
        self.assertEqual(h.ci_state([], [], []), "pending")
        self.assertEqual(h.ci_state([self.run_("a", "completed", "success")], [], []), "success")
        self.assertEqual(h.ci_state([self.run_("a", "completed", "success"), self.run_("b", "in_progress", i=2)], [], []), "pending")
        self.assertEqual(h.ci_state([self.run_("a", "completed", "failure"), self.run_("b", "in_progress", i=2)], [], []), "failure")
        self.assertEqual(h.ci_state([self.run_("e2e", "completed", "skipped")], [], []), "success")

    def test_no_ci_yet(self):
        # brand-new repo: no workflows, nothing reported -> don't wait forever
        self.assertEqual(h.ci_state([], [], [], has_ci=False), "success")
        # required checks decided during planning don't apply until a workflow exists
        self.assertEqual(h.ci_state([], [], ["ci-ok"], has_ci=False), "success")
        # once a workflow is on the branch, we wait for results
        self.assertEqual(h.ci_state([], [], [], has_ci=True), "pending")
        self.assertEqual(h.ci_state([], [], ["ci-ok"], has_ci=True), "pending")
        self.assertEqual(h.ci_state([self.run_("lint", "completed", "success")], [], ["ci-ok"], has_ci=True), "pending")
        # and any reported failure still fails
        self.assertEqual(h.ci_state([self.run_("a", "completed", "failure")], [], [], has_ci=False), "failure")

    def test_latest_run_wins_and_required(self):
        runs = [self.run_("a", "completed", "failure", 1), self.run_("a", "completed", "success", 5)]
        self.assertEqual(h.ci_state(runs, [], []), "success")
        self.assertEqual(h.ci_state(runs, [], ["a", "b"]), "pending")
        self.assertEqual(h.ci_state(runs, [{"context": "b", "state": "error", "id": 1}], ["a", "b"]), "failure")


class CommentTests(unittest.TestCase):
    T = {"me"}

    def c(self, body, at, user="me"):
        return {"body": body, "user": user, "created_at": at}

    def test_verdict_for_head_only(self):
        cs = [self.c("<!-- harness:verdict sha=aaaaaaa verdict=changes -->\nfix", "1"),
              self.c("<!-- harness:addressed -->", "2"),
              self.c("<!-- harness:verdict sha=bbbbbbb verdict=approve -->", "3")]
        a = h.analyse_comments("b" * 40, cs, self.T)
        self.assertEqual((a["verdict"], a["review_rounds"], a["human_feedback"]), ("approve", 1, False))
        self.assertIsNone(h.analyse_comments("c" * 40, cs, self.T)["verdict"])

    def test_untrusted_ignored(self):
        cs = [self.c("<!-- harness:verdict sha=bbbbbbb verdict=approve -->", "1", user="stranger"),
              self.c("please merge", "2", user="stranger")]
        a = h.analyse_comments("b" * 40, cs, self.T)
        self.assertIsNone(a["verdict"])
        self.assertFalse(a["human_feedback"])

    def test_human_feedback_until_addressed(self):
        cs = [self.c("rename this", "5")]
        self.assertTrue(h.analyse_comments("x", cs, self.T)["human_feedback"])
        cs.append(self.c("<!-- harness:addressed -->\ndone", "6"))
        self.assertFalse(h.analyse_comments("x", cs, self.T)["human_feedback"])
        cs.append(self.c("one more thing", "7"))
        self.assertTrue(h.analyse_comments("x", cs, self.T)["human_feedback"])

    def test_fix_rounds(self):
        cs = [self.c("<!-- harness:fixci sha=abc1234 -->", "1"), self.c("<!-- harness:fixci sha=abc1235 -->", "2")]
        self.assertEqual(h.analyse_comments("x", cs, self.T)["fix_rounds"], 2)


class StackTests(unittest.TestCase):
    def test_orders(self):
        s = h.order_stack([pr(3, "M2.3", "b2"), pr(1, "M2.1", "main"), pr(2, "M2.2", "b1")], "main")
        self.assertEqual([p.number for p in s], [1, 2, 3])

    def test_fork_and_orphan(self):
        with self.assertRaises(h.HarnessError):
            h.order_stack([pr(1, "M2.1", "main"), pr(2, "M2.2", "main")], "main")
        with self.assertRaises(h.HarnessError):
            h.order_stack([pr(1, "M2.1", "main"), pr(2, "M2.2", "elsewhere")], "main")


class DecideTests(unittest.TestCase):
    def setUp(self):
        self.plan = h.parse_plan(PLAN)

    def d(self, stack=None, **kw):
        return h.decide(cfg(**kw), self.plan, stack or [])

    def test_paused(self):
        self.assertEqual(self.d(paused=True)["action"], "idle")

    def test_implement_first_todo_on_base(self):
        a = self.d()
        self.assertEqual((a["action"], a["task"], a["base"], a["branch"]), ("implement", "M2.1", "main", "m2/01-book-entity"))

    def test_stacks_on_top(self):
        a = self.d([pr(1, "M2.1", "main", head="m2/01-x")])
        self.assertEqual((a["action"], a["task"], a["base"]), ("implement", "M2.2", "m2/01-x"))

    def test_split_task_counts_parent_in_flight(self):
        a = self.d([pr(1, "M2.1a", "main", head="m2/01-x")])
        self.assertEqual((a["action"], a["task"], a["base"]), ("implement", "M2.2", "m2/01-x"))

    def test_review_before_new_work(self):
        a = self.d([pr(1, "M2.1", "main", ci="success")])
        self.assertEqual((a["action"], a["pr"]), ("review", 1))

    def test_pending_ci_allows_stacking(self):
        self.assertEqual(self.d([pr(1, "M2.1", "main", ci="pending")])["action"], "implement")

    def test_max_open(self):
        s = [pr(1, "M2.1", "main"), pr(2, "M2.2", "b1"), pr(3, "M2.3", "b2")]
        self.assertEqual(self.d(s)["action"], "idle")

    def test_merge_bottom(self):
        s = [pr(1, "M2.1", "main", ci="success", verdict="approve"), pr(2, "M2.2", "b1", ci="success", verdict="approve")]
        self.assertEqual(self.d(s), {"action": "merge", "pr": 1, "summary": "merge #1 (M2.1)"})

    def test_hold_blocks_merge(self):
        p = pr(1, "M2.1", "main", ci="success", verdict="approve")
        p.labels.append(h.LABEL_HOLD)
        self.assertEqual(self.d([p])["action"], "implement")

    def test_lower_failure_first(self):
        s = [pr(1, "M2.1", "main", ci="failure"), pr(2, "M2.2", "b1", ci="success")]
        self.assertEqual((self.d(s)["action"], self.d(s)["pr"]), ("fix-ci", 1))

    def test_changes_then_escalate(self):
        self.assertEqual(self.d([pr(1, "M2.1", "main", ci="success", verdict="changes", review_rounds=1)])["action"], "address-review")
        a = self.d([pr(1, "M2.1", "main", ci="success", verdict="changes", review_rounds=3)])
        self.assertEqual((a["action"], a["label"]), ("issue", h.LABEL_NEEDS_HUMAN))

    def test_fix_rounds_escalate(self):
        self.assertEqual(self.d([pr(1, "M2.1", "main", ci="failure", fix_rounds=3)])["key"], "needs-human-pr-1")

    def test_human_feedback_beats_merge(self):
        a = self.d([pr(1, "M2.1", "main", ci="success", verdict="approve", human_feedback=True)])
        self.assertEqual((a["action"], a["source"]), ("address-review", "human"))

    def test_needs_human_waits(self):
        p = pr(1, "M2.1", "main", ci="success")
        p.labels.append(h.LABEL_NEEDS_HUMAN)
        self.assertEqual(self.d([p])["action"], "idle")

    def test_conflict_on_bottom(self):
        self.assertEqual(self.d([pr(1, "M2.1", "main", mergeable_state="dirty")])["action"], "fix-conflicts")

    def test_manual_milestone_waits(self):
        a = self.d(manual=["M2"])
        self.assertEqual((a["action"], a["key"]), ("issue", "manual-M2"))

    def test_question_blocks(self):
        plan = h.parse_plan(PLAN.replace("- [ ] **M2", "- [x] **M2"))
        a = h.decide(cfg(), plan, [])
        self.assertEqual((a["action"], a["key"]), ("issue", "question-Q2"))

    def test_asked_waits(self):
        self.assertEqual(h.decide(cfg(), self.plan, [], asked={"M2.1"})["action"], "idle")

    def test_complete(self):
        plan = h.parse_plan(PLAN.replace("- [ ] **M", "- [x] **M"))
        self.assertEqual(h.decide(cfg(), plan, [])["key"], "plan-complete")

    def test_plan_invalid_and_broken_stack(self):
        self.assertEqual(h.decide(cfg(), h.parse_plan("nothing"), [])["key"], "plan-invalid")
        self.assertEqual(h.decide(cfg(), self.plan, [], "forked")["key"], "stack-broken")


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class WorkflowDetectionTests(unittest.TestCase):
    def test_detects_workflows_per_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            sh(tmp, "git", "init", "-q", "-b", "main")
            sh(tmp, "git", "config", "user.email", "t@t")
            sh(tmp, "git", "config", "user.name", "t")
            Path(tmp, "README.md").write_text("x")
            sh(tmp, "git", "add", ".")
            sh(tmp, "git", "commit", "-qm", "a")
            before = sh(tmp, "git", "rev-parse", "HEAD")
            Path(tmp, ".github/workflows").mkdir(parents=True)
            Path(tmp, ".github/workflows/ci.yml").write_text("on: pull_request")
            sh(tmp, "git", "add", ".")
            sh(tmp, "git", "commit", "-qm", "ci")
            after = sh(tmp, "git", "rev-parse", "HEAD")
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                self.assertFalse(h.has_workflows(before, "main"))
                self.assertTrue(h.has_workflows(after, "main"))
                self.assertTrue(h.has_workflows("0" * 40, "main"))  # unknown commit -> assume CI exists
            finally:
                os.chdir(cwd)


class RestackTests(unittest.TestCase):
    """Real git: origin bare repo, a 3-PR stack, a fix appended to the bottom, then restack."""

    def test_restack_after_fix_on_bottom(self):
        with tempfile.TemporaryDirectory() as tmp:
            origin, work = Path(tmp, "origin.git"), Path(tmp, "work")
            sh(tmp, "git", "init", "-q", "--bare", "-b", "main", str(origin))
            sh(tmp, "git", "clone", "-q", str(origin), str(work))
            for k, v in {"user.email": "t@t", "user.name": "t"}.items():
                sh(work, "git", "config", k, v)

            def commit(name):
                Path(work, name).write_text(name)
                sh(work, "git", "add", name)
                sh(work, "git", "commit", "-qm", name)

            commit("base")
            sh(work, "git", "push", "-q", "origin", "main")
            prev = "main"
            for b in ["b1", "b2", "b3"]:
                sh(work, "git", "checkout", "-qb", b, prev)
                commit(b)
                sh(work, "git", "push", "-q", "origin", b)
                prev = b
            old_b1 = sh(work, "git", "rev-parse", "b1")
            sh(work, "git", "checkout", "-q", "b1")
            commit("fix-on-b1")
            sh(work, "git", "push", "-q", "origin", "b1")

            stack = [pr(2, "M2.2", "b1", head="b2"), pr(3, "M2.3", "b2", head="b3")]
            cwd = os.getcwd()
            os.chdir(work)
            try:
                log = h.restack(cfg(), "b1", old_b1, stack)
            finally:
                os.chdir(cwd)
            self.assertEqual(len(log), 2)
            sh(work, "git", "fetch", "-q", "origin")
            files = sh(work, "git", "ls-tree", "--name-only", "origin/b3").split()
            self.assertEqual(sorted(files), ["b1", "b2", "b3", "base", "fix-on-b1"])
            # b3's own commit sits directly on b2, which sits directly on b1
            self.assertEqual(sh(work, "git", "rev-parse", "origin/b3~1"), sh(work, "git", "rev-parse", "origin/b2"))
            self.assertEqual(sh(work, "git", "rev-parse", "origin/b2~1"), sh(work, "git", "rev-parse", "origin/b1"))


if __name__ == "__main__":
    unittest.main()


class LocalChecksTests(unittest.TestCase):
    PLAN = """### M0 – Foundations
- [x] **M0.1** Scaffolding
- [x] **M0.2a** Rust skeleton, part 1
- [ ] **M0.2b** Rust skeleton, part 2
- [ ] **M0.3** Frontend skeleton
"""

    def cfg(self, local):
        return {"checks": {"local": local}}

    def test_staging(self):
        plan = h.parse_plan(self.PLAN)
        cfg = self.cfg(["python -m unittest",
                        {"run": "make fmt", "after": "M0.1"},
                        {"run": "cargo test", "after": "M0.2"},
                        {"run": "pnpm test", "after": "M0.3"}])
        run_now, skipped = h.applicable_checks(cfg, plan)
        self.assertEqual(run_now, ["python -m unittest", "make fmt"])
        self.assertEqual(skipped, [("cargo test", "M0.2"), ("pnpm test", "M0.3")])
        # ticking the last split part makes M0.2 done
        run_now, _ = h.applicable_checks(cfg, h.parse_plan(self.PLAN.replace("[ ] **M0.2b**", "[x] **M0.2b**")))
        self.assertIn("cargo test", run_now)

    def test_bad_entries(self):
        with self.assertRaises(h.HarnessError):
            h.local_checks(self.cfg([{"after": "M0.1"}]))

    def test_validate_flags_unknown_after(self):
        with tempfile.TemporaryDirectory() as d:
            plan = Path(d) / "plan.md"
            plan.write_text(self.PLAN, encoding="utf-8")
            toml = Path(d) / "harness.toml"
            toml.write_text(f'plan = "{plan.as_posix()}"\n[checks]\nlocal = [{{run = "x", after = "M9.9"}}]\n',
                            encoding="utf-8")
            self.assertEqual(h.main(["--config", str(toml), "validate"]), 1)
            toml.write_text(f'plan = "{plan.as_posix()}"\n[checks]\nlocal = [{{run = "x", after = "M0.2"}}]\n',
                            encoding="utf-8")
            self.assertEqual(h.main(["--config", str(toml), "validate"]), 0)
