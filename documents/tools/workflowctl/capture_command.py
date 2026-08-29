#!/usr/bin/env python3
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import stat
import time
import tempfile
from datetime import datetime, timezone
from pathlib import Path


SHA256 = re.compile(r"sha256:[0-9a-f]{64}")


def digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", action="append", default=[], type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--root", default=Path.cwd(), type=Path)
    parser.add_argument("--profile", choices=["verification", "checkpoint-verification"], default="verification")
    parser.add_argument("--subject-id")
    parser.add_argument("--feature-id")
    parser.add_argument("--checkpoint-revision")
    parser.add_argument("--canonical-digest")
    parser.add_argument("--handoff-digest")
    parser.add_argument("--implementation-event-id")
    parser.add_argument("--revision")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    root = args.root.resolve()
    output = args.output.resolve()
    temporary_root = Path(tempfile.gettempdir()).resolve()
    if output == root or root in output.parents or (output != temporary_root and temporary_root not in output.parents):
        print("raw evidence output must be outside the repository under the OS temporary root", file=sys.stderr)
        return 2
    parent = output.parent
    while parent != temporary_root:
        try:
            if stat.S_ISLNK(parent.lstat().st_mode):
                print("raw evidence output may not use symlinked directories", file=sys.stderr)
                return 2
        except OSError:
            break
        parent = parent.parent
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("command is required after --")
    started = datetime.now(timezone.utc)
    monotonic = time.monotonic()
    completed = subprocess.run(command, capture_output=True, check=False, cwd=root)
    ended = datetime.now(timezone.utc)
    version = subprocess.run([command[0], "--version"], capture_output=True, check=False, timeout=10, cwd=root)
    if version.returncode != 0:
        fallback_version = subprocess.run([command[0], "version"], capture_output=True, check=False, timeout=10, cwd=root)
        if fallback_version.returncode == 0:
            version = fallback_version
    revision = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, check=False, cwd=root)
    status = subprocess.run(["git", "status", "--porcelain=v1"], capture_output=True, check=False, cwd=root)
    status_lines = status.stdout.decode(errors="replace").splitlines() if status.returncode == 0 else []
    observed_revision = revision.stdout.decode(errors="replace").strip() if revision.returncode == 0 else "unavailable"
    binding = None
    if args.profile == "checkpoint-verification":
        required_binding = {
            "subject_id": args.subject_id,
            "feature_id": args.feature_id,
            "checkpoint_revision": args.checkpoint_revision,
            "canonical_digest": args.canonical_digest,
            "handoff_digest": args.handoff_digest,
        }
        if any(not isinstance(value, str) or not value.strip() for value in required_binding.values()):
            parser.error("checkpoint-verification requires subject/feature/checkpoint/canonical/handoff binding")
        if not SHA256.fullmatch(args.canonical_digest) or not SHA256.fullmatch(args.handoff_digest):
            parser.error("checkpoint binding digests must be sha256:<64 lowercase hex>")
        if args.checkpoint_revision != observed_revision:
            print("checkpoint binding revision does not match current repository HEAD", file=sys.stderr)
            return 2
        binding = {"canonical_digest": args.canonical_digest, "checkpoint_revision": args.checkpoint_revision, "feature_id": args.feature_id, "handoff_digest": args.handoff_digest, "profile": args.profile, "subject_id": args.subject_id}
    elif args.implementation_event_id is not None or args.revision is not None:
        if (
            not isinstance(args.implementation_event_id, str)
            or not args.implementation_event_id.strip()
            or not isinstance(args.revision, str)
            or not args.revision.strip()
        ):
            parser.error("verification binding requires implementation-event-id and revision")
        if args.revision != observed_revision:
            print("verification binding revision does not match current repository HEAD", file=sys.stderr)
            return 2
        binding = {
            "implementation_event_id": args.implementation_event_id,
            "profile": "verification",
            "revision": args.revision,
        }
    evidence = {
        "argv": command,
        "cwd": root.as_posix(),
        "duration_ms": round((time.monotonic() - monotonic) * 1000),
        "ended_at": ended.isoformat(),
        "environment": {
            "cwd": str(root),
            "repository": root.as_posix(),
            "session_id": os.environ.get("CODEX_SESSION_ID", ""),
            "execution_identity": {
                "effective_uid": os.geteuid() if hasattr(os, "geteuid") else None,
                "uid": os.getuid() if hasattr(os, "getuid") else None,
                "user": getpass.getuser(),
            },
            "git_dirty": bool(status_lines),
            "git_revision": observed_revision,
            "git_status_sha256": "sha256:" + hashlib.sha256(status.stdout).hexdigest(),
            "git_untracked": any(line.startswith("??") for line in status_lines),
            "root_relative_cwd": ".",
            "platform": platform.platform(),
            "python": platform.python_version(),
            "tool_version": (version.stdout or version.stderr).decode(errors="replace").splitlines()[0] if (version.stdout or version.stderr) else "unavailable",
        },
        "exit_code": completed.returncode,
        "input_digests": {str(path): digest(path) for path in sorted(args.input)},
        "repository": root.as_posix(),
        "revision": observed_revision,
        "schema_version": 1,
        "session_id": os.environ.get("CODEX_SESSION_ID", ""),
        "started_at": started.isoformat(),
        "stderr_sha256": "sha256:" + hashlib.sha256(completed.stderr).hexdigest(),
        "stdout_sha256": "sha256:" + hashlib.sha256(completed.stdout).hexdigest(),
    }
    if binding is not None:
        evidence["binding"] = binding
    projection = {key: value for key, value in evidence.items() if key not in {"duration_ms", "ended_at", "started_at"}}
    projection["environment"] = {key: value for key, value in projection["environment"].items() if key != "cwd"}
    root = args.root.resolve()
    projection["input_digests"] = {
        str(Path(path).resolve().relative_to(root)): value
        for path, value in evidence["input_digests"].items()
    }
    evidence["comparison_excludes"] = ["duration_ms", "started_at", "ended_at", "environment.cwd", "absolute input root"]
    evidence["comparison_projection_sha256"] = "sha256:" + hashlib.sha256(json.dumps(projection, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    except FileExistsError:
        print(f"evidence already exists: {args.output}", file=sys.stderr)
        return 2
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
