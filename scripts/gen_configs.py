#!/usr/bin/env python3
"""Generate configs/C0..C3 OpenCode project directories from skill/SKILL.md."""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL = (ROOT / "skill" / "SKILL.md").read_text()
RULES = re.sub(r"\A---\n.*?\n---\n\n?", "", SKILL, count=1, flags=re.S)
DENY = [
    "shell", "read", "write", "edit", "patch", "glob", "grep", "list", "task",
    "webfetch", "websearch", "todowrite", "todoread", "question",
    "external_directory", "codesearch", "lsp", "execute", "subagent",
    "automation", "run_job",
]

CONFIGS = {
    "C0": {"batch": "0", "agents": None, "skill": False},
    "C1": {"batch": "1", "agents": None, "skill": False},
    "C2": {"batch": "1", "agents": RULES, "skill": False},
    "C3": {"batch": "1", "agents": "Before taking any action, you MUST load the `cua-efficiency` skill using the `skill` tool.\n", "skill": True},
}


def project_config(batch: str, allow_skill: bool) -> dict:
    deny = DENY + ([] if allow_skill else ["skill"])
    return {
        "$schema": "https://opencode.ai/config.json",
        "mcp": {
            "servers": {
                "osomni": {
                    "type": "local",
                    "command": ["{env:BENCH_PYTHON}", "{env:BENCH_ROOT}/bridge/osomni_mcp.py"],
                    "environment": {
                        "OSOMNI_RUNTIME_URL": "http://127.0.0.1:15001",
                        "OSOMNI_RUNTIME_TOKEN": "linuxbench-runtime-token",
                        "OSOMNI_SHOT_DIR": "{env:BENCH_SHOT_DIR}",
                        "OSOMNI_ENABLE_SHELL": "1",
                        "OSOMNI_ENABLE_BATCH": batch,
                        "OSOMNI_MAX_ACTIONS": "200",
                    },
                    "codemode": False,
                    "timeout": {"startup": 60000, "catalog": 60000, "execution": 180000},
                }
            }
        },
        "permissions": [{"action": a, "resource": "*", "effect": "deny"} for a in deny],
    }


def main() -> None:
    for name, spec in CONFIGS.items():
        d = ROOT / "configs" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "opencode.jsonc").write_text(json.dumps(project_config(spec["batch"], spec["skill"]), indent=2) + "\n")
        agents = d / "AGENTS.md"
        if spec["agents"]:
            agents.write_text(spec["agents"])
        elif agents.exists():
            agents.unlink()
        if spec["skill"]:
            sk = d / ".opencode" / "skills" / "cua-efficiency"
            sk.mkdir(parents=True, exist_ok=True)
            (sk / "SKILL.md").write_text(SKILL)
        print("wrote", d)


if __name__ == "__main__":
    main()
