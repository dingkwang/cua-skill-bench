#!/usr/bin/env python3
"""Tiny QMP client: qmp.py SOCK hmp "savevm baseline" | qmp.py SOCK shot out.png | qmp.py SOCK raw CMD"""
import json
import socket
import sys
import tempfile
import os


def qmp(sock_path: str, cmd: str, args: dict | None = None, timeout: float = 900) -> dict:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    s.connect(sock_path)
    f = s.makefile("rw")
    f.readline()
    f.write(json.dumps({"execute": "qmp_capabilities"}) + "\n"); f.flush(); f.readline()
    msg = {"execute": cmd}
    if args:
        msg["arguments"] = args
    f.write(json.dumps(msg) + "\n"); f.flush()
    while True:
        line = json.loads(f.readline())
        if "return" in line or "error" in line:
            s.close()
            return line


def main() -> int:
    sock, op = sys.argv[1], sys.argv[2]
    if op == "hmp":
        r = qmp(sock, "human-monitor-command", {"command-line": sys.argv[3]})
        out = r.get("return", r)
        print(out if isinstance(out, str) else json.dumps(out))
        return 1 if "error" in r or (isinstance(out, str) and "rror" in out) else 0
    if op == "shot":
        ppm = tempfile.mktemp(suffix=".ppm")
        r = qmp(sock, "screendump", {"filename": ppm})
        if "error" in r:
            print(r); return 1
        from PIL import Image
        Image.open(ppm).save(sys.argv[3]); os.unlink(ppm)
        return 0
    print(json.dumps(qmp(sock, op)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
