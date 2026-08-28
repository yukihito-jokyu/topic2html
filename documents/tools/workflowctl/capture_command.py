#!/usr/bin/env python3
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", action="append", default=[], type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--root", default=Path.cwd(), type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("command is required after --")
    started = datetime.now(timezone.utc)
    monotonic = time.monotonic()
    completed = subprocess.run(command, capture_output=True, check=False)
    ended = datetime.now(timezone.utc)
    version = subprocess.run([command[0], "--version"], capture_output=True, check=False, timeout=10)
    if version.returncode != 0:
        fallback_version = subprocess.run([command[0], "version"], capture_output=True, check=False, timeout=10)
        if fallback_version.returncode == 0:
            version = fallback_version
    revision = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, check=False)
    status = subprocess.run(["git", "status", "--porcelain=v1"], capture_output=True, check=False)
    status_lines = status.stdout.decode(errors="replace").splitlines() if status.returncode == 0 else []
    evidence = {
        "argv": command,
        "duration_ms": round((time.monotonic() - monotonic) * 1000),
        "ended_at": ended.isoformat(),
        "environment": {
            "cwd": str(Path.cwd()),
            "execution_identity": {
                "effective_uid": os.geteuid() if hasattr(os, "geteuid") else None,
                "uid": os.getuid() if hasattr(os, "getuid") else None,
                "user": getpass.getuser(),
            },
            "git_dirty": bool(status_lines),
            "git_revision": revision.stdout.decode(errors="replace").strip() if revision.returncode == 0 else "unavailable",
            "git_status_sha256": "sha256:" + hashlib.sha256(status.stdout).hexdigest(),
            "git_untracked": any(line.startswith("??") for line in status_lines),
            "root_relative_cwd": Path.cwd().resolve().relative_to(args.root.resolve()).as_posix() or ".",
            "platform": platform.platform(),
            "python": platform.python_version(),
            "tool_version": (version.stdout or version.stderr).decode(errors="replace").splitlines()[0] if (version.stdout or version.stderr) else "unavailable",
        },
        "exit_code": completed.returncode,
        "input_digests": {str(path): digest(path) for path in sorted(args.input)},
        "schema_version": 1,
        "started_at": started.isoformat(),
        "stderr_sha256": "sha256:" + hashlib.sha256(completed.stderr).hexdigest(),
        "stdout_sha256": "sha256:" + hashlib.sha256(completed.stdout).hexdigest(),
    }
    projection = {key: value for key, value in evidence.items() if key not in {"duration_ms", "ended_at", "started_at"}}
    projection["environment"] = {key: value for key, value in projection["environment"].items() if key != "cwd"}
    root = args.root.resolve()
    projection["input_digests"] = {
        str(Path(path).resolve().relative_to(root)): value
        for path, value in evidence["input_digests"].items()
    }
    evidence["comparison_excludes"] = ["duration_ms", "started_at", "ended_at", "environment.cwd", "absolute input root"]
    evidence["comparison_projection_sha256"] = "sha256:" + hashlib.sha256(json.dumps(projection, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with args.output.open("x", encoding="utf-8") as output:
            output.write(json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    except FileExistsError:
        print(f"evidence already exists: {args.output}", file=sys.stderr)
        return 2
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
