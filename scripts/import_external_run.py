#!/usr/bin/env python3
"""Import a run that reaches the site as a per-task table (any harness, any model) into data/exam.json and data/tasks.json.

Most runs come from the exam's generator through `make data` (scripts/export.py). A run evaluated elsewhere, for
example with another team's harness, arrives instead as one CSV per mode and a small JSON file naming the run. Adding
it to the site takes only these data files; the pages need no change:

    python3 scripts/import_external_run.py <table.csv> <run.json>      # check, register and merge one table
    python3 scripts/import_external_run.py                              # merge every registered run again
    python3 scripts/import_external_run.py --check                      # check every registered run, write nothing

<run.json>: {"id": "<harness>-<model>-<effort>", "model": "...", "harness": "...", "effort": "...", "kind": "agent",
             "label": "<harness> + <model>, reasoning <effort>", "mode": "standard" | "privileged" | "realtime",
             "expect": {"<mode>": {"tasks": n, "solved": n, ...}}}   (expect: optional totals the table must add up to)
            or, for a run already on the site (from the generator), only its per-task usage in one mode:
            {"id": "<the run's id>", "mode": "...", "usage_only": true, "expect": {...}}
<table.csv>: a header row, then one row per core task of that mode: suite, task_id (the site's ids, as in tasks.json),
             solved (0 or 1), and optionally input_tokens, cached_input_tokens, output_tokens, estimated_cost_usd,
             agent_seconds (one selected trial per task; seconds of the trial, whatever clock the source used; an empty
             cost is a cost not known, never 0). Other columns (such as the source's task directory) are dropped.

Registering copies the run's names to scripts/external_runs/<id>.json and the table, with only the columns above, to
scripts/external_runs/<id>.<mode>.csv; a second mode of the same run is a second table with the same id. scripts/export.py
merges every registered run again after `make data`, so a refresh from the source keeps them.

What the merge writes, the same every time (it replaces what an earlier merge wrote):

  - tasks.json: on every task of a table, results[<id>][<mode key>] = {"s": "S" | "F"} (matched on (suite, id)
    exactly; no replay link: these runs have no public replay), and, when the table has input_tokens, output_tokens and
    agent_seconds, usage[<id>][<mode key>] = [input, output, cost or null, seconds] (what the leaderboard's By model and
    By harness tables add up, on the tasks every row shown has a cost for);
  - exam.json runs[]: the run's record: done and success per mode, its suites, and the totals summed over its tables
    (est_usd and est_n, agent_s and agent_n, input_tokens, output_tokens and tok_n), where the tables have them;
  - exam.json leaderboard.shared: views[<mode>].scores[<id>] = [solved, tests, tests] and views[<mode>].suites[<id>]
    for each mode imported; views.overall only when the run covers every core mode of every core task (a task counts
    as solved there when all its core modes are); views[<mode>].usage[<id>] = {n, input, output, sec, cost, cost_n}, the
    usage summed over that mode's core tasks (cost over the cost_n tasks that have one); views.overall.usage[<id>] for
    every run on the Overall board (overall_usage: per trial over all core modes, trial-weighted); shown_sets[<id>] (every suite
    current); and the id in alt_runs.

A run still going on (run.json "partial": true) may miss core tasks of its tables: it is scored on the tests it has
finished (views[<mode>].scores[<id>] = [solved, tested, tested]; Overall counts a task once all its core modes are
finished), its unfinished suites are -1 in shown_sets, and the id goes to leaderboard.shared.updating, so the boards list
it under Updating, not ranked. With "partial": false again,
every core task is needed and the run leaves Updating.
A model's own default run (run.json "default": true) goes to leaderboard.shared.runs instead of alt_runs.

A usage-only table (run.json "usage_only") is for a run the generator already puts on the site: its solved column must
agree with that run's results on every task, and the merge writes only tasks.json usage and views[<mode>].usage, leaving
the run's results, record and scores as the generator wrote them.

On the boards an imported run is a ranked row of its own in every Core setting it has a score for, beside the
generator's runs (leaderboard.shared.runs); By model and By harness show it with the other runs of its model or harness
(assets/app.js lensView). A new harness or model needs no other change: the maker's mark comes from the model name
(app.js MAKERS) and the harness is shown by its name.

Before writing, each table is checked against the site's core set of its mode (tasks.json `core` holds the mode key):
the same (suite, id) pairs, no duplicates, solved 0 or 1, and the expected totals. If the core set has changed it
prints the difference both ways and writes nothing; a table is the snapshot of its run and is never trimmed to fit.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
REG = Path(__file__).resolve().parent / "external_runs"
MODE_KEY = {"standard": "s", "privileged": "p", "realtime": "t"}
COLS = ["suite", "task_id", "solved", "input_tokens", "cached_input_tokens", "output_tokens", "estimated_cost_usd", "agent_seconds"]
SUMS = {"estimated_cost_usd": ("est_usd", "est_n"), "agent_seconds": ("agent_s", "agent_n"),
        "input_tokens": ("input_tokens", "tok_n"), "output_tokens": ("output_tokens", "tok_n")}
NAME_KEYS = ("id", "model", "harness", "effort", "kind", "label", "partial", "default", "usage_only", "usage_from", "expect")


def num(d: Decimal):
    return int(d) if d == d.to_integral_value() else float(d)


def read_table(text: str) -> list[dict]:
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows or not {"suite", "task_id", "solved"} <= set(rows[0]):
        raise SystemExit("a table needs the columns suite, task_id and solved")
    return rows


def registered() -> dict[str, tuple[dict, dict[str, list[dict]]]]:
    out = {}
    for meta_path in sorted(REG.glob("*.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        tables = {}
        for f in sorted(REG.glob(f"{meta['id']}.*.csv")):
            mode = f.name[len(meta["id"]) + 1:-len(".csv")]
            if mode in MODE_KEY:
                tables[mode] = read_table(f.read_text(encoding="utf-8"))
        out[meta["id"]] = (meta, tables)
    return out


def check(meta: dict, mode: str, rows: list[dict], tasks: list[dict], exam: dict | None = None) -> list[str]:
    errs, rid, key = [], meta["id"], MODE_KEY[mode]
    if meta.get("usage_only"):
        if exam is not None and not any(r["id"] == rid for r in exam.get("runs") or []):
            errs.append(f"{rid} {mode}: usage only, but the site has no run {rid}")
        by = {(t["suite"], t["id"]): t for t in tasks}
        for r in rows:
            t = by.get((r["suite"], r["task_id"]))
            st = ((t or {}).get("results") or {}).get(rid, {}).get(key, {}).get("s") if t else None
            if t and ("1" if st == "S" else "0") != r["solved"]:
                errs.append(f"{rid} {mode}: {r['suite']}/{r['task_id']} solved {r['solved']} in the table, {st or 'no result'} on the site")
    pairs = [(r["suite"], r["task_id"]) for r in rows]
    if len(pairs) != len(set(pairs)):
        errs.append(f"{rid} {mode}: duplicate (suite, task_id) rows")
    core = {(t["suite"], t["id"]) for t in tasks if key in (t.get("core") or "")}
    extra, missing = sorted(set(pairs) - core), sorted(core - set(pairs))
    if extra or (missing and not meta.get("partial")):
        errs.append(f"{rid} {mode}: the table ({len(set(pairs))} tasks) and the site's core {mode} set ({len(core)}) differ")
        errs += [f"  only in the table: {s}/{i}" for s, i in extra]
        errs += [f"  only on the site:  {s}/{i}" for s, i in missing]
    if any(r["solved"] not in ("0", "1") for r in rows):
        errs.append(f"{rid} {mode}: solved must be 0 or 1")
    got = {"tasks": len(rows), "solved": sum(int(r["solved"]) for r in rows), "suites": len({r["suite"] for r in rows})}
    for k in COLS[3:]:
        if any(r.get(k) not in (None, "") for r in rows):
            got[k] = sum(Decimal(r[k]) for r in rows if r.get(k) not in (None, ""))
            got[k.replace("estimated_cost_usd", "cost") + "_n"] = sum(r.get(k) not in (None, "") for r in rows)
    for k, v in ((meta.get("expect") or {}).get(mode) or {}).items():
        if (Decimal(v) if isinstance(v, str) else v) != got.get(k):
            errs.append(f"{rid} {mode}: {k} is {got.get(k)}, expected {v}")
    return errs


USAGE = ("input_tokens", "output_tokens", "estimated_cost_usd", "agent_seconds")


def merge_usage(rid: str, tables: dict[str, list[dict]], exam: dict, tasks: list[dict]) -> None:
    """tasks.json usage[rid] and views[mode].usage[rid] from the tables that have usage columns (replacing earlier ones).
    A row's empty cell is a value its trial has none of (never 0): tokens count over the n rows with input and output
    tokens, time over sec_n, cost over cost_n; `of` is the table's rows (the mode's core tasks)."""
    by = {mode: {(r["suite"], r["task_id"]): r for r in rows} for mode, rows in tables.items()
          if rows and any(r.get(c) not in (None, "") for r in rows for c in USAGE)}
    cell = lambda r, c: num(Decimal(r[c])) if r.get(c) not in (None, "") else None
    for t in tasks:
        use = t.get("usage") or {}
        use.pop(rid, None)
        here = {MODE_KEY[m]: [cell(rows[(t["suite"], t["id"])], c) for c in USAGE] for m, rows in by.items()
                if (t["suite"], t["id"]) in rows and any(rows[(t["suite"], t["id"])].get(c) not in (None, "") for c in USAGE)}
        if here:
            use[rid] = here
        if use:
            t["usage"] = use
        else:
            t.pop("usage", None)
    views = exam["leaderboard"]["shared"]["views"]
    for vid, vw in views.items():
        (vw.get("usage") or {}).pop(rid, None)
        if "usage" in vw and not vw["usage"]:
            del vw["usage"]
    has = lambda r, *cs: all(r.get(c) not in (None, "") for c in cs)
    for mode, rows in by.items():
        rs = list(rows.values())
        tok = [r for r in rs if has(r, "input_tokens", "output_tokens")]
        tot = lambda rr, c: num(sum((Decimal(r[c]) for r in rr if has(r, c)), Decimal(0)))
        views[mode].setdefault("usage", {})[rid] = {"n": len(tok), "input": tot(tok, "input_tokens"), "output": tot(tok, "output_tokens"),
            "sec": tot(rs, "agent_seconds"), "sec_n": sum(has(r, "agent_seconds") for r in rs),
            "cost": tot(rs, "estimated_cost_usd"), "cost_n": sum(has(r, "estimated_cost_usd") for r in rs), "of": len(rs)}


def overall_usage(exam: dict) -> None:
    """views.overall.usage[<id>] for every run with an Overall score: its usage per trial over the core trials of all
    modes, trial-weighted (sums over trials, never a mean of the modes' means): {n, input, output, sec, sec_n, cost,
    cost_n, of}, each the per-mode usage summed (views[<mode>].usage: tokens over n trials, time over sec_n, cost over
    cost_n). Where a run has no per-mode usage for cost or time, the run's own totals over its core trials (est_usd and
    est_n, agent_s and agent_n). `of` is the run's core trials, its tests summed over the modes (views[<mode>].scores)."""
    views = exam["leaderboard"]["shared"]["views"]
    ov = views.get("overall")
    if not ov:
        return
    ov.pop("usage", None)
    runs = {r["id"]: r for r in exam.get("runs") or []}
    dsum = lambda xs: num(sum((Decimal(str(x)) for x in xs), Decimal(0)))
    out = {}
    for rid in ov.get("scores") or {}:
        modes = [m for m in MODE_KEY if rid in (views.get(m, {}).get("scores") or {})]
        of = sum(views[m]["scores"][rid][1] for m in modes)
        per = [views[m]["usage"][rid] for m in modes if rid in (views[m].get("usage") or {})]
        r = runs.get(rid, {})
        u = {"n": sum(x["n"] for x in per), "input": dsum(x["input"] for x in per), "output": dsum(x["output"] for x in per),
             "sec": dsum(x["sec"] for x in per), "sec_n": sum(x.get("sec_n", x["n"]) for x in per),
             "cost": dsum(x["cost"] for x in per), "cost_n": sum(x["cost_n"] for x in per)}
        if not u["sec_n"] and r.get("agent_n"):
            u.update(sec=r["agent_s"], sec_n=r["agent_n"])
        if not u["cost_n"] and r.get("est_n"):
            u.update(cost=r["est_usd"], cost_n=r["est_n"])
        if u["n"] or u["sec_n"] or u["cost_n"]:
            out[rid] = {**u, "of": of}
    if out:
        ov["usage"] = out


def merge_all(runs: dict, exam: dict, tasks: list[dict]) -> list[str]:
    """Merge every registered run, then the Overall usage of every run (what `make runs` writes and check.py replays)."""
    said = [merge(meta, tables, exam, tasks) for meta, tables in runs.values()]
    overall_usage(exam)
    return said


def merge(meta: dict, tables: dict[str, list[dict]], exam: dict, tasks: list[dict]) -> str:
    rid = meta["id"]
    if meta.get("usage_only"):
        merge_usage(rid, tables, exam, tasks)
        vws = exam["leaderboard"]["shared"]["views"]
        return f"{rid}: usage in " + ", ".join(f"{m} ({vws[m]['usage'][rid]['n']} tasks)" for m in tables if rid in (vws[m].get("usage") or {}))
    by = {mode: {(r["suite"], r["task_id"]): r for r in rows} for mode, rows in tables.items()}
    order = [s["id"] for s in exam.get("suites") or []]
    sort_suites = lambda d: {s: d[s] for s in sorted(d, key=lambda s: order.index(s) if s in order else len(order))}
    views = {}                                  # view id -> {suite: [solved, tests]}
    covers_all = True
    open_suites = set()                         # suites with a core test this run has not finished
    for t in tasks:
        res = t.get("results") or {}
        res.pop(rid, None)
        cell = {}
        for mode, rows in by.items():
            r = rows.get((t["suite"], t["id"]))
            if r:
                cell[MODE_KEY[mode]] = {"s": "S" if r["solved"] == "1" else "F"}
                v = views.setdefault(mode, {}).setdefault(t["suite"], [0, 0])
                v[0] += r["solved"] == "1"
                v[1] += 1
        core = [c for c in (t.get("core") or "") if c in MODE_KEY.values()]
        if core:
            if all(c in cell for c in core):
                v = views.setdefault("overall", {}).setdefault(t["suite"], [0, 0])
                v[0] += all(cell[c]["s"] == "S" for c in core)
                v[1] += 1
            else:
                covers_all = False
                open_suites.add(t["suite"])
        if cell:
            res[rid] = cell
        if res or "results" in t:
            t["results"] = res
    if not covers_all and not meta.get("partial"):
        views.pop("overall", None)
    rec = {"id": rid, **{k: meta[k] for k in ("model", "harness", "effort", "label") if k in meta}, "kind": meta.get("kind", "agent"),
           "done": {m: len(rows) for m, rows in tables.items()},
           "success": {m: sum(int(r["solved"]) for r in rows) for m, rows in tables.items()},
           "suites": list(sort_suites({s: 1 for rows in tables.values() for s in (r["suite"] for r in rows)}))}
    allrows = [r for rows in tables.values() for r in rows]
    for col, (k, n) in SUMS.items():
        have = [r for r in allrows if r.get(col) not in (None, "")]
        if have:
            rec[k] = num(sum(Decimal(r[col]) for r in have))
            rec[n] = len(have)
    exam["runs"] = [x for x in exam["runs"] if x["id"] != rid] + [rec]
    sh = exam["leaderboard"]["shared"]
    for vw in sh["views"].values():
        vw.get("scores", {}).pop(rid, None)
        vw.get("suites", {}).pop(rid, None)
    for vid, suites in views.items():
        vw = sh["views"][vid]
        tested = sum(v[1] for v in suites.values()) if meta.get("partial") else vw["tests"]
        vw["scores"][rid] = [sum(v[0] for v in suites.values()), tested, tested]
        vw["suites"][rid] = sort_suites(suites)
    sh.setdefault("shown_sets", {})[rid] = {s: -1 if meta.get("partial") and s in open_suites else 0 for s in rec["suites"]}
    upd = [x for x in sh.get("updating") or [] if x != rid] + ([rid] if meta.get("partial") else [])
    if upd or "updating" in sh:
        sh["updating"] = upd
    if meta.get("default") and rid not in sh["runs"]:
        sh["runs"].append(rid)
        sh["alt_runs"] = [x for x in sh.get("alt_runs") or [] if x != rid]
    if rid not in sh["runs"]:
        sh["alt_runs"] = [x for x in sh.get("alt_runs") or [] if x != rid] + [rid]
    merge_usage(rid, tables, exam, tasks)
    return f"{rid}: " + ", ".join(f"{vid} {vw['scores'][rid][0]}/{vw['tests']}" for vid, vw in sh["views"].items() if rid in vw["scores"])


def register(csv_path: Path, meta_path: Path) -> None:
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    mode = meta.get("mode")
    if mode not in MODE_KEY or not re.fullmatch(r"[\w.-]+", meta.get("id", "")):
        raise SystemExit("run.json needs an id (letters, digits, _ . -) and a mode: standard, privileged or realtime")
    for k in () if meta.get("usage_only") else ("model", "harness"):
        if not meta.get(k):
            raise SystemExit(f"run.json needs {k}")
    rows = read_table(csv_path.read_text(encoding="utf-8"))
    cols = [c for c in COLS if c in rows[0]]
    REG.mkdir(exist_ok=True)
    old = REG / f"{meta['id']}.json"
    names = json.loads(old.read_text(encoding="utf-8")) if old.is_file() else {}
    names.update({k: meta[k] for k in NAME_KEYS if k in meta and k != "expect"})
    if meta.get("expect"):
        names.setdefault("expect", {}).update(meta["expect"] if mode in meta["expect"] else {mode: meta["expect"]})
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    w.writerows([r[c] for c in cols] for r in rows)
    tasks = json.loads((DATA / "tasks.json").read_text(encoding="utf-8"))
    exam = json.loads((DATA / "exam.json").read_text(encoding="utf-8"))
    errs = check(names, mode, rows, tasks, exam)
    if errs:
        raise SystemExit("import_external_run: nothing written\n" + "\n".join(errs))
    old.write_text(json.dumps(names, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (REG / f"{meta['id']}.{mode}.csv").write_text(buf.getvalue(), encoding="utf-8")
    print(f"registered {meta['id']} ({mode}, {len(rows)} tasks) in {REG.relative_to(ROOT)}/")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("table", nargs="?", type=Path, help="a run's per-task CSV for one mode")
    ap.add_argument("run", nargs="?", type=Path, help="the run's JSON file (names and mode)")
    ap.add_argument("--check", action="store_true", help="only check the registered runs against the site's core set")
    args = ap.parse_args()
    if bool(args.table) != bool(args.run):
        ap.error("give both the table and the run file, or neither")
    if args.table and not args.check:
        register(args.table, args.run)
    exam = json.loads((DATA / "exam.json").read_text(encoding="utf-8"))
    tasks = json.loads((DATA / "tasks.json").read_text(encoding="utf-8"))
    runs = registered()
    errs = [e for meta, tables in runs.values() for mode, rows in tables.items() for e in check(meta, mode, rows, tasks, exam)]
    if errs:
        print("import_external_run: nothing written\n" + "\n".join(errs), file=sys.stderr)
        return 1
    if args.check:
        for meta, tables in runs.values():
            print(f"{meta['id']}: " + ", ".join(f"{m} {len(r)} tasks match the core set" for m, r in tables.items()))
        return 0
    for said in merge_all(runs, exam, tasks):
        print(said)
    (DATA / "exam.json").write_text(json.dumps(exam, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (DATA / "tasks.json").write_text(json.dumps(tasks, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
