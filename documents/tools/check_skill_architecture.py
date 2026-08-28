from __future__ import annotations

import ast
import json
import math
import re
import sys
from pathlib import Path


DOCUMENTS_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = DOCUMENTS_ROOT.parent

EXPECTED = {
    "feature-assurance-review",
    "feature-design",
    "feature-planning",
    "impl-go-server-postgres",
    "impl-project-verification",
    "impl-react-admin-ui",
    "implementation-assurance-review",
    "implementation-orchestrator",
    "implementation-skill-builder",
    "initial-design",
    "metacognition",
    "planning-orchestrator",
    "requirements-structuring",
    "shadcn",
    "task-breakdown",
    "technical-discovery",
}

REMOVED = {
    "design-review",
    "implementation-conformance-review",
    "implementation-preflight-review",
    "implementation-readiness-review",
    "topic2html-orchestrator",
}

EVAL_WORKSPACE = DOCUMENTS_ROOT / ".ai/skill-eval-workspace"
ITERATION_ENTRY_PATTERN = re.compile(r"^iteration-(.+)$")
ITERATION_PATTERN = re.compile(r"^iteration-([1-9]\d*)$")
EVAL_ENTRY_PATTERN = re.compile(r"^eval-(.+)$")
EVAL_PATTERN = re.compile(r"^eval-([1-9]\d*)-(.+)$")
RUN_PATTERN = re.compile(r"^run-([1-9]\d*)$")
EVAL_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def iteration_candidates(workspace: Path) -> tuple[list[str], list[tuple[int, str, Path]]]:
    findings: list[str] = []
    candidates: list[tuple[int, str, Path]] = []
    for path in workspace.iterdir() if workspace.is_dir() else ():
        entry_match = ITERATION_ENTRY_PATTERN.fullmatch(path.name)
        if entry_match is None:
            continue
        match = ITERATION_PATTERN.fullmatch(path.name)
        if match is None:
            findings.append(f"{path}: iteration ID must be canonical [1-9]\\d*")
            continue
        candidates.append((int(match.group(1)), path.name, path))
    return findings, candidates


def latest_iteration(workspace: Path) -> Path | None:
    _, candidates = iteration_candidates(workspace)
    return max(candidates, key=lambda item: (item[0], item[1]))[2] if candidates else None


def canonical_rate(value: object) -> str | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(numeric) or not 0.0 <= numeric <= 1.0:
        return None
    if numeric == 0.0:
        return "0.0"
    if numeric == 1.0:
        return "1.0"
    return repr(numeric)


def check_executed_eval(workspace: Path) -> list[str]:
    findings: list[str] = []
    iteration_findings, _ = iteration_candidates(workspace)
    if iteration_findings:
        return iteration_findings
    iteration = latest_iteration(workspace)
    if iteration is None:
        return [f"{workspace}: no executed eval iteration found"]

    eval_entries = sorted(iteration.glob("eval-*"))
    if not eval_entries:
        return [f"{iteration}: no eval directory found"]

    pass_rates: list[float] = []
    run_entries: list[Path] = []
    seen_grading: dict[bytes, Path] = {}
    seen_outputs: dict[bytes, Path] = {}
    inventory_path = iteration / "eval_inventory.json"
    inventory_values: list[tuple[int, str]] | None = None
    try:
        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        if not isinstance(inventory, dict) or inventory.get("schema_version") != 1:
            raise ValueError("unsupported eval inventory schema")
        evaluations = inventory.get("evaluations")
        if not isinstance(evaluations, list) or not evaluations:
            raise ValueError("evaluations must be a non-empty list")
        inventory_values = []
        for item in evaluations:
            if (
                not isinstance(item, dict)
                or set(item) != {"eval_id", "eval_name"}
                or not isinstance(item.get("eval_id"), int)
                or isinstance(item.get("eval_id"), bool)
                or item["eval_id"] < 1
                or not isinstance(item.get("eval_name"), str)
                or EVAL_NAME_PATTERN.fullmatch(item["eval_name"]) is None
            ):
                raise ValueError("evaluations must contain valid eval_id/eval_name entries")
            inventory_values.append((item["eval_id"], item["eval_name"]))
        if (
            len(set(inventory_values)) != len(inventory_values)
            or len({eval_id for eval_id, _ in inventory_values}) != len(inventory_values)
            or len({eval_name for _, eval_name in inventory_values}) != len(inventory_values)
        ):
            raise ValueError("evaluations must not contain duplicate entries")
        if inventory_values != sorted(inventory_values):
            raise ValueError("evaluations must be in canonical order")
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        findings.append(f"{inventory_path}: missing or malformed eval inventory: {exc}")

    actual_inventory = []
    for eval_entry in eval_entries:
        eval_match = EVAL_PATTERN.fullmatch(eval_entry.name)
        if eval_entry.is_dir() and eval_match is not None:
            actual_inventory.append((int(eval_match.group(1)), eval_match.group(2)))
    if inventory_values is not None and (
        len(actual_inventory) != len(set(actual_inventory))
        or len({eval_id for eval_id, _ in actual_inventory}) != len(actual_inventory)
        or len({eval_name for _, eval_name in actual_inventory}) != len(actual_inventory)
        or set(inventory_values) != set(actual_inventory)
    ):
        findings.append(f"{inventory_path}: declared evaluations do not exactly match eval directories")

    for eval_entry in eval_entries:
        if not eval_entry.is_dir():
            findings.append(f"{eval_entry}: eval entry is not a directory")
            continue
        eval_match = EVAL_PATTERN.fullmatch(eval_entry.name)
        if eval_match is None:
            if EVAL_ENTRY_PATTERN.fullmatch(eval_entry.name) is not None:
                findings.append(f"{eval_entry}: eval ID must be canonical [1-9]\\d*")
            else:
                findings.append(f"{eval_entry}: eval directory name must include numeric ID and name")
            continue
        metadata_path = eval_entry / "eval_metadata.json"
        metadata_assertions: list[str] | None = None
        try:
            loaded = json.loads(metadata_path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("metadata must be an object")
            eval_id = loaded.get("eval_id")
            if (
                not isinstance(eval_id, int)
                or isinstance(eval_id, bool)
                or eval_id != int(eval_match.group(1))
            ):
                findings.append(f"{metadata_path}: eval_id does not match {eval_entry.name}")
            if loaded.get("eval_name") != eval_match.group(2):
                findings.append(f"{metadata_path}: eval_name does not match {eval_entry.name}")
            assertions = loaded.get("assertions")
            if (
                not isinstance(assertions, list)
                or not assertions
                or not all(isinstance(item, str) and item.strip() for item in assertions)
                or len(set(assertions)) != len(assertions)
            ):
                raise ValueError("assertions must be a non-empty unique string list")
            metadata_assertions = assertions
            expected_runs = loaded.get("expected_runs")
            if (
                not isinstance(expected_runs, list)
                or not expected_runs
                or not all(
                    isinstance(run_id, str) and RUN_PATTERN.fullmatch(run_id)
                    for run_id in expected_runs
                )
                or len(set(expected_runs)) != len(expected_runs)
            ):
                raise ValueError("expected_runs must be a non-empty unique run ID list")
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
            findings.append(f"{metadata_path}: missing or malformed eval metadata: {exc}")
            expected_runs = None

        with_skill = eval_entry / "with_skill"
        run_candidates = sorted(with_skill.glob("run-*")) if with_skill.is_dir() else []
        if not run_candidates:
            findings.append(f"{with_skill}: no with_skill run directory found")
        actual_runs = [run_entry.name for run_entry in run_candidates if run_entry.is_dir()]
        invalid_run_ids = [run_id for run_id in actual_runs if RUN_PATTERN.fullmatch(run_id) is None]
        for run_id in invalid_run_ids:
            findings.append(f"{with_skill / run_id}: invalid eval run ID")
        if isinstance(expected_runs, list):
            expected_set = set(expected_runs)
            actual_set = set(actual_runs)
            if expected_set != actual_set or len(actual_runs) != len(actual_set):
                findings.append(
                    f"{with_skill}: declared expected_runs does not exactly match actual run IDs"
                )
        run_entries.extend(run_candidates)
        for run_entry in run_candidates:
            if not run_entry.is_dir():
                findings.append(f"{run_entry}: eval run entry is not a directory")
                continue
            output_path = run_entry / "outputs/response.md"
            grading_path = run_entry / "grading.json"
            try:
                output_bytes = output_path.read_bytes()
                if not output_bytes.strip():
                    raise ValueError("output is empty")
                previous_output = seen_outputs.get(output_bytes)
                if previous_output is not None:
                    findings.append(f"{output_path}: duplicate output of {previous_output}")
                else:
                    seen_outputs[output_bytes] = output_path
            except (OSError, ValueError) as exc:
                findings.append(f"{output_path}: missing or malformed executed eval output: {exc}")
            try:
                grading_bytes = grading_path.read_bytes()
                previous_grading = seen_grading.get(grading_bytes)
                if previous_grading is not None:
                    findings.append(f"{grading_path}: duplicate grading of {previous_grading}")
                else:
                    seen_grading[grading_bytes] = grading_path
                grading = json.loads(grading_bytes)
                if not isinstance(grading, dict):
                    raise ValueError("grading must be an object")
                expectations = grading.get("expectations")
                summary = grading.get("summary")
                if (
                    not isinstance(expectations, list)
                    or not expectations
                    or not all(
                        isinstance(item, dict)
                        and isinstance(item.get("text"), str)
                        and item["text"].strip()
                        and isinstance(item.get("passed"), bool)
                        for item in expectations
                    )
                ):
                    raise ValueError("expectations must contain non-empty text entries")
                texts = [item["text"] for item in expectations]
                if len(set(texts)) != len(texts):
                    raise ValueError("expectations must not contain duplicate text")
                if metadata_assertions is None or texts != metadata_assertions:
                    findings.append(
                        f"{grading_path}: grading expectations do not exactly match eval metadata assertions"
                    )
                derived_total = len(expectations)
                derived_passed = sum(item["passed"] is True for item in expectations)
                derived_failed = derived_total - derived_passed
                derived_pass_rate = derived_passed / derived_total
                if derived_failed:
                    findings.append(f"{grading_path}: executed eval is not fully passing")
                if not isinstance(summary, dict):
                    raise ValueError("summary must be an object")
                passed = summary.get("passed")
                failed = summary.get("failed")
                total = summary.get("total")
                pass_rate = summary.get("pass_rate")
                if (
                    not all(
                        isinstance(value, int) and not isinstance(value, bool)
                        for value in (passed, failed, total)
                    )
                    or (passed, failed, total) != (derived_passed, derived_failed, derived_total)
                    or canonical_rate(pass_rate) != canonical_rate(derived_pass_rate)
                ):
                    raise ValueError("summary does not match derived expectation results")
                pass_rates.append(derived_pass_rate)
            except (OSError, UnicodeError, json.JSONDecodeError, AttributeError, TypeError, ValueError) as exc:
                findings.append(f"{grading_path}: missing or malformed executed eval evidence: {exc}")

    summary_path = workspace / "summary.json"
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        if summary.get("schema_version") != 1:
            raise ValueError("unsupported summary schema_version")
        iterations = summary.get("iterations")
        if not isinstance(iterations, list):
            raise ValueError("iterations must be a list")
        matching = [item for item in iterations if isinstance(item, dict) and item.get("iteration") == iteration.name]
        if len(matching) != 1:
            raise ValueError(f"summary must contain exactly one entry for {iteration.name}")
        configurations = matching[0].get("configurations")
        configuration = configurations.get("with_skill") if isinstance(configurations, dict) else None
        if not isinstance(configuration, dict):
            raise ValueError("latest summary is missing with_skill configuration")
        run_count = configuration.get("run_count")
        mean_pass_rate = configuration.get("mean_pass_rate")
        if (
            not isinstance(run_count, int)
            or isinstance(run_count, bool)
            or not isinstance(mean_pass_rate, (int, float))
            or isinstance(mean_pass_rate, bool)
        ):
            raise ValueError("latest summary has invalid with_skill metrics")
        if not pass_rates:
            raise ValueError("latest grading files have no valid pass rates")
        expected_mean = sum(pass_rates) / len(pass_rates)
        if (
            run_count != len(run_entries)
            or canonical_rate(mean_pass_rate) != canonical_rate(expected_mean)
        ):
            raise ValueError("latest summary run_count or mean_pass_rate does not match grading files")
    except (OSError, UnicodeError, json.JSONDecodeError, AttributeError, TypeError, ValueError) as exc:
        findings.append(f"{summary_path}: missing or malformed latest executed eval summary: {exc}")

    return findings


def artifact_entry(text: str, path: str) -> dict[str, str]:
    lines = text.splitlines()
    header = f"  {path}:"
    try:
        start = lines.index(header) + 1
    except ValueError:
        return {}
    result: dict[str, str] = {}
    for line in lines[start:]:
        if line and not line.startswith("    "):
            break
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            return {}
        key, value = stripped.split(":", 1)
        result[key.strip()] = value.strip()
    return result


def skill_files() -> dict[str, Path]:
    result: dict[str, Path] = {}
    for root in (DOCUMENTS_ROOT / ".agents/skills", REPOSITORY_ROOT / ".agents/skills"):
        for path in root.glob("*/SKILL.md"):
            name = path.parent.name
            if name == "skill-maintainer":
                continue
            result.setdefault(name, path)
    return result


def scalar(text: str, key: str) -> str | None:
    match = re.search(rf"(?m)^{re.escape(key)}:\s*([^#\n]+?)\s*$", text)
    return match.group(1).strip(" \"'") if match else None


def parse_eval_case(path: Path) -> dict[str, object]:
    result: dict[str, object] = {}
    active_list: str | None = None
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        list_item = re.fullmatch(r"\s{2}-\s+(.+)", raw)
        if list_item:
            if active_list is None:
                raise ValueError(f"line {line_number}: list item has no owner")
            value = list_item.group(1).strip().strip("\"'")
            if not value:
                raise ValueError(f"line {line_number}: empty list item")
            cast = result[active_list]
            if not isinstance(cast, list):
                raise ValueError(f"line {line_number}: invalid list owner")
            cast.append(value)
            continue
        pair = re.fullmatch(r"([a-z_]+):(?:\s*(.*))?", raw)
        if pair is None:
            raise ValueError(f"line {line_number}: unsupported YAML syntax")
        key, raw_value = pair.groups()
        if key in result:
            raise ValueError(f"line {line_number}: duplicate key {key}")
        if raw_value:
            result[key] = raw_value.strip().strip("\"'")
            active_list = None
        else:
            result[key] = []
            active_list = key
    return result


def main() -> int:
    findings: list[str] = []
    skills = skill_files()
    actual = set(skills)
    if actual != EXPECTED:
        findings.append(f"skill topology mismatch: missing={sorted(EXPECTED - actual)} extra={sorted(actual - EXPECTED)}")

    for name, path in sorted(skills.items()):
        declared = scalar(path.read_text(encoding="utf-8"), "name")
        if declared != name:
            findings.append(f"{path}: frontmatter name={declared!r}, expected {name!r}")

    active_policy_files = [REPOSITORY_ROOT / "AGENTS.md", DOCUMENTS_ROOT / "AGENTS.md", *skills.values()]
    for path in active_policy_files:
        text = path.read_text(encoding="utf-8")
        for removed in REMOVED:
            if removed in text:
                findings.append(f"{path}: removed skill remains referenced: {removed}")

    eval_targets: set[str] = set()
    eval_ids: dict[str, Path] = {}
    for path in sorted((DOCUMENTS_ROOT / ".ai/skill-tests").glob("*/*.yaml")):
        try:
            case = parse_eval_case(path)
        except (OSError, UnicodeError, ValueError) as exc:
            findings.append(f"{path}: malformed YAML: {exc}")
            continue
        required_keys = {"id", "target_skill", "scenario", "input_summary", "expected", "forbidden", "related_issue"}
        missing = required_keys - set(case)
        if missing:
            findings.append(f"{path}: missing eval fields {sorted(missing)}")
        unknown = set(case) - required_keys
        if unknown:
            findings.append(f"{path}: unknown eval fields {sorted(unknown)}")
        case_id = case.get("id")
        target = case.get("target_skill")
        if not isinstance(case_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", case_id):
            findings.append(f"{path}: invalid eval id {case_id!r}")
        elif case_id in eval_ids:
            findings.append(f"{path}: duplicate eval id also in {eval_ids[case_id]}")
        else:
            eval_ids[case_id] = path
        if not isinstance(target, str) or target not in EXPECTED:
            findings.append(f"{path}: unknown target_skill {target!r}")
        elif target:
            eval_targets.add(target)
        for field in ("scenario", "input_summary", "related_issue"):
            if not isinstance(case.get(field), str) or not case[field].strip():
                findings.append(f"{path}: {field} must be a non-empty string")
        for field in ("expected", "forbidden"):
            value = case.get(field)
            if not isinstance(value, list) or not value or not all(isinstance(item, str) and item.strip() for item in value):
                findings.append(f"{path}: {field} must be a non-empty string list")

    if (REPOSITORY_ROOT / ".agents/skills/shadcn/evals/evals.json").exists():
        eval_targets.add("shadcn")

    findings.extend(check_executed_eval(EVAL_WORKSPACE))
    missing_evals = EXPECTED - eval_targets
    if missing_evals:
        findings.append(f"skills without regression evaluation: {sorted(missing_evals)}")

    required = {
        DOCUMENTS_ROOT / ".agents/skill-references/workflow-contract.md",
        DOCUMENTS_ROOT / ".agents/skill-references/artifact-contract.md",
        DOCUMENTS_ROOT / ".agents/skill-references/skill-directory-contract.md",
        DOCUMENTS_ROOT / ".ai/workflow/task-manifest.schema.json",
        DOCUMENTS_ROOT / "tools/workflowctl/workflowctl.py",
        DOCUMENTS_ROOT / "tools/workflowctl/project_adapter.py",
        DOCUMENTS_ROOT / "tools/workflowctl/tests/test_workflowctl.py",
    }
    for path in sorted(required):
        if not path.exists():
            findings.append(f"required workflow asset is missing: {path}")

    declarations = {
        DOCUMENTS_ROOT / ".ai/workflow/artifact-map.yaml": "migration configuration",
        DOCUMENTS_ROOT / ".ai/workflow/implementation-skills.yaml": "generated compatibility view",
        DOCUMENTS_ROOT / ".ai/workflow/state.yaml": "legacy observation snapshot",
    }
    for path, declaration in declarations.items():
        first_lines = "\n".join(path.read_text(encoding="utf-8").splitlines()[:5]).lower()
        if declaration not in first_lines:
            findings.append(f"{path}: expected declaration is missing: {declaration}")

    state_text = (DOCUMENTS_ROOT / ".ai/workflow/state.yaml").read_text(encoding="utf-8")
    if not re.search(r"(?m)^implementation_ready_features:\s*\[\]\s*$", state_text):
        findings.append("legacy state must not expose implementation-ready features without current receipts")

    artifact_map_text = (DOCUMENTS_ROOT / ".ai/workflow/artifact-map.yaml").read_text(encoding="utf-8")
    if "features/*/tasks.manifest.json:" not in artifact_map_text or "derived_from: features/*/tasks.manifest.json" not in artifact_map_text:
        findings.append("artifact map must own the Task manifest and derive handoff JSON from it")
    discussion_html = artifact_entry(artifact_map_text, "discussion-views/*/*/index.html")
    discussion_manifest = artifact_entry(artifact_map_text, "discussion-views/*/*/manifest.json")
    if discussion_html != {"owner": "feature-design", "classification": "discussion_view"}:
        findings.append("artifact map discussion HTML ownership/classification is invalid")
    if discussion_manifest != {
        "owner": "feature-design",
        "generated_by": "tools/workflowctl/project_adapter.py",
        "derived_from": "discussion-views/*/*/index.html",
        "classification": "discussion_manifest",
    }:
        findings.append("artifact map discussion manifest ownership/generator/classification is invalid")
    adapter_text = (DOCUMENTS_ROOT / "tools/workflowctl/project_adapter.py").read_text(encoding="utf-8")
    adapter_tree = ast.parse(adapter_text)
    functions = {node.name for node in ast.walk(adapter_tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for contract in ("scan_discussion_views", "register_discussion_view"):
        if contract not in functions:
            findings.append(f"project adapter must enforce discussion view contract: {contract}")
    owner_values = {
        node.value.value
        for node in adapter_tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "DISCUSSION_OWNER_SKILL" for target in node.targets)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    }
    if owner_values != {discussion_html.get("owner")} or discussion_manifest.get("owner") not in owner_values:
        findings.append("discussion owner differs between artifact map and project adapter")
    for command in ("register-discussion-view", "check-discussion-views"):
        if command not in adapter_text:
            findings.append(f"project adapter CLI is missing discussion command: {command}")

    if findings:
        for finding in findings:
            print(f"ERROR: {finding}")
        return 1
    print(f"OK: {len(skills)} active skills, {len(eval_ids)} validated catalog entries, latest executed eval passing")
    return 0


if __name__ == "__main__":
    sys.exit(main())
