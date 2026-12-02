#!/usr/bin/env python3
"""Summarize one OpenCode run (isolated opencode.db) plus its OS-Omni evaluation."""
import argparse
import collections
import json
import re
import sqlite3
from pathlib import Path


def eval_status(path: Path) -> str:
    if not path.exists():
        return "NO_EVAL"
    m = re.findall(r'evaluate: \{"status": "([A-Z_]+)"', path.read_text(errors="replace"))
    return m[-1] if m else "NO_EVAL"


def main() -> None:
    p = argparse.ArgumentParser()
    for a in ("--db", "--eval-log", "--cfg", "--rep", "--task", "--model", "--init-rc", "--run-rc", "--wall"):
        p.add_argument(a, required=True)
    a = p.parse_args()
    res = {
        "cfg": a.cfg, "rep": int(a.rep), "task": a.task, "model": a.model,
        "init_rc": int(a.init_rc), "run_rc": int(a.run_rc), "wall_s": int(a.wall),
        "status": eval_status(Path(a.eval_log)),
        "calls": 0, "input": 0, "output": 0, "reasoning": 0, "cache_read": 0,
        "first_call_input": None, "tools": {}, "batched_act_calls": 0, "act_steps": 0,
    }
    db = Path(a.db)
    if db.exists():
        con = sqlite3.connect(db)
        first = True
        for (data,) in con.execute("select data from session_message where type='assistant' order by time_created, seq"):
            t = (json.loads(data).get("tokens") or {})
            res["calls"] += 1
            res["input"] += t.get("input", 0)
            res["output"] += t.get("output", 0)
            res["reasoning"] += t.get("reasoning", 0)
            res["cache_read"] += (t.get("cache") or {}).get("read", 0)
            if first:
                res["first_call_input"] = t.get("input", 0) + (t.get("cache") or {}).get("read", 0)
                first = False
        tools = collections.Counter()
        for (data,) in con.execute("select data from session_part where type='tool'"):
            d = json.loads(data)
            name = d.get("name", "?")
            tools[name] += 1
            if name.endswith("act"):
                acts = ((d.get("state") or {}).get("input") or {}).get("actions")
                if isinstance(acts, list) and acts:
                    res["batched_act_calls"] += 1
                    res["act_steps"] += len(acts)
                else:
                    res["act_steps"] += 1
        res["tools"] = dict(tools)
    print(json.dumps(res))


if __name__ == "__main__":
    main()
