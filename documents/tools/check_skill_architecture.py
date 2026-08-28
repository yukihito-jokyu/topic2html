from __future__ import annotations

import ast
import json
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

    executed_eval = DOCUMENTS_ROOT / ".ai/skill-eval-workspace/iteration-2/eval-1-retry-completion-chain/with_skill/run-1/grading.json"
    try:
        grading = json.loads(executed_eval.read_text(encoding="utf-8"))
        expectations = grading.get("expectations")
        if not isinstance(expectations, list) or not expectations or not all(isinstance(item, dict) and item.get("passed") is True for item in expectations):
            findings.append(f"{executed_eval}: executed eval is not fully passing")
    except (OSError, json.JSONDecodeError, AttributeError) as exc:
        findings.append(f"{executed_eval}: missing or malformed executed eval evidence: {exc}")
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
    print(f"OK: {len(skills)} active skills, {len(eval_ids)} validated catalog entries, 1 executed eval passing")
    return 0


if __name__ == "__main__":
    sys.exit(main())
