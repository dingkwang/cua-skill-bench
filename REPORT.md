# Cut computer-use agent cost by ~58% with one skill

**Four prompt rules plus batched GUI actions cut input tokens by 57.8% and LLM calls by 57.2% on OS-Omni, with no change in pass rate (12/12).** Input tokens dominate the bill for computer-use agents: each call carries screenshots, and this endpoint has no prompt caching. So the token cut translates almost directly into cost.

## OS-Omni `cua-efficiency` Skill — Ablation Report

**Model:** DeepSeek V4.1 Flash (`DeepSeek-V4.1-Flash-1017`), called through an OpenAI-compatible endpoint (no prompt caching).
**Benchmark:** OS-Omni v1, Linux v3 VM, 6 tasks (3 Linux desktop + 3 Web) × 2 repeats = 12 runs per config.
**Agent:** OpenCode, isolated HOME/XDG per run, `--standalone`, VM restored to the same baseline snapshot before every run. Arm C (GUI tools plus a shell inside the VM); host-side built-in tools denied.

## Summary

- **Batching alone (C1 vs C0):** LLM calls fall significantly, −41.5% (paired geomean, 95% CI [−55.4%, −25.2%]). Input tokens trend down, −27.8%, but the CI [−52.9%, +1.0%] includes zero.
- **Batching + 4 rules (C2 vs C0):** calls −57.2% [−72.3%, −26.3%] and input tokens −57.8% [−77.3%, −14.9%], both significant. Wall time −27.2% [−49.1%, +9.6%] is not significant.
- **Skill delivery overhead:** in a clean container, loading the rules through the `skill` tool adds only **+123 tokens** to call 1 (5,389 → 5,512). Inlining the rules in `AGENTS.md` costs about +420 tokens on call 1 versus C0 (4,970 → 5,389).
- **Accuracy:** every config passed 12/12. This is a ceiling effect: these tasks cannot show whether the rules hurt accuracy.

## Configurations

| ID | `osomni_act` batching | Rules | `skill` tool | Environment |
|----|---|---|---|---|
| C0 | off (1 action per call) | none | denied | host |
| C1 | on (`actions[]`, `observe_after`) | none | denied | host |
| C2 | on | inlined in `AGENTS.md` | denied | host |
| C3_sandbox | on | `cua-efficiency` skill | allowed | clean container |

## Results

| Config | Env | Pass | Avg calls | Avg input | Call-1 input | Avg wall | Paired geomean Δ vs C0 (95% CI) |
|---|---|---:|---:|---:|---:|---:|---|
| C0 | host | 12/12 | 89.9 | 2,576,226 | 4,970 | 409.2 s | — |
| C1 | host | 12/12 | 48.1 | 1,628,812 | 5,055 | 350.7 s | calls −41.5% [−55.4, −25.2]; input −27.8% [−52.9, +1.0] |
| C2 | host | 12/12 | 37.2 | 1,089,812 | 5,389 | 339.6 s | calls −57.2% [−72.3, −26.3]; input −57.8% [−77.3, −14.9] |
| C3_sandbox | container | 12/12 | 32.7 | 925,681 | 5,512 | 188.4 s | n/a (different environment and time of day) |

Statistics: per-task paired log-ratios, geometric mean, cluster bootstrap over the 6 tasks. With only 6 clusters these intervals are approximate.

## Caveats

- **C3_sandbox is not directly comparable with C0–C2.** It ran in a container at a different time of day, so its lower wall time is not attributed to the skill. C0–C2 are being rerun in the same container.
- **Ceiling effect.** All configs reached 12/12, so harder tasks are needed to test the effect on accuracy.
- **Small sample.** 6 tasks × 2 repeats.

## Isolation note

When C3 ran unsandboxed on a developer machine, OpenCode discovered the user's global skills directory (`~/.claude/skills`) and injected 100+ unrelated skills into the catalog. That added about **+8,700 tokens per call** (call-1 input 14,092; average input 1,290,465; still 12/12 PASS). Run skill-enabled agents with an isolated HOME/XDG or in a container.

## The four rules

1. Use `osomni_shell` first for file tasks (Python / headless LibreOffice) instead of GUI clicking.
2. Batch visible GUI actions in `osomni_act` (`actions: [...]`, up to 15 steps) with `observe_after: true`.
3. Combine related `osomni_shell` checks into one script with concise stdout.
4. Stop and `observe` only on navigation, modals/dropdowns, or unknown coordinates.

Full skill: [`skill/SKILL.md`](skill/SKILL.md).
