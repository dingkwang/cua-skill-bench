# cua-skill-bench

**Cut computer-use agent cost by ~58%:** a 4-rule skill plus batched GUI actions cut input tokens by 57.8% and LLM calls by 57.2% on OS-Omni tasks, with an unchanged pass rate. See [REPORT.md](REPORT.md).

**Use the skill:** copy [`skill/SKILL.md`](skill/SKILL.md) to `.opencode/skills/cua-efficiency/SKILL.md` in your project (or paste the rules into `AGENTS.md`).

Ablation benchmark for the `cua-efficiency` skill on OS-Omni (Linux v3 VM) tasks,
driven by OpenCode. **Results: [REPORT.md](REPORT.md).**

The reported runs used DeepSeek V4.1 Flash through an OpenAI-compatible endpoint.
The workflow defaults to `opencode/deepseek-v4.1-flash-free` so anyone can reproduce
it; set the `model` input to use another provider.

## Configurations (all Arm C: GUI + VM shell, host built-ins denied)

| ID | `osomni_act` batching | Rules | `skill` tool |
|----|-----------------------|-------|--------------|
| C0 | off (one action per call) | none | denied |
| C1 | on (`actions[]`, `observe_after`) | none | denied |
| C2 | on | inlined in `AGENTS.md` | denied |
| C3 | on | `cua-efficiency` skill, loaded via `AGENTS.md` trigger | allowed |

C1 vs C0 isolates the tool change, C2 vs C1 the rules, C3 vs C2 the cost of
delivering the rules through the skill tool.

## Layout

- `bridge/osomni_mcp.py` – stdio MCP server (observe / act / shell). `OSOMNI_ENABLE_BATCH=0` hides batching.
- `skill/SKILL.md` – the `cua-efficiency` skill (single source of truth).
- `configs/C*/` – per-config OpenCode project dirs, generated from `skill/SKILL.md` by `scripts/gen_configs.py`.
- `tasks.txt` – task YAMLs (paths relative to the OS-Omni checkout).
- `scripts/vm_up.sh` – download the VM image, boot QEMU/KVM, start the guest runtime, `savevm baseline`.
- `scripts/run_config.sh` – run every task for one config × repeat; writes `out/<cfg>_r<n>/<task>/`.
- `scripts/metrics.py` – per-run tokens/calls/time from the isolated `opencode.db`.
- `scripts/analyze.py` – aggregate all `result.json` files into a Markdown report.
- `.github/workflows/bench.yml` – runs the matrix on GitHub-hosted Linux runners (KVM).

## Run

Actions → bench → Run workflow. Inputs: `model`, `repeats`, `configs`.
Download the `results-*` artifacts and run `python scripts/analyze.py artifacts/`.
