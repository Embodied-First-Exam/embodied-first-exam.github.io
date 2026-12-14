#!/usr/bin/env python3
"""Each real-robot task's text in data/realworld.json (`setup`, the panel's Task section) from its prompt: the `## Task`
section of the task's instruction.md in the realrobot repo (owner, 2026-12-08: the short prompt the agent gets, in place
of the long setup paragraph), and `repo_dir`, the task's folder in that repo (the panel's link to its files and SOP on
GitHub). Every task of every real-robot suite must map to a task folder, or the script stops.

usage: python3 scripts/realworld_prompts.py [<realrobot repo checkout>] [--check]
  default checkout: $RW_REPO, else ../embodied-first-exam-realrobot next to this site (github.com/mll-lab-nu/embodied-first-exam-realrobot)
  --check: change nothing; exit 1 if a task's text differs from its prompt"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(HERE, "data", "realworld.json")
BENCH = {"robodojo-real": "robodojo", "roboarc-real": "roboarc", "pandadyn-real": "pandadyn", "robopaint-real": "robopaint"}
DIR_OF = {("roboarc-real", "ikea_ikea365"): "roboarc-ikea365-real"}   # task ids whose folder name is not <bench>-<id>-real


def task_dir(suite: str, tid: str) -> str:
    """tasks/<benchmark>/<folder> of a site task, relative to the repo root"""
    b = BENCH[suite]
    return f"tasks/{b}/" + DIR_OF.get((suite, tid), f"{b}-{tid.replace('_', '-').lower()}-real")


def section(md: str, name: str) -> str:
    m = re.search(rf"^## {name}[ \t]*\n(.*?)(?=^## |\Z)", md, re.S | re.M)
    return m.group(1).strip() if m else ""


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    check = "--check" in sys.argv
    repo = args[0] if args else os.environ.get("RW_REPO", os.path.join(os.path.dirname(HERE), "embodied-first-exam-realrobot"))
    rw = json.load(open(DATA))
    changed, missing = 0, []
    for s in rw["suites"]:
        if s["id"] not in BENCH:
            missing.append(f"suite {s['id']}: no benchmark folder known")
            continue
        for t in s["tasks"]:
            p = os.path.join(repo, task_dir(s["id"], t["id"]), "instruction.md")
            if not os.path.isfile(p):
                missing.append(f"{s['id']}/{t['id']}: {p}")
                continue
            text = section(open(p).read(), "Task")
            if not text:
                missing.append(f"{s['id']}/{t['id']}: no ## Task in {p}")
                continue
            rel = task_dir(s["id"], t["id"])
            if t.get("setup") != text or t.get("repo_dir") != rel:
                changed += 1
                t["setup"] = text
                t["repo_dir"] = rel     # the task's folder in the realrobot repo (the panel's GitHub link)
    if missing:
        print("not mapped:\n  " + "\n  ".join(missing), file=sys.stderr)
        return 1
    if check:
        print(f"{changed} task text(s) differ from their prompts")
        return 1 if changed else 0
    with open(DATA, "w") as f:
        json.dump(rw, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{sum(len(s['tasks']) for s in rw['suites'])} real-robot tasks; {changed} text(s) updated from their prompts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
