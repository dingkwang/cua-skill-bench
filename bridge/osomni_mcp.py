#!/usr/bin/env python3
"""Minimal MCP stdio server exposing OS-Omni's guest runtime as two GUI tools.

Tools:
  observe()            -> current screen (image) + foreground window (text)
  act(kind, ...)       -> one GUI action on the VM's desktop

Only GUI verbs are exposed. run_bash / run_python are deliberately NOT exposed so
the agent cannot bypass the interface.

Env:
  OSOMNI_RUNTIME_URL    default http://127.0.0.1:15001
  OSOMNI_RUNTIME_TOKEN  bearer token for the guest runtime
  OSOMNI_SHOT_DIR       where screenshots are also written (for debugging)
  OSOMNI_MAX_ACTIONS    hard budget; act() errors after this many actions
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request

RUNTIME = os.environ.get("OSOMNI_RUNTIME_URL", "http://127.0.0.1:15001").rstrip("/")
TOKEN = os.environ.get("OSOMNI_RUNTIME_TOKEN", "linuxbench-runtime-token")
SHOT_DIR = os.environ.get("OSOMNI_SHOT_DIR", "/tmp/osomni_shots")
MAX_ACTIONS = int(os.environ.get("OSOMNI_MAX_ACTIONS", "300"))
ENABLE_SHELL = os.environ.get("OSOMNI_ENABLE_SHELL", "0") == "1"
ENABLE_BATCH = os.environ.get("OSOMNI_ENABLE_BATCH", "1") == "1"

_state = {"actions": 0, "steps": 0, "done": False}


def _post(path: str, payload: dict, timeout: float = 120.0) -> dict:
    req = urllib.request.Request(
        RUNTIME + path,
        data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _get(path: str, timeout: float = 120.0) -> dict:
    req = urllib.request.Request(
        RUNTIME + path, headers={"Authorization": "Bearer " + TOKEN}, method="GET"
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def tool_observe() -> list[dict]:
    obs = _get("/observe")
    _state["steps"] += 1
    b64 = obs.get("screenshot_data_base64") or ""
    png = base64.b64decode(b64) if b64 else b""
    path = os.path.join(SHOT_DIR, f"step_{_state['steps']:03d}.png")
    if png:
        os.makedirs(SHOT_DIR, exist_ok=True)
        with open(path, "wb") as f:
            f.write(png)
    else:
        try:  # older runtime: binary screenshot endpoint
            req = urllib.request.Request(
                RUNTIME + "/screenshot", headers={"Authorization": "Bearer " + TOKEN}
            )
            with urllib.request.urlopen(req, timeout=120) as r:
                png = r.read()
            os.makedirs(SHOT_DIR, exist_ok=True)
            with open(path, "wb") as f:
                f.write(png)
        except Exception as exc:  # noqa: BLE001
            return [{"type": "text", "text": f"observe failed: {exc}"}]

    w = obs.get("width") or 1280
    h = obs.get("height") or 800
    header = (
        f"screen {w}x{h} | foreground={obs.get('foreground_app') or '?'}"
        f" | actions_used={_state['actions']}/{MAX_ACTIONS} | shot={path}"
    )
    return [
        {"type": "text", "text": header},
        {"type": "image", "data": base64.b64encode(png).decode(), "mimeType": "image/png"},
    ]


def _exec_single_action(args: dict) -> tuple[bool, str]:
    kind = str(args.get("kind") or args.get("type") or "").strip().lower()
    x, y = args.get("x"), args.get("y")
    target = [int(x), int(y)] if x is not None and y is not None else None

    if kind in ("tap", "click"):
        action = {"type": "tap"}
        if target:
            action["target"] = target
    elif kind in ("double_tap", "double_click"):
        action = {"type": "double_tap"}
        if target:
            action["target"] = target
    elif kind == "right_click":
        action = {"type": "right_click"}
        if target:
            action["target"] = target
    elif kind in ("type", "type_text"):
        action = {"type": "type_text", "text": str(args.get("text") or "")}
        if target:
            action["target"] = target
        if args.get("clear_first"):
            action["clear_first"] = True
    elif kind == "key":
        action = {"type": "keyboard", "action": str(args.get("key") or "enter")}
    elif kind == "hotkey":
        keys = args.get("keys") or []
        if not keys:
            return False, "hotkey needs keys"
        action = {"type": "hotkey", "keys": [str(k) for k in keys]}
    elif kind == "scroll":
        action = {
            "type": "scroll",
            "direction": str(args.get("direction") or "down"),
            "distance": int(args.get("amount") or 300),
        }
        if target:
            action["target"] = target
    elif kind == "drag":
        to = args.get("to") or []
        if len(to) != 2:
            return False, "drag needs from x/y and to [x,y]"
        action = {
            "type": "drag",
            "from_target": target,
            "to_target": [int(to[0]), int(to[1])],
            "duration_ms": int(args.get("duration_ms") or 400),
        }
    elif kind == "wait":
        action = {"type": "wait", "ms": int(args.get("ms") or 1000)}
    elif kind == "done":
        _state["done"] = True
        return True, f"marked done after {_state['actions']} actions; stop calling tools"
    else:
        return False, f"unknown kind '{kind}'. Use tap/double_tap/right_click/type/key/hotkey/scroll/drag/wait/done"

    _state["actions"] += 1
    try:
        res = _post("/action", {"action": action})
    except urllib.error.HTTPError as exc:
        body = exc.read()[:300].decode(errors="replace")
        return False, f"action failed HTTP {exc.code}: {body}"
    except Exception as exc:  # noqa: BLE001
        return False, f"action failed: {exc}"
    return bool(res.get("success", True)), str(res.get("message") or res.get("result") or "")


def tool_act(args: dict) -> list[dict]:
    if _state["done"]:
        return [{"type": "text", "text": "episode already finished"}]
    if _state["actions"] >= MAX_ACTIONS:
        return [
            {
                "type": "text",
                "text": f"action budget exhausted ({MAX_ACTIONS}). Report what is done now.",
            }
        ]

    batch = args.get("actions") if ENABLE_BATCH else None
    delay_s = max(0.05, min(2.0, float(args.get("delay_ms") or 200) / 1000.0))
    observe_after = bool(args.get("observe_after")) and ENABLE_BATCH

    if isinstance(batch, list) and batch:
        results = []
        for idx, item in enumerate(batch[:15]):
            if _state["actions"] >= MAX_ACTIONS or _state["done"]:
                break
            ok, msg = _exec_single_action(item if isinstance(item, dict) else {})
            results.append({"step": idx + 1, "ok": ok, "msg": msg})
            if not ok or _state["done"]:
                break
            time.sleep(delay_s)
        out: list[dict] = [
            {
                "type": "text",
                "text": json.dumps(
                    {"executed": len(results), "results": results, "actions_used": _state["actions"]}
                ),
            }
        ]
        if observe_after and not _state["done"]:
            out.extend(tool_observe())
        return out

    ok, msg = _exec_single_action(args)
    if not _state["done"]:
        time.sleep(0.25)
    out = [
        {
            "type": "text",
            "text": json.dumps({"result": msg, "ok": ok, "actions_used": _state["actions"]}),
        }
    ]
    if observe_after and not _state["done"]:
        out.extend(tool_observe())
    return out



def tool_shell(args: dict) -> list[dict]:
    """Run one bash script INSIDE the test VM (guest), with a timeout."""
    script = str(args.get("script") or "").strip()
    if not script:
        return [{"type": "text", "text": "shell needs a script"}]
    _state["actions"] += 1
    try:
        res = _post(
            "/action",
            {"action": {"type": "run_bash", "script": script, "timeout_ms": int(args.get("timeout_ms") or 120000)}},
            timeout=180.0,
        )
    except urllib.error.HTTPError as exc:
        return [{"type": "text", "text": f"shell failed HTTP {exc.code}: {exc.read()[:400].decode(errors='replace')}"}]
    except Exception as exc:  # noqa: BLE001
        return [{"type": "text", "text": f"shell failed: {exc}"}]
    return [
        {
            "type": "text",
            "text": json.dumps(
                {"ok": bool(res.get("success")), "output": (res.get("message") or "")[:6000]}
            ),
        }
    ]


TOOLS = [
    {
        "name": "shell",
        "description": "Run a bash script INSIDE the test VM (guest desktop). Use it for anything command-line: write files, run python, libreoffice headless. Returns stdout/stderr.",
        "inputSchema": {
            "type": "object",
            "properties": {"script": {"type": "string"}, "timeout_ms": {"type": "integer"}},
            "required": ["script"],
        },
    },
    {
        "name": "observe",
        "description": "Look at the VM desktop now. Returns the current screenshot and foreground app.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "act",
        "description": "Perform ONE GUI action (via kind) OR a sequential batch (via actions: [...], up to 15 steps). Set observe_after: true to return the final screenshot in the same call. kinds: tap, double_tap, right_click (x,y), type (text, optional x,y, clear_first), key (key), hotkey (keys), scroll (direction, amount, optional x,y), drag (x,y, to), wait (ms), done.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string"},
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "text": {"type": "string"},
                "key": {"type": "string"},
                "keys": {"type": "array", "items": {"type": "string"}},
                "direction": {"type": "string"},
                "amount": {"type": "integer"},
                "to": {"type": "array", "items": {"type": "integer"}},
                "ms": {"type": "integer"},
                "clear_first": {"type": "boolean"},
                "actions": {
                    "type": "array",
                    "description": "Sequential list of action objects (each with kind and its params, max 15).",
                    "items": {"type": "object"},
                },
                "delay_ms": {"type": "integer"},
                "observe_after": {"type": "boolean"},
            },
        },
    },
]


BATCH_ONLY_PROPS = ("actions", "delay_ms", "observe_after")


def _single_action_schema(tool: dict) -> dict:
    props = {k: v for k, v in tool["inputSchema"]["properties"].items() if k not in BATCH_ONLY_PROPS}
    return {
        "name": "act",
        "description": "Perform ONE GUI action on the VM desktop. kinds: tap, double_tap, right_click (x,y), type (text, optional x,y, clear_first), key (key), hotkey (keys), scroll (direction, amount, optional x,y), drag (x,y, to), wait (ms), done. Call observe to see the result.",
        "inputSchema": {"type": "object", "properties": props},
    }


def send(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        mid = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}

        if method == "initialize":
            send(
                {
                    "jsonrpc": "2.0",
                    "id": mid,
                    "result": {
                        "protocolVersion": params.get("protocolVersion", "2025-06-18"),
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "osomni-gui", "version": "0.1.0"},
                    },
                }
            )
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            tools = [x for x in TOOLS if x["name"] != "shell" or ENABLE_SHELL]
            if not ENABLE_BATCH:
                tools = [_single_action_schema(x) if x["name"] == "act" else x for x in tools]
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": tools}})
        elif method == "tools/call":
            name = params.get("name")
            args = params.get("arguments") or {}
            try:
                if name in ("observe", "osomni_observe"):
                    content = tool_observe()
                elif name in ("act", "osomni_act"):
                    content = tool_act(args)
                elif name in ("shell", "osomni_shell"):
                    content = tool_shell(args) if ENABLE_SHELL else [{"type": "text", "text": "shell is disabled in this arm"}]
                else:
                    content = [{"type": "text", "text": f"unknown tool {name}"}]
                send({"jsonrpc": "2.0", "id": mid, "result": {"content": content}})
            except Exception as exc:  # noqa: BLE001
                send(
                    {
                        "jsonrpc": "2.0",
                        "id": mid,
                        "result": {"content": [{"type": "text", "text": f"error: {exc}"}], "isError": True},
                    }
                )
        elif mid is not None:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "not found"}})


if __name__ == "__main__":
    main()
