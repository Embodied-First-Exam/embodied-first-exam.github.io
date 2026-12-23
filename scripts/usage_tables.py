#!/usr/bin/env python3
"""Write the per-trial usage of the generator's runs as usage-only tables (scripts/external_runs/<run>.<mode>.csv), so
that `make runs` gives every run on the boards its input, output, estimated cost and time per trial in each setting.

    python3 scripts/usage_tables.py --src <exam source checkout> [--cells <run>=<cells.json> ...] [--check]

The source is the checkout `make data` reads (SRC): its batch evaluation results (data/exam/bel_results.json), read with
its own scripts/exam_data.py rules: the core set (load_inventory), a task dir's former name, the latest finished trial
of each run on each dir, and the estimate of a trial's cost (per_request.json, else runsdb.estimate_usd at the run's
list price with long_context.json). These are the trials and the cost the generator sums into exam.json suites[].cost.
--cells: a run added to the site from its own per-trial cells (dir -> {suite, id, k, core, state, tokens,
agent_wall_s}), priced at the list price given by data/exam.yml for it (`cells_prices`) or by --price.

One row per core task of each mode: solved as the site has it, and the trial's input tokens (cached included), cached
input tokens, output tokens, estimated cost and agent seconds, each empty where the trial has none (a task without a
finished trial: all empty). A table already registered with its own source (a run.json not written here: its
`usage_from` is not "generator") is left as it is. Before writing, every run's cost and time summed per suite must equal
exam.json suites[].cost[run] (est_usd to the cent, est_n, agent_s to the second, agent_n): the same trials and prices.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
REG = Path(__file__).resolve().parent / "external_runs"
MODE_KEY = {"standard": "s", "privileged": "p", "realtime": "t"}
KEY_MODE = {v: k for k, v in MODE_KEY.items()}
sys.path.insert(0, str(Path(__file__).resolve().parent))
from export import reword  # noqa: E402  (the exporter's renaming of suite and task ids: the site's ids)
COLS = ["suite", "task_id", "solved", "input_tokens", "cached_input_tokens", "output_tokens", "estimated_cost_usd", "agent_seconds"]
# list prices of runs given as cells (USD per 1M tokens): openai/gpt-6.3-astra, as GPT-6.2 Astra, base rates
CELL_PRICES = {"codex-gpt6_3_astra-high": {"input": 8.0, "cached_input": 0.40, "output": 40.0}}


def fmt(x) -> str:
    if x is None:
        return ""
    if isinstance(x, float):
        return repr(round(x, 7)).rstrip("0").rstrip(".") if x != int(x) else str(int(x))
    return str(x)


def trial_row(tok: dict | None, usd: float | None, sec) -> dict:
    has = bool(tok) and tok.get("input") is not None
    return {"input_tokens": int(tok["input"]) if has else None,
            "cached_input_tokens": int(tok.get("cached") or 0) if has else None,
            "output_tokens": int(tok.get("output") or 0) if has else None,
            "estimated_cost_usd": usd, "agent_seconds": float(sec) if sec is not None else None}


def from_generator(src: Path) -> dict[str, dict[tuple[str, str, str], dict]]:
    """run -> (suite, task id, mode) -> the trial's usage, over the core dirs, by the generator's rules."""
    sys.path.insert(0, str(src / "scripts"))
    import exam_data as E   # noqa: E402  (the source's generator, read only)
    import runsdb           # noqa: E402
    inv = E.load_inventory()
    cfg = E._yaml(E.CONFIG)
    excluded = set(cfg.get("exclude_suites") or [])
    bel = json.loads(E.BEL.read_text())
    long_ctx = (json.loads(E.LONG_CONTEXT.read_text()).get("runs") or {}) if E.LONG_CONTEXT.is_file() else {}
    per_req = (json.loads(E.PER_REQUEST.read_text()).get("runs") or {}) if E.PER_REQUEST.is_file() else {}
    prices = E._yaml(E.ROOT / "data" / "prices.yml")
    current = {m["former_dir"]: m["dir"] for s in inv["suites"].values() for t in s["tasks"].values()
               for m in t["modes"].values() if m.get("former_dir")}
    long_ctx = {run: {current.get(d, d): v for d, v in m.items()} for run, m in long_ctx.items()}
    per_req = {run: {current.get(d, d): v for d, v in m.items()} for run, m in per_req.items()}
    index: dict[str, dict[str, dict]] = {}
    price = {}
    for run, res in bel["results"].items():
        price[run] = prices.get(str(E._yaml(E.ROOT / "data" / "agents" / f"{run}.yml").get("price") or ""))
        for d, rec in res.items():
            cell = index.setdefault(current.get(d, d), {})
            if run not in cell or rec.get("finished", 0) > cell[run].get("finished", 0):
                cell[run] = rec
    out: dict[str, dict] = defaultdict(dict)
    for sid, s in inv["suites"].items():
        if sid in excluded:
            continue
        for tid, t in s["tasks"].items():
            for mode, mv in t["modes"].items():
                if not mv.get("core"):
                    continue
                for run, rec in index.get(mv["dir"], {}).items():
                    lc = (long_ctx.get(run) or {}).get(mv["dir"])
                    lc = lc if lc and lc.get("finished") == rec.get("finished") else None
                    pq = (per_req.get(run) or {}).get(mv["dir"])
                    pq = pq if pq and pq.get("finished") == rec.get("finished") else None
                    usd = pq["usd"] if pq else runsdb.estimate_usd(rec.get("tokens"), price.get(run), lc)
                    out[run][(reword(sid), reword(tid), mode)] = trial_row(rec.get("tokens"), usd, rec.get("agent_wall_s"))
    return out


def from_cells(src: Path, run: str, path: Path) -> dict[tuple[str, str, str], dict]:
    import yaml
    cfg = yaml.safe_load((src / "data" / "exam.yml").read_text())
    ren, former = cfg.get("renamed_tasks") or {}, cfg.get("former_suites") or {}
    p = CELL_PRICES[run]
    out = {}
    for v in json.loads(path.read_text()).values():
        if not v.get("core"):
            continue
        s = former.get(v["suite"], v["suite"])
        tid = (ren.get(v["suite"]) or {}).get(v["id"], v["id"])
        tok = v.get("tokens")
        usd = None
        if tok and tok.get("input") is not None:
            tin, ca, o = float(tok["input"] or 0), float(tok.get("cached") or 0), float(tok.get("output") or 0)
            usd = ((tin - ca) * p["input"] + ca * p["cached_input"] + o * p["output"]) / 1e6
        out[(reword(s), reword(tid), KEY_MODE[v["k"]])] = trial_row(tok, usd, v.get("agent_wall_s"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--src", type=Path, required=True)
    ap.add_argument("--cells", action="append", default=[], help="<run>=<cells.json>")
    ap.add_argument("--check", action="store_true", help="check only, write nothing")
    a = ap.parse_args()
    exam = json.loads((DATA / "exam.json").read_text())
    tasks = json.loads((DATA / "tasks.json").read_text())
    sh = exam["leaderboard"]["shared"]
    board = [r for r in sh["runs"] if r not in set(sh.get("core_off") or [])]
    trials = from_generator(a.src.resolve())
    for c in a.cells:
        run, path = c.split("=", 1)
        trials[run] = from_cells(a.src.resolve(), run, Path(path))
    errs = []
    # the same trials and prices as the generator's sums (exam.json suites[].cost)
    cost = {(s["id"], run): c for s in exam.get("suites") or [] for run, c in (s.get("cost") or {}).items()}
    for run in board:
        if run not in trials:
            continue
        per = defaultdict(lambda: [0.0, 0, 0.0, 0])
        for (sid, _, _), r in trials[run].items():
            x = per[sid]
            if r["estimated_cost_usd"] is not None:
                x[0] += r["estimated_cost_usd"]; x[1] += 1
            if r["agent_seconds"] is not None:
                x[2] += r["agent_seconds"]; x[3] += 1
        for sid in {s for s, r in cost if r == run} | set(per):
            want, got = cost.get((sid, run)) or {}, per.get(sid, [0.0, 0, 0.0, 0])
            if (round(got[0], 2), got[1], round(got[2]), got[3]) != (want.get("est_usd", 0), want.get("est_n", 0), want.get("agent_s", 0), want.get("agent_n", 0)):
                errs.append(f"{run} {sid}: per-trial sums {round(got[0], 2), got[1], round(got[2]), got[3]}, exam.json {want}")
    if errs:
        print("\n".join(errs[:40]))
        raise SystemExit(f"{len(errs)} suite sums differ from exam.json: nothing written")
    written = []
    for run in board:
        if run not in trials:
            continue
        meta_path = REG / f"{run}.json"
        meta = json.loads(meta_path.read_text()) if meta_path.is_file() else {"id": run, "usage_only": True, "usage_from": "generator", "expect": {}}
        if not meta.get("usage_only"):
            continue                                       # an imported run: its own tables have its usage
        own = meta.get("usage_from") != "generator"         # a run whose tables came from elsewhere keeps those modes
        for mode, key in MODE_KEY.items():
            core = sorted((t["suite"], t["id"]) for t in tasks if key in (t.get("core") or ""))
            if own and mode in (meta.get("expect") or {}):
                continue
            rows = []
            for sid, tid in core:
                st = ((next((t for t in tasks if t["suite"] == sid and t["id"] == tid), {}).get("results") or {}).get(run) or {}).get(key, {}).get("s")
                r = trials[run].get((sid, tid, mode)) or trial_row(None, None, None)
                rows.append({"suite": sid, "task_id": tid, "solved": "1" if st == "S" else "0", **{k: fmt(v) for k, v in r.items()}})
            if not any(r["agent_seconds"] or r["input_tokens"] or r["estimated_cost_usd"] for r in rows):
                continue
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=COLS, lineterminator="\n")
            w.writeheader(); w.writerows(rows)
            n = lambda c: sum(1 for r in rows if r[c] != "")
            meta.setdefault("expect", {})[mode] = {"tasks": len(rows), "solved": sum(r["solved"] == "1" for r in rows),
                                                   "input_tokens_n": n("input_tokens"), "cost_n": n("estimated_cost_usd"), "agent_seconds_n": n("agent_seconds")}
            written.append((run, mode, len(rows), n("input_tokens"), n("estimated_cost_usd"), n("agent_seconds")))
            if not a.check:
                (REG / f"{run}.{mode}.csv").write_text(buf.getvalue(), encoding="utf-8")
        if not a.check:
            meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for w in written:
        print("%s %s: %d tasks, tokens %d, cost %d, time %d" % w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
