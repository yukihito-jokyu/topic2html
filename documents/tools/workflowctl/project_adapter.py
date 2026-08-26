#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import workflowctl as engine


TASK_ID = re.compile(r"TASK-(\d{3})-(\d{2})")
FEATURE_ID = re.compile(r"FEAT-(\d{3})")
ACCEPTANCE_OWNER = re.compile(r"<!--\s*acceptance-owner:\s*(AC-[A-Z0-9-]+)\s*-->")


def documents_root(root: Path) -> Path:
    candidate = root / "documents"
    return candidate if candidate.is_dir() else root


def digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def stable(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def write_if_changed(path: Path, value: object) -> None:
    rendered = stable(value)
    if path.exists() and path.read_text(encoding="utf-8") == rendered:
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


def feature_inventory(root: Path) -> list[dict[str, object]]:
    documents = documents_root(root)
    features: list[dict[str, object]] = []
    for directory in sorted((documents / "features").glob("FEAT-*")):
        if not directory.is_dir():
            continue
        manifest_path = directory / "tasks.manifest.json"
        tasks_path = directory / "tasks.md"
        task_entries: list[dict[str, object]] = []
        acceptance_markers = ACCEPTANCE_OWNER.findall(tasks_path.read_text(encoding="utf-8")) if tasks_path.is_file() else []
        manifest_error: str | None = None
        if manifest_path.is_file():
            try:
                manifest = engine.load_json(manifest_path)
                if set(manifest) != {"feature_id", "schema_version", "tasks"} or manifest.get("schema_version") != 1 or manifest.get("feature_id") != directory.name or not isinstance(manifest.get("tasks"), list):
                    raise engine.PrototypeError("task manifest header is invalid")
                for task in manifest["tasks"]:
                    if not isinstance(task, dict) or set(task) != {"acceptance_ids", "dependencies", "external_dependencies", "id", "logical_area", "title"}:
                        raise engine.PrototypeError("task manifest entry must be an object")
                    task_entries.append(task)
            except engine.PrototypeError as exc:
                manifest_error = str(exc)
        source_paths = [
            path
            for path in sorted(directory.rglob("*"))
            if path.is_file()
            and path.name not in {"implementation-handoff.yaml", "implementation-handoff.json"}
            and not path.name.endswith(".lock")
        ]
        features.append(
            {
                "feature_id": directory.name,
                "acceptance_markers": acceptance_markers,
                "manifest_error": manifest_error,
                "source_digests": {path.relative_to(root).as_posix(): digest(path) for path in source_paths},
                "tasks": task_entries,
            }
        )
    return features


def current_receipts(root: Path, feature_id: str) -> list[Path]:
    receipt_root = documents_root(root) / ".ai/workflow/receipts" / feature_id
    return sorted(path for path in receipt_root.rglob("*.json") if path.is_file()) if receipt_root.is_dir() else []


def event_feature(event: dict[str, object]) -> str:
    return engine._feature_for_subject(str(event["subject_id"]))


def receipt_path(root: Path, event: dict[str, object], staging: bool = False) -> Path:
    feature_id = event_feature(event)
    receipt_root = documents_root(root) / ".ai/workflow/receipts" / feature_id
    if staging:
        return receipt_root / ".staging" / f"{event['id']}.json"
    return receipt_root / str(event["type"]) / f"{event['id']}.json"


def canonical_scope(root: Path, feature_id: str) -> set[str]:
    documents = documents_root(root)
    paths: set[str] = set()
    for pattern in ("requirements/*.md", "planning/*.md", "design/*.md", "design/decisions/*.md"):
        paths.update(path.relative_to(root).as_posix() for path in documents.glob(pattern) if path.is_file())
    feature_root = documents / "features" / feature_id
    for path in feature_root.rglob("*"):
        if not path.is_file() or path.name.endswith(".lock"):
            continue
        if path.name in {"tasks.md", "tasks.manifest.json", "implementation-handoff.json", "implementation-handoff.yaml", "design-review.md", "implementation-readiness-review.md"}:
            continue
        if "assurance" in path.parts or "implementation-assurance" in path.parts:
            continue
        paths.add(path.relative_to(root).as_posix())
    return paths


def referenced_receipt(root: Path, ledger: dict[str, dict[str, object]], event: dict[str, object], field: str) -> str:
    upstream = ledger.get(str(event.get(field)))
    if upstream is None:
        raise engine.PrototypeError(f"missing referenced event: {field}")
    path = receipt_path(root, upstream)
    if not path.is_file():
        raise engine.PrototypeError(f"missing upstream receipt: {path.relative_to(root)}")
    return path.relative_to(root).as_posix()


def project_scope(root: Path, ledger: dict[str, dict[str, object]], event: dict[str, object]) -> set[str]:
    feature_id = event_feature(event)
    event_type = str(event["type"])
    documents = documents_root(root)
    discovery_files = {
        path.relative_to(root).as_posix()
        for path in (documents / "technical-discovery").rglob("*")
        if path.is_file() and not path.name.endswith(".lock")
    } if (documents / "technical-discovery").is_dir() else set()
    if event_type == "technical-discovery":
        if event["outcome"] == "not_required":
            paths = {
                path.relative_to(root).as_posix()
                for pattern in ("requirements/*.md", "planning/*.md", "design/*.md", f"features/{feature_id}/requirements.md")
                for path in documents.glob(pattern)
                if path.is_file()
            }
            if not paths:
                raise engine.PrototypeError("technical discovery not_required requires planning input scope")
            return paths
        if not discovery_files:
            raise engine.PrototypeError("technical discovery pass requires conclusion and evidence artifacts")
        return discovery_files
    scope = canonical_scope(root, feature_id) | discovery_files
    if event_type == "feature-assurance-provenance":
        discovery = ledger[str(ledger[str(event["design_event_id"])]["discovery_event_id"])]
        scope.add(receipt_path(root, discovery).relative_to(root).as_posix())
        return scope
    if event_type == "feature-assurance-implementability":
        scope.add(referenced_receipt(root, ledger, event, "provenance_event_id"))
        return scope
    if event_type == "human-approval":
        scope.add(referenced_receipt(root, ledger, event, "provenance_event_id"))
        scope.add(referenced_receipt(root, ledger, event, "implementability_event_id"))
        return scope
    implementation = None
    if event_type == "preflight":
        approval = ledger.get(str(event.get("approval_event_id")))
    else:
        implementation = event if event_type == "implementation" else ledger.get(str(event.get("implementation_event_id")))
        if implementation is None:
            raise engine.PrototypeError("task event cannot resolve implementation")
        preflight = ledger.get(str(implementation.get("preflight_event_id")))
        approval = ledger.get(str(preflight.get("approval_event_id"))) if preflight else None
    if approval is None:
        raise engine.PrototypeError("task event cannot resolve approval")
    scope.add(receipt_path(root, approval).relative_to(root).as_posix())
    task_id = str(event["subject_id"])
    tasks_path = documents / "features" / feature_id / "tasks.md"
    task_manifest_path = documents / "features" / feature_id / "tasks.manifest.json"
    handoff_path = documents / "features" / feature_id / "implementation-handoff.json"
    scope.update({tasks_path.relative_to(root).as_posix(), task_manifest_path.relative_to(root).as_posix(), handoff_path.relative_to(root).as_posix()})
    if event_type == "preflight":
        return scope
    if implementation is None:
        raise engine.PrototypeError("task event cannot resolve implementation")
    scope.add(receipt_path(root, ledger[str(implementation["preflight_event_id"])]).relative_to(root).as_posix())
    scope.update(str(path) for path in implementation.get("changed_paths", []))
    if event_type == "verification":
        scope.update(str(item["path"]) for item in event.get("evidence", []))
        return scope
    if event_type == "conformance":
        scope.add(referenced_receipt(root, ledger, event, "verification_event_id"))
        verification = ledger[str(event["verification_event_id"])]
        scope.update(str(item["path"]) for item in verification.get("evidence", []))
        return scope
    raise engine.PrototypeError(f"unsupported project receipt event: {event_type}")


def prepare_project_receipt(root: Path, ledger_path: Path, event_id: str) -> Path:
    ledger = engine.load_event_ledger(ledger_path)
    event = ledger.get(event_id)
    if event is None or event["type"] not in engine.RECEIPT_TYPES:
        raise engine.PrototypeError(f"event cannot produce project receipt: {event_id}")
    final = receipt_path(root, event)
    staging = receipt_path(root, event, staging=True)
    if final.exists() or staging.exists():
        raise engine.PrototypeError(f"append-only receipt already exists: {event_id}")
    receipt = {
        "assertion": event["assertion"],
        "event_digest": engine.event_digest(event),
        "event_id": event_id,
        "kind": event["type"],
        "result": event["outcome"],
        "schema_version": 3,
        "subject": {"digest": "", "paths": sorted(project_scope(root, ledger, event))},
        "upstream_events": engine.upstream_event_digests(event, ledger),
    }
    if event["type"] == "verification":
        receipt["evidence"] = event.get("evidence", [])
    engine._validate_receipt_shape(root, receipt, ledger)
    engine.exclusive_atomic_write_json(staging, receipt)
    return staging


def bind_project_receipt(root: Path, ledger_path: Path, event_id: str) -> Path:
    ledger = engine.load_event_ledger(ledger_path)
    event = ledger[event_id]
    staging = receipt_path(root, event, staging=True)
    receipt = engine.load_json(staging)
    receipt["subject"]["paths"] = sorted(project_scope(root, ledger, event))
    receipt["event_digest"] = engine.event_digest(event)
    receipt["upstream_events"] = engine.upstream_event_digests(event, ledger)
    engine._validate_receipt_shape(root, receipt, ledger)
    engine.atomic_write_json(staging, receipt)
    return staging


def seal_project_receipt(root: Path, ledger_path: Path, event_id: str) -> Path:
    ledger = engine.load_event_ledger(ledger_path)
    event = ledger[event_id]
    staging = receipt_path(root, event, staging=True)
    final = receipt_path(root, event)
    receipt = engine.load_json(staging)
    receipt["subject"]["paths"] = sorted(project_scope(root, ledger, event))
    receipt["subject"]["digest"] = engine.subject_digest(root, receipt["subject"]["paths"])
    receipt["event_digest"] = engine.event_digest(event)
    receipt["upstream_events"] = engine.upstream_event_digests(event, ledger)
    engine._validate_receipt_shape(root, receipt, ledger)
    engine.exclusive_atomic_write_json(final, receipt)
    staging.unlink()
    return final


def valid_current_receipt(root: Path, ledger: dict[str, dict[str, object]], event_type: str, subject_id: str) -> bool:
    event = engine.current_event(ledger, event_type, subject_id)
    if event is None:
        return False
    path = receipt_path(root, event)
    try:
        receipt = engine.load_json(path)
        if receipt.get("schema_version") != 3:
            return False
        engine._validate_receipt_shape(root, receipt, ledger, event_type)
        expected_paths = sorted(project_scope(root, ledger, event))
        return receipt["subject"]["paths"] == expected_paths and receipt["subject"]["digest"] == engine.subject_digest(root, expected_paths)
    except (engine.PrototypeError, KeyError, TypeError):
        return False


def current_receipt_state(
    root: Path,
    ledger: dict[str, dict[str, object]],
    event_type: str,
    subject_id: str,
) -> tuple[str, str | None, dict[str, object] | None]:
    try:
        event = engine.current_event(ledger, event_type, subject_id)
        if event is None:
            return "missing", None, None
        path = receipt_path(root, event)
        receipt = engine.load_json(path)
        if receipt.get("schema_version") != 3:
            return "unknown", None, event
        identity, outcome = engine._validate_receipt_shape(root, receipt, ledger, event_type)
        expected_paths = sorted(project_scope(root, ledger, event))
        if receipt["subject"]["paths"] != expected_paths or receipt["subject"]["digest"] != engine.subject_digest(root, expected_paths):
            return "stale", identity, event
        return ("current" if outcome in {"pass", "approved", "not_required"} else str(outcome)), identity, event
    except (engine.PrototypeError, KeyError, TypeError):
        return "unknown", None, None


def implementation_observation(root: Path, event: dict[str, object] | None) -> str:
    if event is None:
        return "missing"
    try:
        if event["outcome"] == "rolled_back":
            return "rolled_back"
        if event["outcome"] not in {"completed", "observed"}:
            return str(event["outcome"])
        paths = event.get("changed_paths")
        if not isinstance(paths, list) or not paths or not all(isinstance(path, str) for path in paths):
            return "unknown"
        if not event.get("base_revision") or not event.get("head_revision") or event["base_revision"] == event["head_revision"] or event.get("current_revision") != event["head_revision"]:
            return "unknown"
        return "observed" if all(engine.safe_path(root, path).is_file() for path in paths) else "absent"
    except (engine.PrototypeError, KeyError, TypeError):
        return "unknown"


def derive_task_attempt(
    root: Path,
    ledger: dict[str, dict[str, object]],
    task_id: str,
    approval: dict[str, object] | None,
    planning_identities: set[str],
) -> dict[str, object]:
    preflight, preflight_identity, preflight_event = current_receipt_state(root, ledger, "preflight", task_id)
    try:
        implementation_event = engine.current_event(ledger, "implementation", task_id)
        verification, _, verification_event = current_receipt_state(root, ledger, "verification", task_id)
        conformance, conformance_identity, conformance_event = current_receipt_state(root, ledger, "conformance", task_id)
    except engine.PrototypeError:
        implementation_event = verification_event = conformance_event = None
        verification = conformance = "unknown"
        conformance_identity = None
    preflight_sequence = preflight_event.get("sequence") if preflight_event else None
    implementation_sequence = implementation_event.get("sequence") if implementation_event else None
    start_order_valid = bool(
        preflight_event
        and (
            implementation_event is None
            or (isinstance(preflight_sequence, int) and isinstance(implementation_sequence, int) and implementation_sequence <= preflight_sequence)
        )
    )
    if implementation_event and isinstance(preflight_sequence, int) and isinstance(implementation_sequence, int) and implementation_sequence < preflight_sequence:
        implementation = "absent"
    elif implementation_event and isinstance(preflight_sequence, int) and isinstance(implementation_sequence, int) and implementation_sequence > preflight_sequence:
        implementation = "unknown"
    else:
        implementation = implementation_observation(root, implementation_event)
    current_chain = bool(
        approval
        and preflight_event
        and preflight_event.get("approval_event_id") == approval["id"]
        and implementation_event
        and implementation_event.get("preflight_event_id") == preflight_event["id"]
        and implementation_event.get("sequence") == preflight_event.get("sequence")
        and verification_event
        and verification_event.get("implementation_event_id") == implementation_event["id"]
        and conformance_event
        and conformance_event.get("implementation_event_id") == implementation_event["id"]
        and conformance_event.get("verification_event_id") == verification_event["id"]
    )
    implementer = str(implementation_event.get("identity")) if implementation_event else None
    identities = [identity for identity in (preflight_identity, implementer, conformance_identity) if identity]
    independent = len(identities) == 3 and len(set(identities)) == 3 and not any(identity in planning_identities for identity in identities)
    return {
        "attempt_chain": "current" if current_chain else "missing_or_stale",
        "conformance": conformance,
        "implementation": implementation,
        "preflight": preflight,
        "reviewers_independent": independent,
        "start_order_valid": start_order_valid,
        "verification": verification,
    }
    path = receipt_path(root, event)
    try:
        receipt = engine.load_json(path)
        if receipt.get("schema_version") != 3:
            return "unknown", None, event
        engine._validate_receipt_shape(root, receipt, ledger, event_type)
        expected_paths = sorted(project_scope(root, ledger, event))
        return receipt["subject"]["paths"] == expected_paths and receipt["subject"]["digest"] == engine.subject_digest(root, expected_paths)
    except (engine.PrototypeError, KeyError, TypeError):
        return False


def validate_task_graph(feature_id: str, tasks: list[dict[str, object]]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    ids = [str(task["id"]) for task in tasks]
    if len(ids) != len(set(ids)):
        findings.append({"code": "WF-PROJECT-TASK-DUPLICATE", "message": feature_id, "severity": "blocking"})
        return findings
    graph: dict[str, list[str]] = {}
    prefix = feature_id.replace("FEAT", "TASK") + "-"
    for task in tasks:
        task_id = task.get("id")
        dependencies = task.get("dependencies")
        external = task.get("external_dependencies")
        if not isinstance(task_id, str) or TASK_ID.fullmatch(task_id) is None or not task_id.startswith(prefix):
            findings.append({"code": "WF-PROJECT-TASK-ID-INVALID", "message": str(task_id), "severity": "blocking"})
            continue
        if not isinstance(task.get("title"), str) or not task["title"].strip() or not isinstance(task.get("logical_area"), str) or not task["logical_area"].strip():
            findings.append({"code": "WF-PROJECT-TASK-METADATA-INVALID", "message": task_id, "severity": "blocking"})
        if not isinstance(task.get("acceptance_ids"), list) or not task["acceptance_ids"] or not all(isinstance(item, str) and re.fullmatch(r"AC-TASK-\d{3}-\d{2}(?:-[A-Z0-9]+)?", item) for item in task["acceptance_ids"]):
            findings.append({"code": "WF-PROJECT-TASK-ACCEPTANCE-MISSING", "message": task_id, "severity": "blocking"})
        elif any(not acceptance_id.startswith(f"AC-{task_id}") for acceptance_id in task["acceptance_ids"]):
            findings.append({"code": "WF-PROJECT-ACCEPTANCE-OWNER-MISMATCH", "message": task_id, "severity": "blocking"})
        if not isinstance(dependencies, list) or not all(isinstance(item, str) and TASK_ID.fullmatch(item) for item in dependencies):
            findings.append({"code": "WF-PROJECT-TASK-DEPENDENCY-INVALID", "message": task_id, "severity": "blocking"})
            dependencies = []
        elif len(dependencies) != len(set(dependencies)):
            findings.append({"code": "WF-PROJECT-TASK-DEPENDENCY-DUPLICATE", "message": task_id, "severity": "blocking"})
        if not isinstance(external, list):
            findings.append({"code": "WF-PROJECT-EXTERNAL-DEPENDENCY-INVALID", "message": task_id, "severity": "blocking"})
            external = []
        for dependency in external:
            if not isinstance(dependency, dict) or set(dependency) != {"feature_id", "gate"} or FEATURE_ID.fullmatch(str(dependency.get("feature_id"))) is None or dependency.get("gate") != "implementation-completion":
                findings.append({"code": "WF-PROJECT-EXTERNAL-DEPENDENCY-INVALID", "message": task_id, "severity": "blocking"})
        graph[task_id] = list(dependencies)
    for task_id, dependencies in graph.items():
        for dependency in dependencies:
            if not dependency.startswith(prefix):
                findings.append({"code": "WF-PROJECT-TASK-DEPENDENCY-CROSS-FEATURE", "message": f"{task_id}: {dependency}", "severity": "blocking"})
            elif dependency not in graph:
                findings.append({"code": "WF-PROJECT-TASK-DEPENDENCY-MISSING", "message": f"{task_id}: {dependency}", "severity": "blocking"})
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(task_id: str) -> None:
        if task_id in visiting:
            findings.append({"code": "WF-PROJECT-TASK-CYCLE", "message": task_id, "severity": "blocking"})
            return
        if task_id in visited:
            return
        visiting.add(task_id)
        for dependency in graph.get(task_id, []):
            if dependency in graph:
                visit(dependency)
        visiting.remove(task_id)
        visited.add(task_id)

    for task_id in sorted(graph):
        visit(task_id)
    return findings


def status(root: Path, ledger_path: Path | None = None) -> dict[str, object]:
    documents = documents_root(root)
    required_groups = {
        "requirements": sorted((documents / "requirements").glob("*.md")),
        "planning": sorted((documents / "planning").glob("*.md")),
        "initial_design": sorted((documents / "design").glob("*.md")),
    }
    findings: list[dict[str, str]] = []
    for group, paths in required_groups.items():
        if not paths:
            findings.append({"code": "WF-PROJECT-CANONICAL-MISSING", "message": group, "severity": "blocking"})

    inventory = feature_inventory(root)
    feature_ids = {str(feature["feature_id"]) for feature in inventory}
    acceptance_owners: dict[str, str] = {}
    for feature in inventory:
        markers = [str(marker) for marker in feature.get("acceptance_markers", [])]
        declared = [str(acceptance_id) for task in feature["tasks"] for acceptance_id in task.get("acceptance_ids", [])]
        for acceptance_id in sorted(set(declared) - set(markers)):
            findings.append({"code": "WF-PROJECT-ACCEPTANCE-MARKER-MISSING", "message": f"{feature['feature_id']}: {acceptance_id}", "severity": "blocking"})
        for acceptance_id in sorted(set(markers) - set(declared)):
            findings.append({"code": "WF-PROJECT-ACCEPTANCE-ORPHAN", "message": f"{feature['feature_id']}: {acceptance_id}", "severity": "blocking"})
        if len(markers) != len(set(markers)):
            findings.append({"code": "WF-PROJECT-ACCEPTANCE-MARKER-DUPLICATE", "message": str(feature["feature_id"]), "severity": "blocking"})
        for task in feature["tasks"]:
            for acceptance_id in task.get("acceptance_ids", []):
                previous = acceptance_owners.get(str(acceptance_id))
                if previous is not None:
                    findings.append({"code": "WF-PROJECT-ACCEPTANCE-OWNER-DUPLICATE", "message": f"{acceptance_id}: {previous}, {task['id']}", "severity": "blocking"})
                acceptance_owners[str(acceptance_id)] = str(task["id"])
            for dependency in task.get("external_dependencies", []):
                if isinstance(dependency, dict) and dependency.get("feature_id") not in feature_ids:
                    findings.append({"code": "WF-PROJECT-EXTERNAL-DEPENDENCY-MISSING", "message": f"{task['id']}: {dependency.get('feature_id')}", "severity": "blocking"})

    feature_graph = {
        str(feature["feature_id"]): {
            str(dependency["feature_id"])
            for task in feature["tasks"]
            for dependency in task.get("external_dependencies", [])
            if isinstance(dependency, dict) and dependency.get("feature_id") in feature_ids
        }
        for feature in inventory
    }
    visiting_features: set[str] = set()
    visited_features: set[str] = set()

    def visit_feature(feature_id: str) -> None:
        if feature_id in visiting_features:
            findings.append({"code": "WF-PROJECT-FEATURE-DEPENDENCY-CYCLE", "message": feature_id, "severity": "blocking"})
            return
        if feature_id in visited_features:
            return
        visiting_features.add(feature_id)
        for dependency in feature_graph[feature_id]:
            visit_feature(dependency)
        visiting_features.remove(feature_id)
        visited_features.add(feature_id)

    for feature_id in sorted(feature_graph):
        visit_feature(feature_id)

    feature_states: dict[str, object] = {}
    for feature in inventory:
        feature_id = str(feature["feature_id"])
        receipts = current_receipts(root, feature_id)
        generated_handoff = documents / "features" / feature_id / "implementation-handoff.json"
        if feature.get("manifest_error"):
            findings.append({"code": "WF-PROJECT-TASK-MANIFEST-MALFORMED", "message": f"{feature_id}: {feature['manifest_error']}", "severity": "blocking"})
        if not feature["tasks"]:
            findings.append({"code": "WF-PROJECT-TASKS-MISSING", "message": feature_id, "severity": "blocking"})
        else:
            findings.extend(validate_task_graph(feature_id, feature["tasks"]))  # type: ignore[arg-type]
        if not receipts:
            findings.append({"code": "WF-PROJECT-REVALIDATION-REQUIRED", "message": feature_id, "severity": "blocking"})
        else:
            findings.append({"code": "WF-PROJECT-RECEIPT-ADAPTER-REQUIRED", "message": feature_id, "severity": "blocking"})
        if not generated_handoff.is_file():
            findings.append({"code": "WF-PROJECT-DERIVED-VIEW-MISSING", "message": generated_handoff.relative_to(root).as_posix(), "severity": "repairable"})
        feature_states[feature_id] = {
            "current_gate": "blocked_missing_current_receipts" if not receipts else "requires_receipt_validation",
            "legacy_handoff": "observed" if (documents / "features" / feature_id / "implementation-handoff.yaml").is_file() else "absent",
            "receipt_count": len(receipts),
            "task_count": len(feature["tasks"]),
            "tasks": {str(task["id"]): {"start_gate": "blocked", "completion_gate": "blocked"} for task in feature["tasks"]},
        }
    ready_features: list[str] = []
    completed_features: list[str] = []
    if ledger_path is not None:
        ledger_findings: list[dict[str, str]] = []
        ledger = engine.load_event_ledger(ledger_path, ledger_findings)
        findings.extend({"code": item["code"], "message": item["message"], "severity": item["severity"]} for item in ledger_findings)
        findings = [item for item in findings if item["code"] not in {"WF-PROJECT-REVALIDATION-REQUIRED", "WF-PROJECT-RECEIPT-ADAPTER-REQUIRED"}]
        feature_approvals: dict[str, dict[str, object] | None] = {}
        task_attempts: dict[str, dict[str, object]] = {}
        for feature_id, feature_state in feature_states.items():
            try:
                discovery = engine.current_event(ledger, "technical-discovery", feature_id)
                design = engine.current_event(ledger, "feature-design", feature_id)
                provenance = engine.current_event(ledger, "feature-assurance-provenance", feature_id)
                implementability = engine.current_event(ledger, "feature-assurance-implementability", feature_id)
                approval = engine.current_event(ledger, "human-approval", feature_id)
            except engine.PrototypeError:
                discovery = design = provenance = implementability = approval = None
            chain_current = all((discovery, design, provenance, implementability, approval))
            if chain_current:
                chain_current = (
                    design.get("discovery_event_id") == discovery["id"]
                    and provenance.get("design_event_id") == design["id"]
                    and implementability.get("design_event_id") == design["id"]
                    and implementability.get("provenance_event_id") == provenance["id"]
                    and approval.get("provenance_event_id") == provenance["id"]
                    and approval.get("implementability_event_id") == implementability["id"]
                )
            outcomes_current = bool(chain_current) and discovery["outcome"] in {"pass", "not_required"} and provenance["outcome"] == "pass" and implementability["outcome"] == "pass" and approval["outcome"] == "approved"
            receipts_current = outcomes_current and all(
                valid_current_receipt(root, ledger, event_type, feature_id)
                for event_type in ("technical-discovery", "feature-assurance-provenance", "feature-assurance-implementability", "human-approval")
            )
            identities = [design["identity"], provenance["identity"], implementability["identity"]] if chain_current else []
            independent = len(identities) == len(set(identities))
            handoff_current = generate_handoffs(root, check=True) == 0
            current = bool(receipts_current and independent and handoff_current)
            feature_state["current_gate"] = "implementation_ready" if current else "blocked_invalid_or_missing_current_chain"
            feature_state["receipt_count"] = len(current_receipts(root, feature_id))
            feature_approvals[feature_id] = approval if current else None
            if current:
                ready_features.append(feature_id)
            else:
                findings.append({"code": "WF-PROJECT-CURRENT-CHAIN-BLOCKED", "message": feature_id, "severity": "blocking"})
            planning_identities = {str(event["identity"]) for event in (design, provenance, implementability) if event}
            feature_inventory_item = next(item for item in inventory if item["feature_id"] == feature_id)
            for task in feature_inventory_item["tasks"]:
                task_id = str(task["id"])
                task_attempts[task_id] = derive_task_attempt(root, ledger, task_id, feature_approvals[feature_id], planning_identities)

        completed_tasks: set[str] = set()
        inventories = inventory
        changed = True
        while changed:
            changed = False
            completed_feature_set = {
                str(feature["feature_id"])
                for feature in inventories
                if feature["tasks"] and all(str(task["id"]) in completed_tasks for task in feature["tasks"])
            }
            for feature in inventories:
                feature_id = str(feature["feature_id"])
                for task in feature["tasks"]:
                    task_id = str(task["id"])
                    attempt = task_attempts[task_id]
                    local_ready = all(str(dependency) in completed_tasks for dependency in task["dependencies"])
                    external_ready = all(str(dependency["feature_id"]) in completed_feature_set for dependency in task["external_dependencies"])
                    dependencies_ready = local_ready and external_ready
                    start_ready = bool(feature_id in ready_features and dependencies_ready and attempt["preflight"] == "current" and attempt["start_order_valid"])
                    completion_ready = bool(
                        start_ready
                        and attempt["attempt_chain"] == "current"
                        and attempt["implementation"] == "observed"
                        and attempt["verification"] == "current"
                        and attempt["conformance"] == "current"
                        and attempt["reviewers_independent"]
                    )
                    attempt["dependencies"] = "satisfied" if dependencies_ready else "blocked"
                    attempt["start_gate"] = "ready" if start_ready else "blocked"
                    attempt["completion_gate"] = "verified" if completion_ready else "blocked"
                    if completion_ready and task_id not in completed_tasks:
                        completed_tasks.add(task_id)
                        changed = True
        for feature in inventories:
            feature_id = str(feature["feature_id"])
            tasks = {str(task["id"]): task_attempts[str(task["id"])] for task in feature["tasks"]}
            feature_states[feature_id]["tasks"] = tasks
            if tasks and all(task["completion_gate"] == "verified" for task in tasks.values()):
                completed_features.append(feature_id)
                feature_states[feature_id]["current_gate"] = "implementation_completed"
            elif any(task["implementation"] == "observed" for task in tasks.values()):
                feature_states[feature_id]["current_gate"] = "implementation_in_progress"
    findings.sort(key=lambda item: (item["severity"], item["code"], item["message"]))
    return {
        "finding_count": len(findings),
        "findings": findings,
        "repository": root.resolve().as_posix(),
        "schema_version": 2,
        "state": {
            "features": feature_states,
            "implementation_completed_features": completed_features,
            "implementation_ready_features": ready_features,
        },
    }


def generate_handoffs(root: Path, check: bool) -> int:
    documents = documents_root(root)
    global_sources = [
        path
        for directory in (documents / "requirements", documents / "planning", documents / "design")
        for path in sorted(directory.rglob("*"))
        if path.is_file() and not path.name.endswith(".lock")
    ]
    global_digests = {path.relative_to(root).as_posix(): digest(path) for path in global_sources}
    stale: list[str] = []
    for feature in feature_inventory(root):
        feature_id = str(feature["feature_id"])
        tasks_path = documents / "features" / feature_id / "tasks.manifest.json"
        value = {
            "feature_id": feature_id,
            "schema_version": 1,
            "source_digest": digest(tasks_path),
            "source_path": tasks_path.relative_to(root).as_posix(),
            "global_upstream_digests": global_digests,
            "upstream_digests": feature["source_digests"],
            "tasks": feature["tasks"],
        }
        output = documents / "features" / feature_id / "implementation-handoff.json"
        rendered = stable(value)
        if check:
            if not output.is_file() or output.read_text(encoding="utf-8") != rendered:
                stale.append(output.relative_to(root).as_posix())
        else:
            write_if_changed(output, value)
    if stale:
        for path in stale:
            print(f"STALE: {path}")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("status", "audit", "check"):
        command = commands.add_parser(name)
        command.add_argument("root", type=Path)
        command.add_argument("--output", type=Path)
        command.add_argument("--event-ledger", type=Path)
        if name == "check":
            command.add_argument("--gate", choices=["planning-ready", "implementation-start", "implementation-completion"], default="implementation-completion")
            command.add_argument("--subject-id")
    for name in ("prepare-receipt", "bind-receipt", "seal-receipt"):
        command = commands.add_parser(name)
        command.add_argument("root", type=Path)
        command.add_argument("--event-ledger", required=True, type=Path)
        command.add_argument("--event-id", required=True)
    generate = commands.add_parser("generate-handoffs")
    generate.add_argument("root", type=Path)
    generate.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.command in {"prepare-receipt", "bind-receipt", "seal-receipt"}:
        operation = {"prepare-receipt": prepare_project_receipt, "bind-receipt": bind_project_receipt, "seal-receipt": seal_project_receipt}[args.command]
        try:
            operation(args.root.resolve(), args.event_ledger, args.event_id)
            return 0
        except engine.PrototypeError as exc:
            print(f"project-workflow: {exc}", file=sys.stderr)
            return 2
    if args.command == "generate-handoffs":
        return generate_handoffs(args.root, args.check)
    report = status(args.root.resolve(), args.event_ledger)
    rendered = stable(report)
    if args.output:
        write_if_changed(args.output, report)
    else:
        sys.stdout.write(rendered)
    if args.command == "check":
        state = report["state"]
        if any(item["severity"] == "blocking" and item["code"] != "WF-PROJECT-CURRENT-CHAIN-BLOCKED" for item in report["findings"]):
            return 1
        if args.gate == "planning-ready":
            selected = [args.subject_id] if args.subject_id else list(state["features"])
            return 1 if any(feature_id not in state["implementation_ready_features"] for feature_id in selected) else 0
        task_states = {
            task_id: task
            for feature in state["features"].values()
            for task_id, task in feature["tasks"].items()
        }
        if args.gate == "implementation-start":
            if args.subject_id:
                return 1 if task_states.get(args.subject_id, {}).get("start_gate") != "ready" else 0
            return 1 if not any(task.get("start_gate") == "ready" and task.get("completion_gate") != "verified" for task in task_states.values()) else 0
        if args.subject_id and args.subject_id.startswith("TASK-"):
            return 1 if task_states.get(args.subject_id, {}).get("completion_gate") != "verified" else 0
        selected_features = [args.subject_id] if args.subject_id else list(state["features"])
        return 1 if any(feature_id not in state["implementation_completed_features"] for feature_id in selected_features) else 0
    if args.command == "audit":
        ready = report["state"]["implementation_ready_features"]  # type: ignore[index]
        unsafe = any(feature["current_gate"] != "blocked_missing_current_receipts" for feature in report["state"]["features"].values())  # type: ignore[index]
        expected = {("WF-PROJECT-REVALIDATION-REQUIRED", feature_id) for feature_id in report["state"]["features"]}  # type: ignore[index]
        actual = {(item["code"], item["message"]) for item in report["findings"]}
        return 1 if ready or unsafe or actual != expected or generate_handoffs(args.root, check=True) != 0 else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
