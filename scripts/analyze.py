#!/usr/bin/env python3
"""analyze.py DIR [DIR...] -> Markdown report over every result.json found."""
import collections
import json
import statistics as st
import sys
from pathlib import Path

rows = [json.loads(p.read_text()) for d in sys.argv[1:] for p in Path(d).rglob("result.json") if p.stat().st_size]
if not rows:
    sys.exit("no result.json files found")
cfgs = sorted({r["cfg"] for r in rows})
tasks = sorted({r["task"] for r in rows})


def agg(rs):
    ok = [r for r in rs if r["status"] == "PASS"]
    med = lambda k: st.median([r[k] for r in rs]) if rs else 0  # noqa: E731
    return {
        "n": len(rs), "pass": len(ok), "calls": med("calls"), "input": med("input"),
        "output": med("output"), "wall": med("wall_s"),
        "first": st.median([r["first_call_input"] or 0 for r in rs]) if rs else 0,
    }


print(f"# cua-efficiency ablation ({rows[0]['model']}, {len(rows)} runs)\n")
print("## Overall (median per run)\n")
print("| cfg | runs | pass | calls | input tok | output tok | wall s | call-1 input |")
print("|---|---|---|---|---|---|---|---|")
base = None
for c in cfgs:
    g = agg([r for r in rows if r["cfg"] == c])
    base = base or g
    print(f"| {c} | {g['n']} | {g['pass']}/{g['n']} | {g['calls']:.0f} | {g['input']:,.0f} | {g['output']:,.0f} | {g['wall']:.0f} | {g['first']:,.0f} |")

print("\n## Paired by task (sum of input tokens over tasks where every cfg has a run, vs C0)\n")
by = collections.defaultdict(list)
for r in rows:
    by[(r["cfg"], r["task"])].append(r)
common = [t for t in tasks if all(by.get((c, t)) for c in cfgs)]
tot = {c: sum(st.mean([r["input"] for r in by[(c, t)]]) for t in common) for c in cfgs}
ref = tot.get("C0") or next(iter(tot.values()))
for c in cfgs:
    print(f"- {c}: {tot[c]:,.0f} input tokens ({(tot[c] / ref - 1) * 100:+.1f}% vs C0) over {len(common)} tasks")

print("\n## Per task\n")
print("| task | " + " | ".join(cfgs) + " |")
print("|---|" + "---|" * len(cfgs))
for t in tasks:
    cells = []
    for c in cfgs:
        rs = by.get((c, t), [])
        if not rs:
            cells.append("–"); continue
        g = agg(rs)
        cells.append(f"{g['pass']}/{g['n']} · {g['calls']:.0f} calls · {g['input'] / 1000:,.0f}k in · {g['wall']:.0f}s")
    print(f"| {t} | " + " | ".join(cells) + " |")

print("\n## Tool usage (total calls)\n")
for c in cfgs:
    tc = collections.Counter()
    b = s = 0
    for r in rows:
        if r["cfg"] == c:
            tc.update(r["tools"]); b += r["batched_act_calls"]; s += r["act_steps"]
    print(f"- {c}: {dict(tc)} · batched act calls={b} · act steps={s}")

bad = [r for r in rows if r["init_rc"] != 0 or r["status"] in ("NO_EVAL", "ERROR")]
if bad:
    print("\n## Infra problems\n")
    for r in bad:
        print(f"- {r['cfg']} r{r['rep']} {r['task']}: init_rc={r['init_rc']} run_rc={r['run_rc']} status={r['status']}")
