#!/usr/bin/env python3
"""A tiny stand-in for `gh api` used by test_tick.py. State lives in $FAKE_GH_STATE (JSON)."""
import json
import os
import re
import sys

state_path = os.environ["FAKE_GH_STATE"]
state = json.load(open(state_path))
args = sys.argv[1:]
assert args[0] == "api", args
method = args[args.index("-X") + 1] if "-X" in args else "GET"
path = next(a for a in args[1:] if not a.startswith("-") and a != method and "/" in a)
body = json.loads(sys.stdin.read()) if "--input" in args else None
state["log"].append([method, path, body])
repo = state["repo"]
path_only = path.split("?")[0]
q = dict(p.split("=", 1) for p in path.split("?")[1].split("&")) if "?" in path else {}


def out(obj, code=200):
    json.dump(state, open(state_path, "w"), indent=1)
    sys.stdout.write(f"HTTP/1.1 {code} X\nContent-Type: application/json\n\n{json.dumps(obj)}")
    sys.exit(0 if code < 400 else 1)


def page(items):
    p = int(q.get("page", 1))
    return items[(p - 1) * 100: p * 100]


prs = state["prs"]
if path_only == f"repos/{repo}":
    out({"owner": {"login": state["owner"]}})
if path_only == f"repos/{repo}/pulls" and method == "GET":
    out(page([p for p in prs.values() if p["state"] == "open"]))
m = re.fullmatch(rf"repos/{repo}/pulls/(\d+)", path_only)
if m:
    pr = prs[m.group(1)]
    if method == "PATCH":
        pr["base"]["ref"] = body["base"]
    out(pr)
m = re.fullmatch(rf"repos/{repo}/pulls/(\d+)/merge", path_only)
if m:
    prs[m.group(1)]["state"] = "closed"
    out({"merged": True})
m = re.fullmatch(rf"repos/{repo}/commits/(\w+)/check-runs", path_only)
if m:
    out({"check_runs": state["checks"].get(m.group(1), [])})
m = re.fullmatch(rf"repos/{repo}/commits/(\w+)/status", path_only)
if m:
    out({"statuses": []})
m = re.fullmatch(rf"repos/{repo}/issues/(\d+)/comments", path_only)
if m:
    if method == "POST":
        state["comments"].setdefault(m.group(1), []).append(
            {"body": body["body"], "user": {"login": state["owner"]}, "created_at": "2099-01-01T00:00:00Z"})
        out({"id": 1}, 201)
    out(page(state["comments"].get(m.group(1), [])))
if re.fullmatch(rf"repos/{repo}/pulls/\d+/(comments|reviews)", path_only):
    out([])
if path_only == f"repos/{repo}/issues":
    if method == "POST":
        n = 900 + len(state["issues"])
        state["issues"].append({"number": n, "title": body["title"], "body": body["body"], "state": "open",
                                "user": {"login": state["owner"]},
                                "labels": [{"name": lb} for lb in body.get("labels", [])]})
        out({"number": n}, 201)
    want_state = q.get("state", "open")
    want_labels = set(filter(None, q.get("labels", "").split(",")))
    out(page([i for i in state["issues"]
              if want_state in ("all", i.get("state", "open"))
              and want_labels <= {lb["name"] for lb in i.get("labels", [{"name": "harness"}])}]))
m = re.fullmatch(rf"repos/{repo}/issues/(\d+)", path_only)
if m and method == "PATCH":
    issue = next(i for i in state["issues"] if str(i["number"]) == m.group(1))
    issue.update(body)
    out(issue)
if path_only == f"repos/{repo}/labels":
    out(page([{"name": n} for n in state["labels"]]) if method == "GET" else {})
if re.fullmatch(rf"repos/{repo}/issues/\d+/labels(/.*)?", path_only):
    out([] if method != "DELETE" else None, 200)
if re.fullmatch(rf"repos/{repo}/git/refs/heads/.+", path_only):
    if state.get("refuse_branch_delete"):  # what the cloud GitHub proxy does
        out({"message": "Forbidden"}, 403)
    out(None, 204)
out({"message": f"fake gh: no route for {method} {path}"}, 404)
