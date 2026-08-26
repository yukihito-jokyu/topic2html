#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path


def stable(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def build(workspace: Path) -> dict[str, object]:
    iterations: list[dict[str, object]] = []
    for iteration in sorted(workspace.glob("iteration-*")):
        configurations: dict[str, list[float]] = {}
        for grading_path in sorted(iteration.glob("eval-*/**/run-*/grading.json")):
            configuration = grading_path.parents[1].name
            grading = json.loads(grading_path.read_text(encoding="utf-8"))
            rate = grading.get("summary", {}).get("pass_rate")
            if not isinstance(rate, (int, float)):
                raise ValueError(f"missing pass_rate: {grading_path}")
            configurations.setdefault(configuration, []).append(float(rate))
        config_summary = {
            name: {"mean_pass_rate": sum(rates) / len(rates), "run_count": len(rates)}
            for name, rates in sorted(configurations.items())
        }
        comparison = None
        baseline_name = "old_skill" if "old_skill" in config_summary else "without_skill" if "without_skill" in config_summary else None
        if baseline_name and "with_skill" in config_summary:
            comparison = {
                "baseline": baseline_name,
                "pass_rate_delta": round(config_summary["with_skill"]["mean_pass_rate"] - config_summary[baseline_name]["mean_pass_rate"], 4),
            }
        iterations.append({"comparison": comparison, "configurations": config_summary, "iteration": iteration.name})
    return {"iterations": iterations, "schema_version": 1}


def write_if_changed(path: Path, rendered: str) -> None:
    if path.is_file() and path.read_text(encoding="utf-8") == rendered:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as temporary:
            temporary.write(rendered)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_name, path)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = args.workspace / "summary.json"
    rendered = stable(build(args.workspace))
    if args.check:
        if not output.is_file() or output.read_text(encoding="utf-8") != rendered:
            print(f"STALE: {output}")
            return 1
        print("OK: skill eval summary is current")
        return 0
    write_if_changed(output, rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
