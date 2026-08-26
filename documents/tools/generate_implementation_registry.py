from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path


DOCUMENTS_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = DOCUMENTS_ROOT.parent
OUTPUT = DOCUMENTS_ROOT / ".ai/workflow/implementation-skills.yaml"


def quoted(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def render() -> str:
    entries: list[dict[str, object]] = []
    for path in sorted((REPOSITORY_ROOT / ".agents/skills").glob("impl-*/capability.json")):
        value = json.loads(path.read_text(encoding="utf-8"))
        name = value.get("name")
        if name != path.parent.name:
            raise ValueError(f"{path}: name must match directory")
        if value.get("status") not in {"active", "deprecated"}:
            raise ValueError(f"{path}: invalid status")
        capabilities = value.get("capabilities")
        evidence = value.get("evidence")
        if not isinstance(capabilities, list) or not capabilities or len(capabilities) != len(set(capabilities)):
            raise ValueError(f"{path}: capabilities must be a non-empty unique list")
        if not isinstance(evidence, list) or not evidence:
            raise ValueError(f"{path}: evidence must be a non-empty list")
        for relative in evidence:
            if not isinstance(relative, str) or not (REPOSITORY_ROOT / relative).exists():
                raise ValueError(f"{path}: missing evidence {relative!r}")
        entries.append(value)

    capability_owners: dict[str, str] = {}
    for entry in entries:
        for capability in entry["capabilities"]:  # type: ignore[index]
            if capability in capability_owners:
                raise ValueError(f"duplicate capability {capability!r}: {capability_owners[capability]} and {entry['name']}")
            capability_owners[capability] = str(entry["name"])

    lines = ["# GENERATED COMPATIBILITY VIEW. DO NOT EDIT.", "version: 2", "skills:"]
    for entry in entries:
        name = str(entry["name"])
        lines.extend([f"  - name: {name}", f"    path: ../.agents/skills/{name}/SKILL.md", "    capabilities:"])
        lines.extend(f"      - {quoted(str(value))}" for value in entry["capabilities"])  # type: ignore[index]
        lines.append("    evidence:")
        lines.extend(f"      - {quoted(str(value))}" for value in entry["evidence"])  # type: ignore[index]
        lines.append("    evidence_digests:")
        for value in entry["evidence"]:  # type: ignore[index]
            relative = str(value)
            evidence_digest = "sha256:" + hashlib.sha256((REPOSITORY_ROOT / relative).read_bytes()).hexdigest()
            lines.append(f"      {quoted(relative)}: {quoted(evidence_digest)}")
        lines.append(f"    status: {entry['status']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        expected = render()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"implementation-registry: {exc}", file=sys.stderr)
        return 2
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != expected:
            print(f"implementation-registry: stale generated view: {OUTPUT}", file=sys.stderr)
            return 1
        print("OK: implementation skill registry is current")
        return 0
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{OUTPUT.name}.", dir=OUTPUT.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as temporary:
            temporary.write(expected)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_name, OUTPUT)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)
    print(f"generated: {OUTPUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
