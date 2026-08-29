#!/usr/bin/env python3
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import BinaryIO
from typing import Any

import workflowctl as engine


TASK_ID = re.compile(r"TASK-(\d{3})-(\d{2})")
FEATURE_ID = re.compile(r"FEAT-(\d{3})")
ACCEPTANCE_OWNER = re.compile(r"<!--\s*acceptance-owner:\s*(AC-[A-Z0-9-]+)\s*-->")
DISCUSSION_TOPIC = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
EXTERNAL_DEPENDENCY_FINDING_CODE = "WF-PROJECT-EXTERNAL-DEPENDENCY-MISSING"
EXTERNAL_DEPENDENCY_FINDING_MESSAGE = re.compile(r"(?P<task>TASK-\d{3}-\d{2}): (?P<feature>FEAT-\d{3})")
SHA256 = re.compile(r"sha256:[0-9a-f]{64}")
DISCUSSION_OWNER_SKILL = "feature-design"
SESSION_EVIDENCE_ROOT_KEYS = {
    "canonical_digest",
    "events",
    "feature_id",
    "repository",
    "schema_version",
    "session_id",
}
SESSION_EVIDENCE_EVENT_KEYS = {
    "canonical_digest",
    "feature_id",
    "id",
    "identity",
    "outcome",
    "sequence",
    "session_id",
    "type",
}
SESSION_EVIDENCE_EVENTS = (
    ("feature-design", "completed"),
    ("feature-assurance-provenance", "pass"),
    ("feature-assurance-implementability", "pass"),
    ("human-approval", "approved"),
)

# schema v1 is intentionally kept as the planning-only compatibility input above.
# The richer, non-durable session projection has its own schema and validator.
SESSION_EVIDENCE_V2_ROOT_KEYS = {
    "canonical_digest",
    "events",
    "repository",
    "schema_version",
    "session_id",
}
SESSION_EVIDENCE_V2_ROOT_OPTIONAL_KEYS = {
    "checkpoint_canonical_digest", "checkpoint_handoff_digest", "checkpoint_handoff_digests",
    "checkpoint_revision", "feature_id", "handoff_digest", "handoff_digests",
}
SESSION_EVIDENCE_V2_EVENT_TYPES = (
    "feature-design",
    "feature-assurance-provenance",
    "feature-assurance-implementability",
    "human-approval",
    "checkpoint-verification",
    "checkpoint-conformance",
    "preflight",
    "implementation",
    "verification",
    "conformance",
)
SESSION_EVIDENCE_V2_OUTCOMES = {
    "feature-design": {"completed", "failed", "decision_required", "superseded"},
    "feature-assurance-provenance": {"pass", "changes_requested", "decision_required", "superseded"},
    "feature-assurance-implementability": {"pass", "changes_requested", "decision_required", "superseded"},
    "human-approval": {"approved", "rejected", "decision_required", "superseded"},
    "checkpoint-verification": {"pass", "failed", "changes_requested", "superseded"},
    "checkpoint-conformance": {"pass", "failed", "changes_requested", "decision_required", "superseded"},
    "preflight": {"pass", "failed", "decision_required", "superseded"},
    "implementation": {"completed", "observed", "failed", "rolled_back", "superseded"},
    "verification": {"pass", "failed", "superseded"},
    "conformance": {"pass", "failed", "changes_requested", "decision_required", "superseded"},
}
SESSION_EVIDENCE_V2_REFERENCES = {
    "feature-assurance-provenance": (("design_event_id", "feature-design"),),
    "feature-assurance-implementability": (
        ("design_event_id", "feature-design"),
        ("provenance_event_id", "feature-assurance-provenance"),
    ),
    "human-approval": (
        ("provenance_event_id", "feature-assurance-provenance"),
        ("implementability_event_id", "feature-assurance-implementability"),
    ),
    "checkpoint-verification": (("approval_event_id", "human-approval"),),
    "checkpoint-conformance": (
        ("approval_event_id", "human-approval"),
        ("checkpoint_verification_event_id", "checkpoint-verification"),
    ),
    "preflight": (("approval_event_id", "human-approval"),),
    "implementation": (("preflight_event_id", "preflight"),),
    "verification": (("implementation_event_id", "implementation"),),
    "conformance": (
        ("implementation_event_id", "implementation"),
        ("verification_event_id", "verification"),
    ),
}
SESSION_EVIDENCE_V2_EVENT_ALLOWED_KEYS = {
    "approval_event_id", "base_revision", "canonical_digest", "changed_paths", "checkpoint_verification_event_id", "conversation_message_id",
    "current_blob_digests", "current_revision", "design_event_id", "evidence",
    "feature_id", "head_blob_digests", "head_revision", "id", "identity",
    "implementation_event_id", "implementability_event_id", "observed_revision", "outcome", "preflight_event_id",
    "provenance_event_id", "sequence", "session_id", "subject_id",
    "source", "supersedes", "tool_version", "type", "verification_event_id", "workflow_sequence",
}
SESSION_EVIDENCE_V2_COMMON_EVENT_KEYS = {
    "canonical_digest", "id", "identity", "outcome", "sequence", "session_id", "type",
    "feature_id", "subject_id", "workflow_sequence",
}
SESSION_EVIDENCE_V2_EVENT_KEYS_BY_TYPE = {
    "feature-design": SESSION_EVIDENCE_V2_COMMON_EVENT_KEYS,
    "feature-assurance-provenance": SESSION_EVIDENCE_V2_COMMON_EVENT_KEYS | {"design_event_id"},
    "feature-assurance-implementability": SESSION_EVIDENCE_V2_COMMON_EVENT_KEYS | {"design_event_id", "provenance_event_id"},
    "human-approval": SESSION_EVIDENCE_V2_COMMON_EVENT_KEYS | {"provenance_event_id", "implementability_event_id", "conversation_message_id", "source"},
    "checkpoint-verification": SESSION_EVIDENCE_V2_COMMON_EVENT_KEYS | {"approval_event_id", "observed_revision", "evidence", "tool_version"},
    "checkpoint-conformance": SESSION_EVIDENCE_V2_COMMON_EVENT_KEYS | {"approval_event_id", "checkpoint_verification_event_id"},
    "preflight": SESSION_EVIDENCE_V2_COMMON_EVENT_KEYS | {"approval_event_id"},
    "implementation": SESSION_EVIDENCE_V2_COMMON_EVENT_KEYS | {"preflight_event_id", "base_revision", "head_revision", "current_revision", "changed_paths", "head_blob_digests", "current_blob_digests"},
    "verification": SESSION_EVIDENCE_V2_COMMON_EVENT_KEYS | {"implementation_event_id", "evidence", "tool_version"},
    "conformance": SESSION_EVIDENCE_V2_COMMON_EVENT_KEYS | {"implementation_event_id", "verification_event_id"},
}
SESSION_EVIDENCE_V2_SUCCESS_OUTCOMES = {
    "feature-design": "completed",
    "feature-assurance-provenance": "pass",
    "feature-assurance-implementability": "pass",
    "human-approval": "approved",
    "checkpoint-verification": "pass",
    "checkpoint-conformance": "pass",
    "preflight": "pass",
    "implementation": {"completed", "observed"},
    "verification": "pass",
    "conformance": "pass",
}
SESSION_EVIDENCE_V2_PLANNING_TYPES = SESSION_EVIDENCE_V2_EVENT_TYPES[:4]
SESSION_EVIDENCE_V2_ATTESTATION_TYPES = ("checkpoint-verification", "checkpoint-conformance")
SESSION_EVIDENCE_V2_IMPLEMENTATION_TYPES = ("preflight", "implementation", "verification", "conformance")


class SessionGateNotSatisfied(ValueError):
    pass


class SessionVerificationStale(SessionGateNotSatisfied):
    """A structurally valid verification captured at the recorded revision."""

    pass


def documents_root(root: Path) -> Path:
    candidate = root / "documents"
    return candidate if candidate.is_dir() else root


def discussion_repository_root(root: Path) -> Path:
    resolved = root.resolve()
    if (resolved / "documents").is_dir():
        return resolved
    if resolved.name == "documents" and (resolved / "features").is_dir():
        return resolved.parent
    return resolved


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


def require_session_string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise engine.PrototypeError(f"session evidence {field} must be a non-empty string")
    return value


def validate_session_event_shape(event: object, index: int) -> dict[str, object]:
    if not isinstance(event, dict):
        raise engine.PrototypeError(f"session evidence events[{index}] must be an object")
    if set(event) != SESSION_EVIDENCE_EVENT_KEYS:
        missing = sorted(SESSION_EVIDENCE_EVENT_KEYS - set(event))
        extra = sorted(set(event) - SESSION_EVIDENCE_EVENT_KEYS)
        raise engine.PrototypeError(
            f"session evidence events[{index}] keys mismatch; missing={missing}, extra={extra}"
        )
    for field in SESSION_EVIDENCE_EVENT_KEYS - {"sequence"}:
        require_session_string(event[field], f"events[{index}].{field}")
    if not isinstance(event["sequence"], int) or isinstance(event["sequence"], bool):
        raise engine.PrototypeError(f"session evidence events[{index}].sequence must be an integer")
    return event


def session_evidence_status(root: Path, evidence_path: Path) -> dict[str, object]:
    value = engine.load_json(evidence_path)
    if value.get("schema_version") == 2:
        return session_evidence_status_v2(root, evidence_path)
    if set(value) != SESSION_EVIDENCE_ROOT_KEYS:
        missing = sorted(SESSION_EVIDENCE_ROOT_KEYS - set(value))
        extra = sorted(set(value) - SESSION_EVIDENCE_ROOT_KEYS)
        raise engine.PrototypeError(
            f"session evidence root keys mismatch; missing={missing}, extra={extra}"
        )
    if value["schema_version"] != 1:
        raise engine.PrototypeError("session evidence schema_version must be 1")
    repository = require_session_string(value["repository"], "repository")
    feature_id = require_session_string(value["feature_id"], "feature_id")
    session_id = require_session_string(value["session_id"], "session_id")
    canonical_digest = require_session_string(value["canonical_digest"], "canonical_digest")
    if FEATURE_ID.fullmatch(feature_id) is None:
        raise engine.PrototypeError("session evidence feature_id is invalid")
    if SHA256.fullmatch(canonical_digest) is None:
        raise engine.PrototypeError("session evidence canonical_digest is invalid")
    if repository != root.resolve().as_posix():
        raise SessionGateNotSatisfied("repository does not match the checked root")
    host_session_id = os.environ.get("CODEX_SESSION_ID")
    if not host_session_id:
        raise SessionGateNotSatisfied("host session identity is unavailable")
    if session_id != host_session_id:
        raise SessionGateNotSatisfied("session evidence does not belong to the active host session")
    if not isinstance(value["events"], list):
        raise engine.PrototypeError("session evidence events must be an array")
    events = [validate_session_event_shape(event, index) for index, event in enumerate(value["events"])]
    if len(events) != len(SESSION_EVIDENCE_EVENTS):
        raise SessionGateNotSatisfied(
            f"expected {len(SESSION_EVIDENCE_EVENTS)} events, received {len(events)}"
        )

    event_ids: set[str] = set()
    identities: list[str] = []
    for index, (event, expected) in enumerate(zip(events, SESSION_EVIDENCE_EVENTS, strict=True)):
        expected_type, expected_outcome = expected
        if event["sequence"] != index + 1:
            raise SessionGateNotSatisfied("event sequence must be exactly 1, 2, 3, 4")
        if event["type"] != expected_type or event["outcome"] != expected_outcome:
            raise SessionGateNotSatisfied(
                f"event {index + 1} must be {expected_type}/{expected_outcome}"
            )
        event_id = str(event["id"])
        if event_id in event_ids:
            raise SessionGateNotSatisfied(f"duplicate event id: {event_id}")
        event_ids.add(event_id)
        identities.append(str(event["identity"]))
        for field, expected_value in (
            ("feature_id", feature_id),
            ("session_id", session_id),
            ("canonical_digest", canonical_digest),
        ):
            if event[field] != expected_value:
                raise SessionGateNotSatisfied(f"event {index + 1} {field} does not match root")
    if len(set(identities[:3])) != 3:
        raise SessionGateNotSatisfied(
            "designer, provenance reviewer, and implementability reviewer identities must differ"
        )

    inventory_ids = {str(feature["feature_id"]) for feature in feature_inventory(root)}
    if feature_id not in inventory_ids:
        raise SessionGateNotSatisfied(f"feature is not present in repository: {feature_id}")
    scope = sorted(canonical_scope(root, feature_id))
    try:
        current_digest = engine.subject_digest(root, scope)
    except engine.PrototypeError as error:
        raise SessionGateNotSatisfied(f"canonical scope is unavailable: {error}") from error
    if canonical_digest != current_digest:
        raise SessionGateNotSatisfied("canonical digest does not match current repository content")

    return {
        "evidence_mode": {
            "authenticity": "active_orchestrator_observation",
            "durability": "current_session_only",
            "kind": "session_evidence",
        },
        "finding_count": 1,
        "findings": [
            {
                "code": "WF-PROJECT-SESSION-EVIDENCE-NON-DURABLE",
                "message": (
                    f"{feature_id}: review and approval must be reconfirmed "
                    "after this orchestrator session ends"
                ),
                "severity": "informational",
            }
        ],
        "repository": repository,
        "schema_version": 2,
        "state": {
            "features": {
                feature_id: {
                    "approval_evidence": "explicit_human_approval_in_current_session",
                    "current_gate": "task_breakdown_ready_in_session",
                    "implementability_review": "current_in_session",
                    "next_action": "task_breakdown",
                    "provenance_review": "current_in_session",
                    "requires_reconfirmation_after_session": True,
                }
            }
        },
    }


def _session_v2_subject(event: dict[str, Any]) -> str:
    subject = event.get("subject_id", event.get("feature_id"))
    if not isinstance(subject, str) or not (TASK_ID.fullmatch(subject) or FEATURE_ID.fullmatch(subject)):
        raise SessionGateNotSatisfied("session evidence event subject_id is invalid")
    feature_id = event.get("feature_id")
    if feature_id is not None and (not isinstance(feature_id, str) or not FEATURE_ID.fullmatch(feature_id)):
        raise SessionGateNotSatisfied("session evidence event feature_id is invalid")
    if feature_id is not None and (subject.startswith("FEAT-") and subject != feature_id or subject.startswith("TASK-") and f"FEAT-{subject[5:8]}" != feature_id):
        raise SessionGateNotSatisfied("session evidence event subject_id and feature_id disagree")
    return subject


def _session_v2_feature(event: dict[str, Any]) -> str:
    subject = _session_v2_subject(event)
    return subject if subject.startswith("FEAT-") else f"FEAT-{subject[5:8]}"


def _session_v2_is_current_success(
    event: dict[str, Any],
    latest: dict[tuple[str, str], dict[str, Any]],
    by_id: dict[str, dict[str, Any]],
    seen: set[str] | None = None,
) -> bool:
    """Return true only for the latest successful event and its latest chain."""
    event_type = str(event["type"])
    subject = _session_v2_subject(event)
    if latest.get((event_type, subject)) is not event:
        return False
    expected = SESSION_EVIDENCE_V2_SUCCESS_OUTCOMES[event_type]
    if event.get("outcome") != expected and not (isinstance(expected, set) and event.get("outcome") in expected):
        return False
    path = set() if seen is None else seen
    if event["id"] in path:
        return False
    path.add(event["id"])
    try:
        for field, expected_type in SESSION_EVIDENCE_V2_REFERENCES.get(event_type, ()):
            upstream = by_id.get(str(event.get(field)))
            if upstream is None or upstream.get("type") != expected_type:
                return False
            if not _session_v2_is_current_success(upstream, latest, by_id, path):
                return False
        return True
    finally:
        path.remove(event["id"])


def _run_git(root: Path, *argv: str) -> str:
    result = subprocess.run(
        ["git", *argv],
        cwd=root,
        capture_output=True,
        check=False,
        text=True,
    )
    if result.returncode != 0:
        raise SessionGateNotSatisfied(f"git observation failed: git {' '.join(argv)}")
    return result.stdout.strip()


def _git_tree_digest(root: Path, revision: str, paths: set[str]) -> str:
    value = hashlib.sha256()
    for relative in sorted(paths):
        try:
            data = engine.git_blob_bytes(root, revision, relative)
        except engine.PrototypeError as error:
            raise SessionGateNotSatisfied(f"checkpoint tree path is unavailable: {relative}") from error
        value.update(relative.encode())
        value.update(b"\0")
        value.update(data)
        value.update(b"\0")
    return "sha256:" + value.hexdigest()


def _validate_session_v2_implementation(
    root: Path,
    event: dict[str, Any],
    *,
    latest_for_task: bool,
    head_required: bool,
    expected_base: str | None = None,
) -> dict[str, object] | None:
    try:
        # The same Git history policy applies to current and replayed events;
        # only the latest event is required to point at repository HEAD.
        history = engine.validate_implementation_history(root, event, require_current_head=head_required)
    except engine.PrototypeError as error:
        raise SessionGateNotSatisfied(str(error)) from error
    # Keep the existing detailed blob checks below for the session-specific
    # error vocabulary, while the shared validator owns Git history, commit
    # topology, scope, and post-head workflow policy.
    if expected_base is not None and history is not None and history["base_revision"] != expected_base:
        raise SessionGateNotSatisfied("frozen checkpoint attempt base revision does not match the planning checkpoint")
    revisions = [event.get(name) for name in ("base_revision", "head_revision", "current_revision")]
    if not all(isinstance(value, str) and value for value in revisions):
        raise SessionGateNotSatisfied("implementation revision evidence is incomplete")
    base, head, current = (str(value) for value in revisions)
    effective_current = str(history.get("effective_current_revision", current)) if history is not None else current
    if expected_base is not None and base != expected_base:
        raise SessionGateNotSatisfied("frozen checkpoint attempt base revision does not match the planning checkpoint")
    if _run_git(root, "rev-parse", "--verify", f"{base}^{{commit}}") != base:
        raise SessionGateNotSatisfied("implementation base revision is not a repository commit")
    if _run_git(root, "rev-parse", "--verify", f"{head}^{{commit}}") != head:
        raise SessionGateNotSatisfied("implementation head revision is not a repository commit")
    if _run_git(root, "rev-parse", "--verify", f"{current}^{{commit}}") != current:
        raise SessionGateNotSatisfied("implementation current revision is not a repository commit")
    repository_head = _run_git(root, "rev-parse", "HEAD")
    # ``head_required`` means the effective current observation must be the
    # repository HEAD. A frozen event may have recorded an earlier current
    # revision; the shared history validator derives the effective value only
    # after checking a strict workflow-only extension.
    if head_required and repository_head != effective_current:
        raise SessionGateNotSatisfied("latest implementation current revision is not the observed head")
    if not head_required:
        descendant = subprocess.run(
            ["git", "merge-base", "--is-ancestor", head, repository_head],
            cwd=root,
            capture_output=True,
            check=False,
        )
        if descendant.returncode != 0:
            raise SessionGateNotSatisfied("historical implementation head is not an ancestor of current HEAD")
    current_descendant = subprocess.run(
        ["git", "merge-base", "--is-ancestor", head, effective_current],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if current_descendant.returncode != 0:
        raise SessionGateNotSatisfied("implementation current revision is not descended from head")
    if _run_git(root, "status", "--porcelain=v1"):
        raise SessionGateNotSatisfied("repository has changed after the implementation head observation")
    ancestor = subprocess.run(
        ["git", "merge-base", "--is-ancestor", base, head],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if ancestor.returncode != 0:
        raise SessionGateNotSatisfied("implementation base is not an ancestor of head")

    changed = event.get("changed_paths")
    if not isinstance(changed, list) or not changed or not all(isinstance(path, str) and path for path in changed):
        raise SessionGateNotSatisfied("implementation changed_paths is malformed")
    if len(changed) != len(set(changed)) or any(Path(path).is_absolute() or ".." in Path(path).parts for path in changed):
        raise SessionGateNotSatisfied("implementation changed_paths contains an unsafe path")
    observed = _run_git(root, "diff", "--name-only", f"{base}..{head}").splitlines()
    if sorted(changed) != sorted(observed):
        raise SessionGateNotSatisfied("implementation changed_paths does not match git diff")

    digests = event.get("head_blob_digests")
    current_digests = event.get("current_blob_digests")
    # Frozen checkpoint attempts (head != current) must carry immutable blob
    # maps.  Ordinary attempts retain the pre-existing event shape.
    if head != current or digests is not None or current_digests is not None:
        if not isinstance(digests, dict) or not isinstance(current_digests, dict):
            raise SessionGateNotSatisfied("implementation head/current blob digests are required")
        if set(digests) != set(changed) or set(current_digests) != set(changed):
            raise SessionGateNotSatisfied("implementation blob digest paths do not match changed_paths")
        for relative in changed:
            target = root / relative
            if target.is_symlink():
                raise SessionGateNotSatisfied(f"implementation changed path is a symlink: {relative}")
            head_bytes = subprocess.run(
                ["git", "show", f"{head}:{relative}"],
                cwd=root,
                capture_output=True,
                check=False,
            )
            if head_bytes.returncode != 0:
                raise SessionGateNotSatisfied(f"implementation head blob is unavailable: {relative}")
            head_digest = "sha256:" + hashlib.sha256(head_bytes.stdout).hexdigest()
            if not target.is_file():
                raise SessionGateNotSatisfied(f"deleted implementation paths are unsupported: {relative}")
            observed_tree = subprocess.run(
                ["git", "show", f"{effective_current}:{relative}"],
                cwd=root,
                capture_output=True,
                check=False,
            )
            if observed_tree.returncode != 0:
                raise SessionGateNotSatisfied(f"deleted implementation paths are unsupported: {relative}")
            current_digest = "sha256:" + hashlib.sha256(observed_tree.stdout).hexdigest()
            if digests.get(relative) != head_digest or current_digests.get(relative) != current_digest or head_digest != current_digest:
                raise SessionGateNotSatisfied(f"implementation blob changed after head observation: {relative}")
    return history


def _regular_temp_file(path: Path, root: Path) -> None:
    temp_root = Path(tempfile.gettempdir()).resolve()
    lexical = path.absolute()
    cursor = lexical
    while cursor != temp_root and temp_root in cursor.parents:
        try:
            if stat.S_ISLNK(cursor.lstat().st_mode):
                raise SessionGateNotSatisfied("temporary evidence path may not use symlinked ancestors")
        except FileNotFoundError:
            pass
        cursor = cursor.parent
    candidate = path.resolve(strict=False)
    if candidate == root.resolve() or root.resolve() in candidate.parents:
        raise SessionGateNotSatisfied("session evidence raw output cannot be inside the repository")
    if candidate != temp_root and temp_root not in candidate.parents:
        raise SessionGateNotSatisfied("raw verification evidence must be under the OS temporary root")
    cursor = candidate
    while cursor != temp_root:
        try:
            info = cursor.lstat()
        except OSError as error:
            raise SessionGateNotSatisfied(f"raw verification evidence is unavailable: {path}") from error
        if stat.S_ISLNK(info.st_mode):
            raise SessionGateNotSatisfied("raw verification evidence may not use symlinks")
        if cursor != candidate and cursor != temp_root and stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) != 0o700:
            raise SessionGateNotSatisfied("raw verification evidence directories must be mode 0700")
        cursor = cursor.parent
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise SessionGateNotSatisfied("raw verification evidence must be a regular file")
    owner = os.geteuid() if hasattr(os, "geteuid") else os.getuid()
    if info.st_uid != owner:
        raise SessionGateNotSatisfied("raw verification evidence owner does not match the active user")
    if stat.S_IMODE(info.st_mode) != 0o600:
        raise SessionGateNotSatisfied("raw verification evidence mode must be 0600")


def _validate_session_v2_raw(
    root: Path,
    session_id: str,
    implementation: dict[str, Any] | None,
    event: dict[str, Any],
    *,
    expected_revision: str | None = None,
    expected_binding: dict[str, str] | None = None,
    allow_receipt_files: bool = False,
) -> None:
    """Validate capture output for implementation or checkpoint verification.

    Checkpoint verification intentionally has no implementation event.  Keeping
    the raw-capture checks in this shared validator prevents that event from
    becoming a fabricated implementation attempt while preserving the same
    tamper and environment checks.
    """
    if expected_revision is None:
        if implementation is None or not isinstance(implementation.get("head_revision"), str):
            raise SessionGateNotSatisfied("raw verification implementation revision is missing")
        expected_revision = str(implementation["head_revision"])
    entries = event.get("evidence")
    if not isinstance(entries, list) or not entries:
        raise SessionGateNotSatisfied("verification raw evidence is required")
    entry_paths: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"digest", "path"} or not isinstance(entry.get("path"), str) or not Path(str(entry["path"])).is_absolute() or not SHA256.fullmatch(str(entry.get("digest", ""))):
            raise SessionGateNotSatisfied("verification raw evidence reference is malformed")
        path = Path(str(entry["path"]))
        if str(path) in entry_paths:
            raise SessionGateNotSatisfied("verification raw evidence paths must be unique")
        entry_paths.add(str(path))
        _regular_temp_file(path, root)
        if digest(path) != entry["digest"]:
            raise SessionGateNotSatisfied("verification raw evidence digest mismatch")
        raw = engine.load_json(path)
        recorded_revision = implementation.get("current_revision") if implementation is not None else None
        revision_stale = False
        binding_stale = False
        expected_raw_keys = {
            "argv", "comparison_excludes", "comparison_projection_sha256", "cwd", "duration_ms",
            "ended_at", "environment", "exit_code", "input_digests", "repository", "revision",
            "schema_version", "session_id", "started_at", "stderr_sha256", "stdout_sha256",
        }
        if expected_binding is not None:
            expected_raw_keys.add("binding")
        if set(raw) != expected_raw_keys or raw.get("schema_version") != 1:
            raise SessionGateNotSatisfied("raw verification evidence schema is not the capture schema")
        if expected_binding is not None:
            binding = raw.get("binding")
            if not isinstance(binding, dict) or set(binding) != set(expected_binding) or binding != expected_binding:
                recorded_binding = {
                    "implementation_event_id": str(implementation["id"]),
                    "profile": "verification",
                    "revision": str(recorded_revision),
                } if implementation is not None and isinstance(recorded_revision, str) else None
                binding_stale = expected_revision != recorded_revision and binding == recorded_binding
        elif "binding" in raw:
            binding = raw.get("binding")
            if not isinstance(binding, dict) or binding.get("profile") != "verification":
                raise SessionGateNotSatisfied("verification raw evidence binding is malformed")
        if not isinstance(raw.get("duration_ms"), int) or isinstance(raw["duration_ms"], bool) or raw["duration_ms"] < 0:
            raise SessionGateNotSatisfied("raw verification evidence duration is malformed")
        for field in ("started_at", "ended_at"):
            if not isinstance(raw.get(field), str):
                raise SessionGateNotSatisfied("raw verification evidence timestamp is malformed")
            try:
                datetime.fromisoformat(raw[field])
            except ValueError as error:
                raise SessionGateNotSatisfied("raw verification evidence timestamp is malformed") from error
        if not isinstance(raw.get("comparison_excludes"), list) or not all(isinstance(item, str) for item in raw["comparison_excludes"]):
            raise SessionGateNotSatisfied("raw verification evidence comparison exclusions are malformed")
        environment = raw.get("environment") if isinstance(raw.get("environment"), dict) else raw
        expected_environment_keys = {
            "cwd", "execution_identity", "git_dirty", "git_revision", "git_status_sha256",
            "git_untracked", "platform", "python", "repository", "root_relative_cwd",
            "session_id", "tool_version",
        }
        if set(environment) != expected_environment_keys:
            raise SessionGateNotSatisfied("raw verification evidence environment schema is malformed")
        raw_session = raw.get("session_id", environment.get("session_id"))
        raw_repository = raw.get("repository", environment.get("repository"))
        raw_cwd = raw.get("cwd", environment.get("cwd"))
        raw_revision = raw.get("revision", environment.get("git_revision"))
        raw_argv = raw.get("argv")
        raw_exit = raw.get("exit_code")
        if raw.get("cwd") != root.resolve().as_posix() or raw.get("repository") != root.resolve().as_posix() or raw.get("session_id") != session_id:
            raise SessionGateNotSatisfied("raw verification evidence top-level binding mismatch")
        if raw_session != raw.get("session_id") or raw_repository != raw.get("repository") or raw_cwd != raw.get("cwd") or raw_revision != raw.get("revision"):
            raise SessionGateNotSatisfied("raw verification duplicate bindings disagree")
        if environment.get("session_id") != raw.get("session_id") or environment.get("repository") != raw.get("repository") or environment.get("cwd") != raw.get("cwd") or environment.get("git_revision") != raw.get("revision"):
            raise SessionGateNotSatisfied("raw verification environment bindings disagree")
        if raw_session != session_id or raw_repository != root.resolve().as_posix():
            raise SessionGateNotSatisfied("raw verification evidence session/repository mismatch")
        if raw_cwd not in {root.resolve().as_posix(), "."} and environment.get("root_relative_cwd") != ".":
            raise SessionGateNotSatisfied("raw verification evidence cwd mismatch")
        if raw_revision != expected_revision:
            revision_stale = expected_revision != recorded_revision and raw_revision == recorded_revision
            if not revision_stale:
                raise SessionGateNotSatisfied("raw verification evidence revision mismatch")
        if environment.get("git_dirty") is True or environment.get("git_untracked") is True:
            raise SessionGateNotSatisfied("raw verification evidence was captured from a changed repository")
        if not isinstance(environment.get("git_dirty"), bool) or not isinstance(environment.get("git_untracked"), bool):
            raise SessionGateNotSatisfied("raw verification evidence Git status flags are malformed")
        try:
            normalized_inputs = engine.validate_raw_input_digests(
                root,
                raw,
                raw_revision if revision_stale else expected_revision,
            )
        except engine.PrototypeError as error:
            raise SessionGateNotSatisfied(str(error)) from error
        if not SHA256.fullmatch(str(raw.get("stdout_sha256"))) or not SHA256.fullmatch(str(raw.get("stderr_sha256"))) or not SHA256.fullmatch(str(raw.get("comparison_projection_sha256"))) or not SHA256.fullmatch(str(environment.get("git_status_sha256"))):
            raise SessionGateNotSatisfied("raw verification evidence output/status digests are malformed")
        projection = {key: raw[key] for key in raw if key not in {"duration_ms", "ended_at", "started_at", "comparison_excludes", "comparison_projection_sha256"}}
        projection["environment"] = {key: value for key, value in projection["environment"].items() if key != "cwd"}
        projection["input_digests"] = normalized_inputs
        projection_digest = "sha256:" + hashlib.sha256(json.dumps(projection, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        if raw.get("comparison_projection_sha256") != projection_digest:
            raise SessionGateNotSatisfied("raw verification evidence comparison projection changed")
        current_status = subprocess.run(["git", "status", "--porcelain=v1"], cwd=root, capture_output=True, check=False)
        status_bytes = current_status.stdout
        if allow_receipt_files and current_status.returncode == 0 and status_bytes:
            status_lines = status_bytes.decode(errors="replace").splitlines()
            receipt_prefix = "documents/.ai/workflow/receipts/"
            if all(line[3:].strip().startswith(receipt_prefix) for line in status_lines if len(line) >= 4):
                status_bytes = b""
        if "sha256:" + hashlib.sha256(status_bytes).hexdigest() != environment.get("git_status_sha256"):
            raise SessionGateNotSatisfied("raw verification evidence git status changed")
        identity = environment.get("execution_identity")
        if not isinstance(identity, dict) or set(identity) != {"effective_uid", "uid", "user"}:
            raise SessionGateNotSatisfied("raw verification evidence execution identity is malformed")
        owner = os.geteuid() if hasattr(os, "geteuid") else os.getuid()
        if identity.get("effective_uid") != owner or identity.get("uid") != os.getuid() or identity.get("user") != __import__("getpass").getuser():
            raise SessionGateNotSatisfied("raw verification evidence execution identity changed")
        if not isinstance(environment.get("tool_version"), str) or not environment["tool_version"]:
            raise SessionGateNotSatisfied("raw verification evidence tool version is missing")
        if event.get("tool_version") is not None and event["tool_version"] != environment["tool_version"]:
            raise SessionGateNotSatisfied("raw verification evidence tool version mismatch")
        if not isinstance(raw_argv, list) or not raw_argv or not all(isinstance(arg, str) and arg for arg in raw_argv):
            raise SessionGateNotSatisfied("raw verification evidence argv is malformed")
        if not isinstance(raw_exit, int) or isinstance(raw_exit, bool):
            raise SessionGateNotSatisfied("raw verification evidence exit_code is malformed")
        if event.get("outcome") == "pass" and raw_exit != 0:
            raise SessionGateNotSatisfied("passing verification requires exit_code 0")
        if event.get("outcome") == "failed" and raw_exit == 0:
            raise SessionGateNotSatisfied("failed verification requires a nonzero exit_code")
        if binding_stale or revision_stale:
            if not (binding_stale and revision_stale):
                raise SessionGateNotSatisfied("raw verification evidence binding mismatch")
            raise SessionVerificationStale("raw verification evidence is bound to the recorded revision")


def session_evidence_status_v2(root: Path, evidence_path: Path) -> dict[str, object]:
    """Derive a current-session-only projection from a schema v2 envelope.

    This function deliberately does not read or write host receipts/ledgers and does
    not authorize durable implementation gates.
    """
    _regular_temp_file(evidence_path, root)
    value = engine.load_json(evidence_path)
    if not set(value) <= SESSION_EVIDENCE_V2_ROOT_KEYS | SESSION_EVIDENCE_V2_ROOT_OPTIONAL_KEYS or not SESSION_EVIDENCE_V2_ROOT_KEYS <= set(value):
        raise engine.PrototypeError("session evidence v2 root keys mismatch")
    if value.get("schema_version") != 2:
        raise engine.PrototypeError("session evidence v2 schema_version must be 2")
    repository = require_session_string(value.get("repository"), "repository")
    session_id = require_session_string(value.get("session_id"), "session_id")
    canonical_digest = require_session_string(value.get("canonical_digest"), "canonical_digest")
    if SHA256.fullmatch(canonical_digest) is None or repository != root.resolve().as_posix():
        raise SessionGateNotSatisfied("session evidence repository or canonical digest is invalid")
    active_session = os.environ.get("CODEX_SESSION_ID")
    if not active_session or session_id != active_session:
        raise SessionGateNotSatisfied("session evidence does not belong to the active host session")
    raw_events = value.get("events")
    if not isinstance(raw_events, list) or not raw_events:
        raise engine.PrototypeError("session evidence v2 events must be a non-empty array")

    events: list[dict[str, Any]] = []
    ids: set[str] = set()
    by_id: dict[str, dict[str, Any]] = {}
    for index, raw in enumerate(raw_events):
        if not isinstance(raw, dict):
            raise engine.PrototypeError(f"session evidence v2 events[{index}] must be an object")
        if not set(raw) <= SESSION_EVIDENCE_V2_EVENT_ALLOWED_KEYS:
            raise engine.PrototypeError(f"session evidence v2 events[{index}] contains unknown fields")
        required = {"canonical_digest", "id", "identity", "outcome", "sequence", "session_id", "type"}
        if not required <= set(raw):
            raise engine.PrototypeError(f"session evidence v2 events[{index}] is missing required fields")
        event = dict(raw)
        event_type = event.get("type")
        if event_type not in SESSION_EVIDENCE_V2_EVENT_TYPES:
            raise SessionGateNotSatisfied(f"unsupported session evidence event type: {event_type}")
        exact_keys = SESSION_EVIDENCE_V2_EVENT_KEYS_BY_TYPE[event_type]
        if set(event) != exact_keys and set(event) != exact_keys | {"supersedes"}:
            raise engine.PrototypeError(f"session evidence v2 {event_type} event keys are not exact")
        if not isinstance(event.get("outcome"), str) or event.get("outcome") not in SESSION_EVIDENCE_V2_OUTCOMES[event_type]:
            raise SessionGateNotSatisfied(f"invalid outcome for session evidence event: {event_type}")
        if not isinstance(event.get("feature_id"), str):
            raise SessionGateNotSatisfied(f"{event_type} requires feature_id")
        if event_type in SESSION_EVIDENCE_V2_IMPLEMENTATION_TYPES + SESSION_EVIDENCE_V2_ATTESTATION_TYPES and not isinstance(event.get("subject_id"), str):
            raise SessionGateNotSatisfied(f"{event_type} requires a Task subject_id")
        if event_type in {"verification", "checkpoint-verification"} and (not isinstance(event.get("evidence"), list) or not isinstance(event.get("tool_version"), str) or not event["tool_version"]):
            raise SessionGateNotSatisfied(f"{event_type} requires raw evidence and tool_version")
        if event_type == "checkpoint-verification":
            observed_revision = event.get("observed_revision")
            if not isinstance(observed_revision, str) or not observed_revision:
                raise SessionGateNotSatisfied("checkpoint-verification requires observed_revision")
        if event_type == "human-approval":
            if not isinstance(event.get("conversation_message_id"), str) or not event["conversation_message_id"] or event.get("source") != "platform-human-event":
                raise SessionGateNotSatisfied("human approval host observation reference is required")
        if not isinstance(event.get("id"), str) or not event["id"] or event["id"] in ids:
            raise SessionGateNotSatisfied("session evidence event IDs must be unique")
        if not isinstance(event.get("identity"), str) or not event["identity"]:
            raise engine.PrototypeError("session evidence event identity is malformed")
        if event.get("session_id") != session_id or event.get("canonical_digest") != canonical_digest:
            raise SessionGateNotSatisfied("session evidence event envelope binding mismatch")
        if not isinstance(event.get("sequence"), int) or isinstance(event["sequence"], bool) or event["sequence"] <= 0:
            raise SessionGateNotSatisfied("session evidence event sequence is malformed")
        if "workflow_sequence" in event and (not isinstance(event["workflow_sequence"], int) or isinstance(event["workflow_sequence"], bool) or event["workflow_sequence"] <= 0):
            raise SessionGateNotSatisfied("session evidence workflow_sequence is malformed")
        _session_v2_subject(event)
        ids.add(event["id"])
        events.append(event)
        by_id[event["id"]] = event
    workflow_sequences = [event.get("workflow_sequence", index + 1) for index, event in enumerate(events)]
    if len(set(workflow_sequences)) != len(workflow_sequences) or workflow_sequences != sorted(workflow_sequences):
        raise SessionGateNotSatisfied("session evidence event order is not monotonic")
    if any("workflow_sequence" in event for event in events) and workflow_sequences != list(range(1, len(events) + 1)):
        raise SessionGateNotSatisfied("session evidence workflow_sequence contains a branch or gap")
    features = {_session_v2_feature(event) for event in events}
    if "feature_id" in value and (not isinstance(value["feature_id"], str) or value["feature_id"] not in features):
        raise SessionGateNotSatisfied("envelope feature_id does not match its events")
    inventory = {str(item["feature_id"]): item for item in feature_inventory(root)}
    if not features <= set(inventory):
        raise SessionGateNotSatisfied("session evidence references a feature absent from the repository")
    known_tasks = {
        str(task["id"])
        for feature in inventory.values()
        for task in feature["tasks"]
    }
    implementation_histories: dict[str, dict[str, object]] = {}
    semantic_findings: list[dict[str, str]] = []
    for event in events:
        if event["type"] in SESSION_EVIDENCE_V2_ATTESTATION_TYPES and _session_v2_subject(event) not in known_tasks:
            raise SessionGateNotSatisfied("checkpoint attestation references a Task absent from the repository")
    scope = sorted({path for feature in features for path in canonical_scope(root, feature)})
    if engine.subject_digest(root, scope) != canonical_digest:
        raise SessionGateNotSatisfied("canonical digest does not match current repository content")
    checkpoint = value.get("checkpoint_revision")
    if not isinstance(checkpoint, str) or not checkpoint:
        raise SessionGateNotSatisfied("session evidence checkpoint revision is required")
    checkpoint_observed = _run_git(root, "rev-parse", "--verify", f"{checkpoint}^{{commit}}")
    if checkpoint_observed != checkpoint:
        raise SessionGateNotSatisfied("session evidence checkpoint revision is not current repository history")
    current_head = _run_git(root, "rev-parse", "HEAD")
    checkpoint_ancestor = subprocess.run(
        ["git", "merge-base", "--is-ancestor", checkpoint, current_head],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if checkpoint_ancestor.returncode != 0:
        raise SessionGateNotSatisfied("planning checkpoint is not an ancestor of current HEAD")
    checkpoint_head_current = current_head == checkpoint
    checkpoint_canonical = value.get("checkpoint_canonical_digest")
    if not isinstance(checkpoint_canonical, str) or checkpoint_canonical != _git_tree_digest(root, checkpoint, set(scope)):
        raise SessionGateNotSatisfied("planning checkpoint canonical bytes do not match")
    if checkpoint_canonical != canonical_digest:
        raise SessionGateNotSatisfied("planning checkpoint canonical digest is stale")
    handoff_digests = value.get("handoff_digests")
    if generate_handoffs(root, check=True) != 0:
        raise SessionGateNotSatisfied("session evidence handoff is stale or missing")
    if handoff_digests is None:
        handoff_digest = value.get("handoff_digest")
        if not isinstance(handoff_digest, str) or SHA256.fullmatch(handoff_digest) is None or len(features) != 1:
            raise SessionGateNotSatisfied("session evidence handoff digest is required")
        feature_id = next(iter(features))
        handoff_path = documents_root(root) / "features" / feature_id / "implementation-handoff.json"
        if not handoff_path.is_file() or digest(handoff_path) != handoff_digest:
            raise SessionGateNotSatisfied("session evidence handoff digest does not match current handoff")
    elif not isinstance(handoff_digests, dict) or set(handoff_digests) != features:
        raise SessionGateNotSatisfied("session evidence handoff_digests must cover the envelope features")
    else:
        for feature_id, handoff_digest in handoff_digests.items():
            handoff_path = documents_root(root) / "features" / feature_id / "implementation-handoff.json"
            if not isinstance(handoff_digest, str) or SHA256.fullmatch(handoff_digest) is None or not handoff_path.is_file() or digest(handoff_path) != handoff_digest:
                raise SessionGateNotSatisfied("session evidence handoff digest does not match current handoff")
    checkpoint_handoff_digests = value.get("checkpoint_handoff_digests")
    if checkpoint_handoff_digests is None:
        checkpoint_handoff_digest = value.get("checkpoint_handoff_digest")
        if len(features) != 1 or not isinstance(checkpoint_handoff_digest, str) or SHA256.fullmatch(checkpoint_handoff_digest) is None:
            raise SessionGateNotSatisfied("planning checkpoint handoff digest is required")
        feature_id = next(iter(features))
        handoff_relative = f"{documents_root(root).relative_to(root).as_posix()}/features/{feature_id}/implementation-handoff.json"
        checkpoint_handoff = subprocess.run(
            ["git", "show", f"{checkpoint}:{handoff_relative}"], cwd=root, capture_output=True, check=False
        )
        if checkpoint_handoff.returncode != 0 or "sha256:" + hashlib.sha256(checkpoint_handoff.stdout).hexdigest() != checkpoint_handoff_digest:
            raise SessionGateNotSatisfied("planning checkpoint handoff bytes do not match")
    elif not isinstance(checkpoint_handoff_digests, dict) or set(checkpoint_handoff_digests) != features:
        raise SessionGateNotSatisfied("checkpoint_handoff_digests must cover the envelope features")
    else:
        for feature_id, expected in checkpoint_handoff_digests.items():
            if not isinstance(expected, str) or SHA256.fullmatch(expected) is None:
                raise SessionGateNotSatisfied("planning checkpoint handoff digest is malformed")
            handoff_relative = f"{documents_root(root).relative_to(root).as_posix()}/features/{feature_id}/implementation-handoff.json"
            checkpoint_handoff = subprocess.run(
                ["git", "show", f"{checkpoint}:{handoff_relative}"], cwd=root, capture_output=True, check=False
            )
            if checkpoint_handoff.returncode != 0 or "sha256:" + hashlib.sha256(checkpoint_handoff.stdout).hexdigest() != expected:
                raise SessionGateNotSatisfied("planning checkpoint handoff bytes do not match")
    if checkpoint_handoff_digests is None:
        current_handoff = handoff_digest if handoff_digests is None else handoff_digests[next(iter(features))]
        if checkpoint_handoff_digest != current_handoff:
            raise SessionGateNotSatisfied("planning checkpoint handoff digest is stale")
    elif handoff_digests is None:
        if len(features) != 1 or checkpoint_handoff_digests[next(iter(features))] != handoff_digest:
            raise SessionGateNotSatisfied("planning checkpoint handoff digest is stale")
    elif any(checkpoint_handoff_digests[feature_id] != handoff_digests.get(feature_id) for feature_id in features):
        raise SessionGateNotSatisfied("planning checkpoint handoff digest is stale")

    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for event in events:
        subject = _session_v2_subject(event)
        key = (str(event["type"]), subject)
        previous = latest.get(key)
        expected_sequence = 1 if previous is None else int(previous["sequence"]) + 1
        if event["sequence"] != expected_sequence:
            raise SessionGateNotSatisfied("retry sequence must be monotonic per event subject")
        if "supersedes" in event and (not isinstance(event.get("supersedes"), str) or not event["supersedes"]):
            raise SessionGateNotSatisfied("supersedes must be a non-empty event ID")
        if previous is None and event.get("supersedes") is not None:
            raise SessionGateNotSatisfied("initial event may not supersede another event")
        if previous is not None and event.get("supersedes") != previous["id"]:
            raise SessionGateNotSatisfied("retry must supersede the immediately previous event")
        latest[key] = event
        for field, expected_type in SESSION_EVIDENCE_V2_REFERENCES.get(str(event["type"]), ()):
            ref_id = event.get(field)
            if not isinstance(ref_id, str):
                raise SessionGateNotSatisfied(f"{event['id']} has a malformed {field} reference")
            upstream = by_id.get(ref_id)
            if upstream is None or upstream.get("type") != expected_type:
                raise SessionGateNotSatisfied(f"{event['id']} has an invalid {field} reference")
            upstream_order = upstream.get("workflow_sequence", events.index(upstream) + 1)
            event_order = event.get("workflow_sequence", events.index(event) + 1)
            if upstream_order >= event_order or _session_v2_feature(upstream) != _session_v2_feature(event):
                raise SessionGateNotSatisfied(f"{event['id']} reference order or feature is invalid")
            if expected_type in SESSION_EVIDENCE_V2_IMPLEMENTATION_TYPES + SESSION_EVIDENCE_V2_ATTESTATION_TYPES and _session_v2_subject(upstream) != _session_v2_subject(event):
                raise SessionGateNotSatisfied(f"{event['id']} crosses Task attempt boundaries")
            if latest.get((expected_type, _session_v2_subject(upstream))) is not upstream:
                raise SessionGateNotSatisfied(f"{event['id']} reuses a superseded upstream event")
    current_success = {
        event["id"]: _session_v2_is_current_success(event, latest, by_id)
        for event in events
    }
    for feature in features:
        planning = [latest.get((kind, feature)) for kind in SESSION_EVIDENCE_V2_PLANNING_TYPES]
        if any(planning) and len({str(event["identity"]) for event in planning if event}) != len([event for event in planning if event]):
            raise SessionGateNotSatisfied("planning and assurance identities must be independent")
        planning_ids = {str(event["identity"]) for event in planning if event}
        for (event_type, subject), task_event in latest.items():
            if event_type not in SESSION_EVIDENCE_V2_ATTESTATION_TYPES + SESSION_EVIDENCE_V2_IMPLEMENTATION_TYPES or _session_v2_feature(task_event) != feature:
                continue
            if str(task_event["identity"]) in planning_ids:
                raise SessionGateNotSatisfied("implementation-stage identity overlaps planning identity")
            stage_events = [latest.get((kind, subject)) for kind in SESSION_EVIDENCE_V2_ATTESTATION_TYPES + SESSION_EVIDENCE_V2_IMPLEMENTATION_TYPES]
            stage_ids = [str(item["identity"]) for item in stage_events if item]
            if len(stage_ids) != len(set(stage_ids)):
                raise SessionGateNotSatisfied("preflight, implementation, verification, and conformance identities must differ")
    planning_identities = {
        str(event["identity"])
        for (event_type, _subject), event in latest.items()
        if event_type in SESSION_EVIDENCE_V2_PLANNING_TYPES
    }
    stage_identities = {
        str(event["identity"])
        for (event_type, _subject), event in latest.items()
        if event_type in SESSION_EVIDENCE_V2_ATTESTATION_TYPES + SESSION_EVIDENCE_V2_IMPLEMENTATION_TYPES
    }
    if planning_identities & stage_identities:
        raise SessionGateNotSatisfied("planning and implementation-stage identities must be independent")
    for event in events:
        if event["type"] == "implementation":
            if event.get("outcome") in {"failed", "rolled_back", "superseded"}:
                continue
            task_subject = _session_v2_subject(event)
            latest_for_task = latest.get(("implementation", task_subject)) is event
            latest_implementation = max(
                (candidate for candidate in events if candidate["type"] == "implementation"),
                key=lambda candidate: candidate.get("workflow_sequence", events.index(candidate) + 1),
            )
            history = _validate_session_v2_implementation(
                root,
                event,
                latest_for_task=latest_for_task,
                head_required=latest_implementation is event,
            )
            if history is not None:
                implementation_histories[event["id"]] = history
            checkpoint_ancestor = subprocess.run(
                ["git", "merge-base", "--is-ancestor", checkpoint, str(event["head_revision"])],
                cwd=root,
                capture_output=True,
                check=False,
            )
            if checkpoint_ancestor.returncode != 0:
                raise SessionGateNotSatisfied("implementation head is not descended from the planning checkpoint")
        elif event["type"] == "verification":
            # A superseded verification is historical evidence only.  Its raw
            # capture may legitimately be stale after a retry; validating it
            # here would incorrectly block an otherwise valid current retry
            # (and would make the stale finding global instead of subject
            # scoped).
            if latest.get(("verification", _session_v2_subject(event))) is not event:
                continue
            implementation = by_id.get(event.get("implementation_event_id"))
            if implementation is None:
                raise SessionGateNotSatisfied("verification implementation reference is missing")
            try:
                implementation_is_current = implementation.get("current_revision") == _run_git(root, "rev-parse", "HEAD")
                history = implementation_histories.get(str(implementation["id"]))
                if history is None:
                    history = engine.validate_implementation_history(
                        root,
                        implementation,
                        require_current_head=implementation_is_current,
                    )
            except engine.PrototypeError as error:
                raise SessionGateNotSatisfied(str(error)) from error
            expected_revision = str(history.get("effective_current_revision", history["current_revision"]))
            expected_binding = None
            if history["head_revision"] != history["current_revision"]:
                expected_binding = {
                    "implementation_event_id": str(implementation["id"]),
                    "profile": "verification",
                    "revision": expected_revision,
                }
            try:
                _validate_session_v2_raw(
                    root,
                    session_id,
                    implementation,
                    event,
                    expected_revision=expected_revision,
                    expected_binding=expected_binding,
                )
            except SessionVerificationStale:
                subject = _session_v2_subject(event)
                current_success[event["id"]] = False
                semantic_findings.append({
                    "code": "WF-PROJECT-VERIFICATION-STALE",
                    "message": subject,
                    "severity": "blocking",
                })
        elif event["type"] == "checkpoint-verification":
            observed_revision = event.get("observed_revision")
            if observed_revision != checkpoint:
                raise SessionGateNotSatisfied("checkpoint verification revision does not match the planning checkpoint")
            if _run_git(root, "rev-parse", "--verify", f"{observed_revision}^{{commit}}") != observed_revision:
                raise SessionGateNotSatisfied("checkpoint verification revision is not a repository commit")
            _validate_session_v2_raw(
                root,
                session_id,
                None,
                event,
                expected_revision=checkpoint,
                expected_binding={
                    "canonical_digest": canonical_digest,
                    "checkpoint_revision": checkpoint,
                    "feature_id": _session_v2_feature(event),
                    "handoff_digest": (
                        value["handoff_digest"]
                        if isinstance(value.get("handoff_digest"), str)
                        else value["handoff_digests"][_session_v2_feature(event)]
                    ),
                    "profile": "checkpoint-verification",
                    "subject_id": _session_v2_subject(event),
                },
            )

    completed_tasks: set[str] = set()
    started_tasks: set[str] = set()
    task_state: dict[str, dict[str, Any]] = {}
    task_items: list[tuple[str, str, dict[str, Any]]] = []
    for feature_id, feature in inventory.items():
        if feature_id not in features:
            continue
        for task in feature["tasks"]:
            task_items.append((feature_id, str(task["id"]), task))
    # A current checkpoint pair is a dependency attestation, not an implementation
    # attempt. Candidate pairs are identified before task-state derivation so the
    # pair itself cannot start or complete a task; a separate normal chain remains
    # eligible for ordinary start/completion. A pair remains reusable only while
    # its checkpoint is HEAD; after HEAD advances it may support only an attempt
    # whose preflight was already ordered after the pair and before its implementation.
    checkpoint_pairs: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for feature_id, task_id, _task in task_items:
        checkpoint_verification = latest.get(("checkpoint-verification", task_id))
        checkpoint_conformance = latest.get(("checkpoint-conformance", task_id))
        if (
            checkpoint_verification
            and checkpoint_conformance
            and current_success.get(checkpoint_verification["id"], False)
            and current_success.get(checkpoint_conformance["id"], False)
            and checkpoint_conformance.get("checkpoint_verification_event_id") == checkpoint_verification["id"]
            and int(checkpoint_verification.get("workflow_sequence", 0)) < int(checkpoint_conformance.get("workflow_sequence", 0))
            and _session_v2_feature(checkpoint_verification) == feature_id
        ):
            checkpoint_pairs[task_id] = (checkpoint_verification, checkpoint_conformance)

    completed_features: set[str] = set()
    task_completion_order: dict[str, int] = {}
    feature_completion_order: dict[str, int] = {}
    dependency_attested_tasks: set[str] = set()
    dependency_attestation_order: dict[str, int] = {}
    frozen_dependency_basis: dict[str, set[str]] = {}

    def feature_is_current(feature_id: str) -> bool:
        return all(
            latest.get((kind, feature_id)) is not None
            and current_success.get(latest[(kind, feature_id)]["id"], False)
            for kind in SESSION_EVIDENCE_V2_PLANNING_TYPES
        )

    def dependency_is_ready(dependency: str, preflight_order: int, *, include_attestation: bool) -> bool:
        if dependency in completed_tasks and task_completion_order.get(dependency, 0) < preflight_order:
            return True
        return bool(
            include_attestation
            and dependency in dependency_attested_tasks
            and dependency_attestation_order.get(dependency, 0) < preflight_order
        )

    def checkpoint_basis_before(limit: int) -> set[str]:
        basis: set[str] = set()
        for candidate_id, (_verification, conformance) in sorted(
            checkpoint_pairs.items(), key=lambda item: int(item[1][1].get("workflow_sequence", 0))
        ):
            conformance_order = int(conformance.get("workflow_sequence", 0))
            if conformance_order >= limit:
                continue
            candidate = next(task for _feature_id, task_id, task in task_items if task_id == candidate_id)
            if all(
                (dependency in basis)
                or (dependency in completed_tasks and task_completion_order.get(dependency, 0) < limit)
                for dependency in (str(value) for value in candidate.get("dependencies", []))
            ):
                basis.add(candidate_id)
        return basis

    def derive_actual_tasks(*, include_attestation: bool) -> bool:
        changed = False
        for feature_id, task_id, task in task_items:
            preflight = latest.get(("preflight", task_id))
            implementation = latest.get(("implementation", task_id))
            verification = latest.get(("verification", task_id))
            conformance = latest.get(("conformance", task_id))
            preflight_order = int(preflight.get("workflow_sequence", 0)) if preflight else 0
            task_attestation = (
                dependency_attested_tasks
                if checkpoint_head_current
                else frozen_dependency_basis.get(task_id, set())
            )
            local_ready = all(
                (str(dependency) in completed_tasks and task_completion_order.get(str(dependency), 0) < preflight_order)
                or (include_attestation and str(dependency) in task_attestation)
                for dependency in task.get("dependencies", [])
            )
            external_ready = all(
                isinstance(dependency, dict)
                and str(dependency.get("feature_id")) in completed_features
                and feature_completion_order.get(str(dependency.get("feature_id")), 0) < preflight_order
                for dependency in task.get("external_dependencies", [])
            )
            started = bool(
                feature_is_current(feature_id)
                and preflight
                and current_success.get(preflight["id"], False)
                and local_ready
                and external_ready
            )
            completed = bool(
                started
                and implementation
                and current_success.get(implementation["id"], False)
                and verification
                and current_success.get(verification["id"], False)
                and conformance
                and current_success.get(conformance["id"], False)
            )
            if started and task_id not in started_tasks:
                started_tasks.add(task_id)
                changed = True
            if completed and task_id not in completed_tasks:
                completed_tasks.add(task_id)
                task_completion_order[task_id] = int(conformance.get("workflow_sequence", 0))
                changed = True
            task_state[task_id] = {
                "completion_in_current_session": task_id in completed_tasks,
                "start_in_current_session": task_id in started_tasks,
            }
        return changed

    # First establish ordinary implementation completion without using
    # attestations.  This gives checkpoint pairs a stable upstream basis.
    changed = True
    while changed:
        changed = derive_actual_tasks(include_attestation=False)
        for feature_id in sorted(features):
            feature = inventory[feature_id]
            own_tasks = {str(task["id"]) for task in feature["tasks"]}
            dependency_features = {
                str(dep["feature_id"])
                for task in feature["tasks"]
                for dep in task.get("external_dependencies", [])
                if isinstance(dep, dict) and isinstance(dep.get("feature_id"), str)
            }
            if own_tasks and own_tasks <= completed_tasks and dependency_features <= completed_features and feature_id not in completed_features:
                completed_features.add(feature_id)
                feature_completion_order[feature_id] = max(
                    (task_completion_order.get(str(task["id"]), 0) for task in feature["tasks"]),
                    default=0,
                )
                changed = True

    # Add only pairs whose local dependencies are already complete or attested in
    # an earlier DAG position.  External Feature dependencies are intentionally
    # not changed by this projection and remain governed by completed_features.
    if checkpoint_head_current:
        for task_id, (_verification, conformance) in sorted(
            checkpoint_pairs.items(), key=lambda item: int(item[1][1].get("workflow_sequence", 0))
        ):
            task = next(task for _feature_id, candidate_id, task in task_items if candidate_id == task_id)
            conformance_order = int(conformance.get("workflow_sequence", 0))
            if all(
                dependency_is_ready(str(dependency), conformance_order, include_attestation=True)
                for dependency in task.get("dependencies", [])
            ):
                dependency_attested_tasks.add(task_id)
                dependency_attestation_order[task_id] = conformance_order
    else:
        consumed_pairs: set[str] = set()
        for feature_id, task_id, task in sorted(
            task_items,
            key=lambda item: int((latest.get(("preflight", item[1])) or {}).get("workflow_sequence", 0)),
        ):
            preflight = latest.get(("preflight", task_id))
            implementation = latest.get(("implementation", task_id))
            if not preflight or not implementation:
                continue
            if not current_success.get(preflight["id"], False) or not current_success.get(implementation["id"], False):
                continue
            preflight_order = int(preflight.get("workflow_sequence", 0))
            implementation_order = int(implementation.get("workflow_sequence", 0))
            if implementation_order <= preflight_order:
                continue
            basis = checkpoint_basis_before(preflight_order)
            pair_dependencies = {
                str(dependency)
                for dependency in task.get("dependencies", [])
                if str(dependency) in basis
            }
            if not pair_dependencies or pair_dependencies & consumed_pairs:
                continue
            if implementation.get("preflight_event_id") != preflight["id"]:
                continue
            _validate_session_v2_implementation(
                root,
                implementation,
                latest_for_task=True,
                head_required=True,
                expected_base=checkpoint,
            )
            frozen_dependency_basis[task_id] = basis
            consumed_pairs.update(pair_dependencies)

    # Attestations may unlock ordinary dependent implementation tasks, but never
    # the attested task.  Re-run the local readiness fixed point with this strictly
    # current-session projection.  A newly completed ordinary task can in turn be
    # the local prerequisite of another checkpoint pair, so pair derivation is
    # revisited until both sets stabilize.
    while True:
        before_attested = frozenset(dependency_attested_tasks)
        before_completed = frozenset(completed_tasks)
        derive_actual_tasks(include_attestation=True)
        for feature_id in sorted(features):
            feature = inventory[feature_id]
            own_tasks = {str(task["id"]) for task in feature["tasks"]}
            dependency_features = {
                str(dep["feature_id"])
                for task in feature["tasks"]
                for dep in task.get("external_dependencies", [])
                if isinstance(dep, dict) and isinstance(dep.get("feature_id"), str)
            }
            if own_tasks and own_tasks <= completed_tasks and dependency_features <= completed_features and feature_id not in completed_features:
                completed_features.add(feature_id)
                feature_completion_order[feature_id] = max(
                    (task_completion_order.get(str(task["id"]), 0) for task in feature["tasks"]),
                    default=0,
                )
        if checkpoint_head_current:
            for task_id, (_verification, conformance) in sorted(
                checkpoint_pairs.items(), key=lambda item: int(item[1][1].get("workflow_sequence", 0))
            ):
                task = next(task for _feature_id, candidate_id, task in task_items if candidate_id == task_id)
                conformance_order = int(conformance.get("workflow_sequence", 0))
                if all(
                    dependency_is_ready(str(dependency), conformance_order, include_attestation=True)
                    for dependency in task.get("dependencies", [])
                ):
                    dependency_attested_tasks.add(task_id)
                    dependency_attestation_order[task_id] = conformance_order
        if before_attested == frozenset(dependency_attested_tasks) and before_completed == frozenset(completed_tasks):
            break
    return {
        "evidence_mode": {
            "authenticity": "active_orchestrator_observation",
            "durability": "current_session_only",
            "kind": "session_evidence",
        },
        "finding_count": 1 + len(semantic_findings),
        "findings": [{
            "code": "WF-PROJECT-SESSION-EVIDENCE-NON-DURABLE",
            "message": "session evidence cannot authorize durable host start/completion gates",
            "severity": "informational",
        }, *semantic_findings],
        "repository": repository,
        "schema_version": 2,
        "dependency_attested_tasks_in_current_session": sorted(dependency_attested_tasks),
        "implementation_ready_tasks_in_current_session": sorted(started_tasks),
        "implementation_completed_tasks_in_current_session": sorted(completed_tasks),
        "state": {
            "tasks": task_state,
            "features": {
                feature_id: {
                    "tasks": {
                        task_id: task_state[task_id]
                        for task_id in (str(task["id"]) for task in inventory[feature_id]["tasks"])
                        if task_id in task_state
                    },
                    "completed_in_current_session": feature_id in completed_features,
                }
                for feature_id in sorted(features)
            },
            "implementation_ready_tasks_in_current_session": sorted(started_tasks),
            "implementation_completed_tasks_in_current_session": sorted(completed_tasks),
            "dependency_attested_tasks_in_current_session": sorted(dependency_attested_tasks),
            "task_start_in_current_session": sorted(started_tasks),
            "task_completion_in_current_session": sorted(completed_tasks),
        },
        "session_completed_features": sorted(completed_features),
    }


def write_session_output_exclusive(path: Path, value: object) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as output:
            output.write(stable(value))
    except OSError as error:
        raise engine.PrototypeError(f"cannot create session evidence output: {error}") from error


def _session_owner_uid() -> int:
    return os.geteuid() if hasattr(os, "geteuid") else os.getuid()


def _secure_session_parent(path: Path) -> tuple[int, str]:
    """Open a session-evidence parent without following any path component."""
    # macOS exposes the temporary root through the /var compatibility symlink;
    # use its canonical directory for descriptor traversal after the caller's
    # no-symlink checks have run.
    original = path.absolute()
    cursor = original
    while cursor != cursor.parent:
        try:
            if cursor.is_symlink() and cursor != Path("/var"):
                raise engine.PrototypeError("session evidence path may not use symlinked ancestors")
        except OSError as error:
            raise engine.PrototypeError(f"session evidence path is unsafe: {error}") from error
        cursor = cursor.parent
    lexical = Path(os.path.realpath(path))
    temp_root = Path(tempfile.gettempdir()).resolve()
    try:
        relative = lexical.relative_to(temp_root)
    except ValueError as error:
        raise engine.PrototypeError("session evidence must be under the OS temporary root") from error
    if len(relative.parts) < 2 or any(part in {"", ".", ".."} for part in relative.parts):
        raise engine.PrototypeError("session evidence parent path is unsafe")
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptors: list[int] = []
    current: int | None = None
    result: int | None = None
    try:
        current = os.open(temp_root, flags)
        descriptors.append(current)
        owner = _session_owner_uid()
        for segment in relative.parts[:-1]:
            child = os.open(segment, flags, dir_fd=current)
            metadata = os.fstat(child)
            if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != owner or stat.S_IMODE(metadata.st_mode) != 0o700:
                os.close(child)
                raise engine.PrototypeError("session evidence directories must be owner-only mode 0700")
            descriptors.append(child)
            current = child
        result = current
        return result, relative.parts[-1]
    except OSError as error:
        raise engine.PrototypeError(f"session evidence parent path is unsafe: {error}") from error
    finally:
        # The returned descriptor is owned by the caller; all ancestors are
        # closed here. On an error every opened descriptor is closed.
        to_close = descriptors[:-1] if result is not None else descriptors
        for descriptor in to_close:
            os.close(descriptor)


def _secure_session_file(parent: int, name: str, *, write: bool = False) -> int:
    flags = (os.O_RDWR if write else os.O_RDONLY) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(name, flags, dir_fd=parent)
        metadata = os.fstat(descriptor)
        owner = _session_owner_uid()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != owner or stat.S_IMODE(metadata.st_mode) != 0o600:
            os.close(descriptor)
            raise engine.PrototypeError("session evidence file and lock must be owner-only regular files mode 0600")
        return descriptor
    except OSError as error:
        raise engine.PrototypeError(f"session evidence file is unsafe: {error}") from error


def _session_json_bytes(data: bytes, label: str) -> dict[str, Any]:
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=engine._reject_duplicate_keys)
    except (UnicodeError, json.JSONDecodeError, engine.PrototypeError) as error:
        raise engine.PrototypeError(f"cannot read {label}: {error}") from error
    if not isinstance(value, dict):
        raise engine.PrototypeError(f"{label} top level must be an object")
    return value


def _read_session_event_file(path: Path) -> bytes:
    descriptor: int | None = None
    try:
        cursor = path.absolute()
        while cursor != cursor.parent:
            if cursor.is_symlink() and cursor != Path("/var"):
                raise engine.PrototypeError("session event path may not use symlinked ancestors")
            cursor = cursor.parent
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        metadata = os.fstat(descriptor)
        owner = _session_owner_uid()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != owner or stat.S_IMODE(metadata.st_mode) != 0o600:
            raise engine.PrototypeError("session event file must be an owner-only regular file mode 0600")
        chunks: list[bytes] = []
        while True:
            chunk = os.read(descriptor, 1024 * 1024)
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)
    except OSError as error:
        raise engine.PrototypeError(f"session event file is unsafe: {error}") from error
    finally:
        if descriptor is not None:
            os.close(descriptor)


def _session_write_temp(parent: int, name: str, data: bytes) -> str:
    temporary_name = f".{name}.{os.getpid()}.{secrets.token_hex(8)}"
    descriptor: int | None = None
    try:
        descriptor = os.open(
            temporary_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
            0o600,
            dir_fd=parent,
        )
        with os.fdopen(descriptor, "wb") as output:
            descriptor = None
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        return temporary_name
    except OSError as error:
        raise engine.PrototypeError(f"session evidence temporary write failed: {error}") from error
    finally:
        if descriptor is not None:
            os.close(descriptor)


def append_session_event(root: Path, evidence_path: Path, event: dict[str, Any], *, dry_run: bool = False) -> dict[str, Any]:
    """Append exactly one validated schema-v2 event under a persistent lock."""
    _regular_temp_file(evidence_path, root)
    parent, name = _secure_session_parent(evidence_path)
    lock_name = f"{name}.lock"
    lock_descriptor: int | None = None
    temporary_names: list[str] = []
    preserved_names: set[str] = set()
    replaced = False
    original_bytes = b""
    try:
        try:
            lock_descriptor = os.open(
                lock_name,
                os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0),
                0o600,
                dir_fd=parent,
            )
            metadata = os.fstat(lock_descriptor)
            owner = _session_owner_uid()
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != owner or stat.S_IMODE(metadata.st_mode) != 0o600:
                raise engine.PrototypeError("session evidence lock must be an owner-only regular file mode 0600")
            fcntl.flock(lock_descriptor, fcntl.LOCK_EX)
        except OSError as error:
            raise engine.PrototypeError(f"session evidence lock is unsafe: {error}") from error

        current_descriptor = _secure_session_file(parent, name)
        try:
            chunks: list[bytes] = []
            while True:
                chunk = os.read(current_descriptor, 1024 * 1024)
                if not chunk:
                    break
                chunks.append(chunk)
            original_bytes = b"".join(chunks)
        finally:
            os.close(current_descriptor)
        current = _session_json_bytes(original_bytes, "current session evidence")
        if current.get("schema_version") != 2:
            raise engine.PrototypeError("append-session-event accepts schema v2 only")
        current_events = current.get("events")
        if not isinstance(current_events, list) or not current_events:
            raise engine.PrototypeError("current session evidence events must be a non-empty array")
        if not isinstance(event, dict):
            raise engine.PrototypeError("session event must be an object")
        if "workflow_sequence" not in event or not isinstance(event["workflow_sequence"], int) or isinstance(event["workflow_sequence"], bool):
            raise engine.PrototypeError("session event workflow_sequence must be an integer")
        current_sequence = current_events[-1].get("workflow_sequence", len(current_events))
        if not isinstance(current_sequence, int) or isinstance(current_sequence, bool) or event["workflow_sequence"] != current_sequence + 1:
            raise engine.PrototypeError("session event workflow_sequence must append current+1")
        candidate = dict(current)
        candidate["events"] = [*current_events, event]
        candidate_bytes = stable(candidate).encode("utf-8")
        validation_name = _session_write_temp(parent, name, candidate_bytes)
        temporary_names.append(validation_name)
        validation_path = evidence_path.absolute().parent / validation_name
        try:
            session_evidence_status_v2(root.resolve(), validation_path)
        except (SessionGateNotSatisfied, engine.PrototypeError) as error:
            raise engine.PrototypeError(f"candidate session evidence is invalid: {error}") from error
        if dry_run:
            return {"changed": False, "event_id": event.get("id"), "workflow_sequence": event["workflow_sequence"]}

        rollback_name = _session_write_temp(parent, f"{name}.rollback", original_bytes)
        recovery_name = _session_write_temp(parent, f"{name}.recovery", original_bytes)
        temporary_names.extend((rollback_name, recovery_name))
        try:
            os.replace(validation_name, name, src_dir_fd=parent, dst_dir_fd=parent)
            replaced = True
            os.fsync(parent)
        except OSError as error:
            if replaced:
                try:
                    os.replace(rollback_name, name, src_dir_fd=parent, dst_dir_fd=parent)
                    os.fsync(parent)
                except OSError as rollback_error:
                    preserved_names.update((rollback_name, recovery_name))
                    raise engine.PrototypeError(
                        "CRITICAL: session evidence durability is indeterminate; "
                        f"recovery artifacts retained: {rollback_name}, {recovery_name}; "
                        f"replace_error={error}; rollback_error={rollback_error}"
                    ) from rollback_error
                replaced = False
                raise engine.PrototypeError(f"session evidence atomic replace failed; original bytes restored: {error}") from error
            raise engine.PrototypeError(f"session evidence atomic replace failed before replacement: {error}") from error
        temporary_names.remove(validation_name)
        return {"changed": True, "event_id": event["id"], "workflow_sequence": event["workflow_sequence"]}
    finally:
        for temporary_name in temporary_names:
            if temporary_name in preserved_names:
                continue
            try:
                os.unlink(temporary_name, dir_fd=parent)
            except FileNotFoundError:
                pass
            except OSError:
                pass
        if lock_descriptor is not None:
            try:
                fcntl.flock(lock_descriptor, fcntl.LOCK_UN)
            finally:
                os.close(lock_descriptor)
        os.close(parent)


def open_discussion_lock(root: Path, feature_id: str, topic_id: str) -> BinaryIO:
    directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    directories: list[int] = []
    lock_descriptor: int | None = None
    try:
        current = os.open(documents_root(root), directory_flags)
        directories.append(current)
        for segment in (".ai", "workflow", "locks", "discussion-views", feature_id):
            try:
                child = os.open(segment, directory_flags, dir_fd=current)
            except FileNotFoundError:
                os.mkdir(segment, 0o700, dir_fd=current)
                child = os.open(segment, directory_flags, dir_fd=current)
            directories.append(child)
            current = child
        lock_descriptor = os.open(
            f"{topic_id}.lock",
            os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0),
            0o600,
            dir_fd=current,
        )
        lock = os.fdopen(lock_descriptor, "a+b")
        lock_descriptor = None
        return lock
    except OSError as exc:
        raise engine.PrototypeError(f"discussion lock path is unsafe: {exc}") from exc
    finally:
        if lock_descriptor is not None:
            os.close(lock_descriptor)
        for descriptor in reversed(directories):
            os.close(descriptor)


def open_discussion_directory(root: Path, feature_id: str, topic_id: str) -> int:
    directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    current: int | None = None
    try:
        current = os.open(documents_root(root), directory_flags)
        for segment in ("discussion-views", feature_id, topic_id):
            child = os.open(segment, directory_flags, dir_fd=current)
            os.close(current)
            current = child
        result = current
        current = None
        return result
    except OSError as exc:
        raise engine.PrototypeError(f"discussion directory path is unsafe: {exc}") from exc
    finally:
        if current is not None:
            os.close(current)


def write_discussion_manifest(root: Path, path: Path, value: object, feature_id: str, topic_id: str) -> None:
    try:
        _write_discussion_manifest(root, path, value, feature_id, topic_id)
    except OSError as exc:
        raise engine.PrototypeError(f"discussion manifest write failed: {exc}") from exc


def _write_discussion_manifest(root: Path, path: Path, value: object, feature_id: str, topic_id: str) -> None:
    rendered = stable(value).encode()
    with open_discussion_lock(root, feature_id, topic_id) as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        directory_descriptor = open_discussion_directory(root, feature_id, topic_id)
        temporary_name = f".{path.name}.{os.getpid()}.{secrets.token_hex(8)}"
        try:
            try:
                existing_descriptor = os.open(path.name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=directory_descriptor)
            except FileNotFoundError:
                existing_descriptor = None
            if existing_descriptor is not None:
                with os.fdopen(existing_descriptor, "rb") as existing:
                    if existing.read() == rendered:
                        return
            temporary_descriptor = os.open(
                temporary_name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o600,
                dir_fd=directory_descriptor,
            )
            with os.fdopen(temporary_descriptor, "wb") as temporary:
                temporary.write(rendered)
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_name, path.name, src_dir_fd=directory_descriptor, dst_dir_fd=directory_descriptor)
            os.fsync(directory_descriptor)
        finally:
            try:
                os.unlink(temporary_name, dir_fd=directory_descriptor)
            except FileNotFoundError:
                pass
            os.close(directory_descriptor)
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


class DiscussionHTMLInspector(HTMLParser):
    ALLOWED_TAGS = {
        "a", "aside", "b", "body", "br", "button", "caption", "code", "col", "colgroup", "dd", "details",
        "div", "dl", "dt", "em", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "head", "header",
        "hr", "html", "i", "input", "label", "li", "main", "meta", "nav", "ol", "p", "pre", "section",
        "small", "span", "strong", "style", "summary", "table", "tbody", "td", "textarea", "tfoot", "th",
        "thead", "title", "tr", "ul",
    }
    VOID_TAGS = {"br", "col", "hr", "input", "meta"}
    GLOBAL_ATTRIBUTES = {"class", "dir", "hidden", "id", "lang", "role", "style", "tabindex", "title"}
    TAG_ATTRIBUTES = {
        "a": {"href"},
        "button": {"disabled", "type"},
        "col": {"span"},
        "input": {"checked", "disabled", "placeholder", "readonly", "type", "value"},
        "label": {"for"},
        "meta": {"charset", "content", "http-equiv", "name"},
        "td": {"colspan", "rowspan"},
        "textarea": {"cols", "disabled", "placeholder", "readonly", "rows"},
        "th": {"colspan", "rowspan", "scope"},
    }
    REQUIRED_CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'"

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.errors: list[str] = []
        self.seen = {"body": 0, "head": 0, "html": 0}
        self.stack: list[str] = []
        self.csp_count = 0
        self.style_before_csp = False

    @staticmethod
    def css_errors(value: str) -> list[str]:
        if re.search(r"(?is)@import\b|url\s*\(|(?:image|image-set|cross-fade)\s*\(|\\", value):
            return ["CSS resource-producing syntax is not allowed"]
        return []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        normalized = tag.lower()
        parent = self.stack[-1] if self.stack else None
        if normalized not in self.VOID_TAGS:
            self.stack.append(normalized)
        if normalized in self.seen:
            self.seen[normalized] += 1
        if normalized not in self.ALLOWED_TAGS:
            self.errors.append(f"{normalized} element is not allowed in a static discussion view")
        names = [name.lower() for name, _ in attrs]
        if len(names) != len(set(names)):
            self.errors.append(f"{normalized} has duplicate attributes")
        attributes = {name.lower(): value for name, value in attrs}
        allowed = self.GLOBAL_ATTRIBUTES | self.TAG_ATTRIBUTES.get(normalized, set())
        for name, value in attributes.items():
            if name not in allowed and not re.fullmatch(r"(?:aria|data)-[a-z0-9-]+", name):
                self.errors.append(f"{normalized}[{name}] is not allowed")
            if name == "style" and value:
                self.errors.extend(self.css_errors(value))
        if normalized == "style" and self.csp_count == 0:
            self.style_before_csp = True
        if normalized in {"meta", "style", "title"} and parent != "head":
            self.errors.append(f"{normalized} must be a direct child of head")
        if normalized == "meta":
            http_equiv = (attributes.get("http-equiv") or "").strip().lower()
            if http_equiv:
                content = (attributes.get("content") or "").strip()
                if http_equiv != "content-security-policy" or content != self.REQUIRED_CSP:
                    self.errors.append("only the required static Content-Security-Policy meta is allowed")
                else:
                    self.csp_count += 1
        if normalized == "button" and (attributes.get("type") or "button").lower() != "button":
            self.errors.append("button type must be button")
        if normalized == "a" and not (attributes.get("href") or "").startswith("#"):
            self.errors.append("anchor href must be an in-document fragment")
        if normalized == "input" and (attributes.get("type") or "text").lower() not in {"checkbox", "radio", "text"}:
            self.errors.append("input type must be static text, checkbox, or radio")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        normalized = tag.lower()
        if self.stack and self.stack[-1] == normalized:
            self.stack.pop()
        elif normalized in self.stack:
            self.stack.remove(normalized)

    def handle_data(self, data: str) -> None:
        if self.stack and self.stack[-1] == "style":
            self.errors.extend(self.css_errors(data))


def discussion_view_directory(root: Path, feature_id: str, topic_id: str) -> Path:
    if FEATURE_ID.fullmatch(feature_id) is None:
        raise engine.PrototypeError(f"invalid discussion feature ID: {feature_id}")
    if DISCUSSION_TOPIC.fullmatch(topic_id) is None:
        raise engine.PrototypeError(f"invalid discussion topic ID: {topic_id}")
    return documents_root(root) / "discussion-views" / feature_id / topic_id


def valid_discussion_feature(root: Path, feature_id: str) -> bool:
    feature_root = documents_root(root) / "features" / feature_id
    required = (feature_root / "requirements.md", feature_root / "design.md")
    return (
        FEATURE_ID.fullmatch(feature_id) is not None
        and feature_root.is_dir()
        and not feature_root.is_symlink()
        and all(path.is_file() and not path.is_symlink() for path in required)
    )


def validate_discussion_html_text(text: str) -> list[str]:
    errors: list[str] = []
    if not re.match(r"(?is)^\s*<!doctype\s+html\b", text):
        errors.append("HTML5 doctype is required")
    if "\x00" in text:
        errors.append("NUL is not allowed")
    inspector = DiscussionHTMLInspector()
    try:
        inspector.feed(text)
        inspector.close()
    except Exception as exc:  # HTMLParser exposes parser failures as implementation-specific exceptions.
        errors.append(f"HTML parse failed: {exc}")
    errors.extend(inspector.errors)
    for required, count in inspector.seen.items():
        if count != 1:
            errors.append(f"exactly one {required} element is required")
    if inspector.csp_count != 1:
        errors.append("exactly one required static Content-Security-Policy meta is required")
    if inspector.style_before_csp:
        errors.append("Content-Security-Policy meta must precede style")
    return sorted(set(errors))


def regular_file_snapshot(path: Path) -> tuple[str, bytes]:
    descriptor: int | None = None
    try:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise engine.PrototypeError(f"path is not a regular file: {path}")
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = None
            data = stream.read()
        return "sha256:" + hashlib.sha256(data).hexdigest(), data
    except OSError as exc:
        raise engine.PrototypeError(f"file snapshot failed: {path}: {exc}") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)


def repository_file_snapshot(root: Path, relative: str) -> tuple[str, bytes]:
    candidate = Path(relative)
    if candidate.is_absolute() or not candidate.parts or any(part in {"", ".", ".."} for part in candidate.parts):
        raise engine.PrototypeError(f"invalid repository file path: {relative}")
    directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    directories: list[int] = []
    file_descriptor: int | None = None
    try:
        current = os.open(root, directory_flags)
        directories.append(current)
        for segment in candidate.parts[:-1]:
            child = os.open(segment, directory_flags, dir_fd=current)
            directories.append(child)
            current = child
        file_descriptor = os.open(candidate.parts[-1], os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=current)
        metadata = os.fstat(file_descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise engine.PrototypeError(f"path is not a regular file: {relative}")
        with os.fdopen(file_descriptor, "rb") as stream:
            file_descriptor = None
            data = stream.read()
        return "sha256:" + hashlib.sha256(data).hexdigest(), data
    except OSError as exc:
        raise engine.PrototypeError(f"repository file snapshot failed: {relative}: {exc}") from exc
    finally:
        if file_descriptor is not None:
            os.close(file_descriptor)
        for descriptor in reversed(directories):
            os.close(descriptor)


def discussion_html_snapshot(path: Path) -> tuple[str, list[str]]:
    try:
        html_digest, data = regular_file_snapshot(path)
        text = data.decode("utf-8")
        return html_digest, validate_discussion_html_text(text)
    except (engine.PrototypeError, UnicodeError) as exc:
        return "", [f"HTML is not readable UTF-8: {exc}"]


def discussion_html_repository_snapshot(root: Path, relative: str) -> tuple[str, list[str]]:
    try:
        html_digest, data = repository_file_snapshot(root, relative)
        return html_digest, validate_discussion_html_text(data.decode("utf-8"))
    except (engine.PrototypeError, UnicodeError) as exc:
        return "", [f"HTML is not readable UTF-8: {exc}"]


def validate_discussion_html(path: Path) -> list[str]:
    return discussion_html_snapshot(path)[1]


def register_discussion_view(root: Path, feature_id: str, topic_id: str, sources: list[str]) -> Path:
    requested_root = root.resolve()
    root = discussion_repository_root(requested_root)
    if root != requested_root:
        raise engine.PrototypeError("register-discussion-view requires the repository root, not the documents directory")
    if not valid_discussion_feature(root, feature_id):
        raise engine.PrototypeError(f"discussion feature has no canonical requirements/design: {feature_id}")
    directory = discussion_view_directory(root, feature_id, topic_id)
    html = directory / "index.html"
    documents = documents_root(root)
    for path in (documents / "discussion-views", directory.parent, directory, html):
        if path.is_symlink():
            raise engine.PrototypeError(f"discussion path must not be a symlink: {path.relative_to(root)}")
    if not html.is_file():
        raise engine.PrototypeError(f"discussion HTML is missing: {html.relative_to(root)}")
    html_relative = html.relative_to(root).as_posix()
    html_digest, html_errors = discussion_html_repository_snapshot(root, html_relative)
    if html_errors:
        raise engine.PrototypeError("discussion HTML is invalid: " + "; ".join(html_errors))
    if not sources or len(sources) != len(set(sources)):
        raise engine.PrototypeError("discussion source paths must be non-empty and unique")
    allowed = canonical_scope(root, feature_id)
    source_digests: dict[str, str] = {}
    for source in sources:
        target = engine.safe_path(root, source)
        relative = target.relative_to(root).as_posix()
        if relative not in allowed or not target.is_file():
            raise engine.PrototypeError(f"discussion source is not canonical Feature input: {source}")
        source_digests[relative] = repository_file_snapshot(root, relative)[0]
    feature_prefix = f"documents/features/{feature_id}/"
    if not any(relative.startswith(feature_prefix) for relative in source_digests):
        raise engine.PrototypeError("discussion view requires at least one Feature-local canonical source")
    manifest = {
        "feature_id": feature_id,
        "html_digest": html_digest,
        "html_path": html_relative,
        "owner_skill": DISCUSSION_OWNER_SKILL,
        "schema_version": 1,
        "source_digests": source_digests,
        "topic_id": topic_id,
    }
    manifest_path = directory / "manifest.json"
    write_discussion_manifest(root, manifest_path, manifest, feature_id, topic_id)
    return manifest_path


def scan_discussion_views(root: Path, feature_ids: set[str]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    root = discussion_repository_root(root)
    base = documents_root(root) / "discussion-views"
    states: list[dict[str, str]] = []
    findings: list[dict[str, str]] = []
    if not base.exists():
        return states, findings
    if base.is_symlink() or not base.is_dir():
        return states, [{"code": "WF-PROJECT-DISCUSSION-VIEW-MALFORMED", "message": base.relative_to(root).as_posix(), "severity": "repairable"}]

    for feature_path in sorted(base.iterdir()):
        feature_id = feature_path.name
        if feature_path.is_symlink() or not feature_path.is_dir() or FEATURE_ID.fullmatch(feature_id) is None:
            findings.append({"code": "WF-PROJECT-DISCUSSION-VIEW-MALFORMED", "message": feature_path.relative_to(root).as_posix(), "severity": "repairable"})
            continue
        for topic_path in sorted(feature_path.iterdir()):
            topic_id = topic_path.name
            label = topic_path.relative_to(root).as_posix()
            state = "current"
            code: str | None = None
            if topic_path.is_symlink() or not topic_path.is_dir() or DISCUSSION_TOPIC.fullmatch(topic_id) is None:
                state, code = "malformed", "WF-PROJECT-DISCUSSION-VIEW-MALFORMED"
            elif feature_id not in feature_ids or not valid_discussion_feature(root, feature_id):
                state, code = "orphan", "WF-PROJECT-DISCUSSION-VIEW-ORPHAN"
            else:
                expected_files = {"index.html", "manifest.json"}
                entries = list(topic_path.iterdir())
                actual_files = {path.name for path in entries if path.is_file()}
                unexpected = actual_files - expected_files
                html = topic_path / "index.html"
                manifest_path = topic_path / "manifest.json"
                if unexpected or any(path.is_dir() or path.is_symlink() for path in entries) or not html.is_file():
                    state, code = "malformed", "WF-PROJECT-DISCUSSION-VIEW-MALFORMED"
                elif not manifest_path.is_file():
                    state, code = "unregistered", "WF-PROJECT-DISCUSSION-VIEW-UNREGISTERED"
                else:
                    try:
                        manifest = engine.load_json(manifest_path)
                        required = {"feature_id", "html_digest", "html_path", "owner_skill", "schema_version", "source_digests", "topic_id"}
                        source_digests = manifest.get("source_digests")
                        expected_html_path = html.relative_to(root).as_posix()
                        if (
                            set(manifest) != required
                            or manifest.get("schema_version") != 1
                            or manifest.get("feature_id") != feature_id
                            or manifest.get("topic_id") != topic_id
                            or manifest.get("owner_skill") != DISCUSSION_OWNER_SKILL
                            or manifest.get("html_path") != expected_html_path
                            or not isinstance(manifest.get("html_digest"), str)
                            or SHA256.fullmatch(str(manifest.get("html_digest"))) is None
                            or not isinstance(source_digests, dict)
                            or not source_digests
                            or not all(isinstance(path, str) and isinstance(value, str) and SHA256.fullmatch(value) for path, value in source_digests.items())
                            or not any(path.startswith(f"documents/features/{feature_id}/") for path in source_digests)
                        ):
                            raise engine.PrototypeError("invalid discussion manifest shape")
                        allowed = canonical_scope(root, feature_id)
                        current_html_digest, html_errors = discussion_html_repository_snapshot(root, expected_html_path)
                        stale = manifest["html_digest"] != current_html_digest
                        for relative, expected_digest in source_digests.items():
                            target = engine.safe_path(root, relative)
                            if relative not in allowed or not target.is_file() or repository_file_snapshot(root, relative)[0] != expected_digest:
                                stale = True
                        if html_errors:
                            state, code = "malformed", "WF-PROJECT-DISCUSSION-VIEW-MALFORMED"
                        elif stale:
                            state, code = "stale", "WF-PROJECT-DISCUSSION-VIEW-STALE"
                    except (engine.PrototypeError, KeyError, TypeError, OSError):
                        state, code = "malformed", "WF-PROJECT-DISCUSSION-VIEW-MALFORMED"
            states.append({
                "feature_id": feature_id,
                "path": label,
                "state": state,
                "topic_id": topic_id,
            })
            if code:
                findings.append({"code": code, "message": label, "severity": "repairable"})
    return states, findings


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
    for path in (feature_root / "requirements.md", feature_root / "design.md"):
        if path.is_file() and not path.is_symlink():
            paths.add(path.relative_to(root).as_posix())
    for directory in (feature_root / "design", feature_root / "decisions"):
        if not directory.is_dir() or directory.is_symlink():
            continue
        paths.update(
            path.relative_to(root).as_posix()
            for path in directory.rglob("*.md")
            if path.is_file() and not path.is_symlink() and not path.name.endswith(".lock")
        )
    return paths


def reject_discussion_receipt_paths(root: Path, paths: list[str], context: str) -> None:
    discussion_root = (documents_root(root) / "discussion-views").resolve()
    for relative in paths:
        if Path(relative).is_absolute():
            continue
        target = engine.safe_path(root, relative)
        if target == discussion_root or discussion_root in target.parents:
            raise engine.PrototypeError(f"discussion view cannot be {context}: {relative}")


def validate_checkpoint_raw_paths(root: Path, paths: list[str]) -> None:
    """Keep checkpoint raw captures outside the repository subject scope.

    Checkpoint captures are event-bound evidence in the OS temporary area.  They
    must not be interpreted as repository paths (or accidentally become receipt
    subject members).  Relative paths remain rejected through the regular path
    guard so the discussion-view and receipt protections are unchanged.
    """
    temporary_root = Path(tempfile.gettempdir()).resolve()
    repository_root = root.resolve()
    for path in paths:
        candidate = Path(path)
        if not candidate.is_absolute():
            reject_discussion_receipt_paths(root, [path], "checkpoint evidence")
            raise engine.PrototypeError("checkpoint raw evidence paths must be absolute OS temporary files")
        resolved = candidate.resolve(strict=False)
        if resolved == repository_root or repository_root in resolved.parents:
            raise engine.PrototypeError(f"checkpoint raw evidence cannot be inside the repository: {path}")
        if resolved == temporary_root or temporary_root not in resolved.parents:
            raise engine.PrototypeError(f"checkpoint raw evidence must be under the OS temporary root: {path}")


def validate_verification_raw_paths(root: Path, paths: list[str]) -> None:
    """Validate verification captures without allowing repository raw files to be hidden."""
    temporary_root = Path(tempfile.gettempdir()).resolve()
    for raw_path in paths:
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            # Relative paths are retained for the legacy fixture/receipt format;
            # host clean-status still rejects an untracked repository capture.
            engine.safe_path(root, raw_path)
            continue
        resolved = candidate.resolve()
        if resolved == temporary_root or temporary_root not in resolved.parents:
            raise engine.PrototypeError(f"verification raw evidence must be under the OS temporary root: {raw_path}")
        if candidate.is_symlink() or not candidate.is_file():
            raise engine.PrototypeError("verification raw evidence must be a regular file")
        parent = candidate.parent
        while parent != temporary_root:
            if parent == parent.parent or parent.is_symlink() or stat.S_IMODE(parent.stat().st_mode) != 0o700:
                raise engine.PrototypeError("verification raw evidence parent owner/mode is invalid")
            parent = parent.parent
        if stat.S_IMODE(candidate.stat().st_mode) != 0o600 or candidate.stat().st_uid != os.getuid():
            raise engine.PrototypeError("verification raw evidence owner/mode is invalid")


def validate_host_checkpoint_identity(
    ledger: dict[str, dict[str, object]],
    event: dict[str, object],
) -> None:
    """Require checkpoint reviewers to be independent from every other stage."""
    feature_id = event_feature(event)
    subject_id = str(event.get("subject_id"))
    identities: dict[str, str] = {}

    for event_type in (
        "feature-design",
        "feature-assurance-provenance",
        "feature-assurance-implementability",
        "human-approval",
    ):
        candidate = engine.current_event(ledger, event_type, feature_id)
        if candidate is not None and isinstance(candidate.get("identity"), str):
            identities[event_type] = str(candidate["identity"])

    for event_type in (
        "checkpoint-verification",
        "checkpoint-conformance",
        "preflight",
        "implementation",
        "verification",
        "conformance",
    ):
        candidate = engine.current_event(ledger, event_type, subject_id)
        if candidate is not None and isinstance(candidate.get("identity"), str):
            identities[event_type] = str(candidate["identity"])

    identity = event.get("identity")
    if not isinstance(identity, str) or not identity:
        raise engine.PrototypeError("checkpoint identity is missing")
    collisions = sorted(label for label, value in identities.items() if label != event.get("type") and value == identity)
    if collisions:
        raise engine.PrototypeError(
            "checkpoint identity must be independent from " + ", ".join(collisions)
        )


def validate_host_checkpoint_event(
    root: Path,
    ledger: dict[str, dict[str, object]],
    event: dict[str, object],
    *,
    allow_advanced_head: bool = False,
) -> None:
    """Validate the durable host-ledger checkpoint verification boundary.

    A checkpoint receipt is allowed to refer to a temporary raw capture, but the
    capture remains bound to the active session and the current repository.  The
    conformance event only references this verification; it never owns another
    raw capture.
    """
    if event.get("type") != "checkpoint-verification":
        return
    validate_host_checkpoint_identity(ledger, event)
    feature_id = event_feature(event)
    subject_id = str(event.get("subject_id"))
    observed_revision = event.get("observed_revision")
    session_id = event.get("session_id")
    canonical_digest = event.get("canonical_digest")
    handoff_digest = event.get("handoff_digest")
    if not all(isinstance(value, str) and value for value in (observed_revision, session_id, canonical_digest, handoff_digest)):
        raise engine.PrototypeError("checkpoint-verification requires session/revision/canonical/handoff bindings")
    if os.environ.get("CODEX_SESSION_ID") != session_id:
        raise engine.PrototypeError("checkpoint verification session is not active")
    if _run_git(root, "rev-parse", "--verify", f"{observed_revision}^{{commit}}") != observed_revision or (not allow_advanced_head and _run_git(root, "rev-parse", "HEAD") != observed_revision):
        raise engine.PrototypeError("checkpoint verification revision is not the current repository HEAD")
    if allow_advanced_head and _run_git(root, "rev-parse", "HEAD") != observed_revision:
        if subprocess.run(["git", "merge-base", "--is-ancestor", observed_revision, _run_git(root, "rev-parse", "HEAD")], cwd=root, capture_output=True, check=False).returncode != 0:
            raise engine.PrototypeError("checkpoint verification revision is not an ancestor of the repository HEAD")
    try:
        require_host_clean_status(root, ledger)
    except SessionGateNotSatisfied as error:
        raise engine.PrototypeError("checkpoint verification requires a clean repository") from error
    if canonical_digest != engine.subject_digest(root, sorted(canonical_scope(root, feature_id))):
        raise engine.PrototypeError("checkpoint verification canonical digest is stale")
    handoff_path = documents_root(root) / "features" / feature_id / "implementation-handoff.json"
    if not handoff_path.is_file() or digest(handoff_path) != handoff_digest:
        raise engine.PrototypeError("checkpoint verification handoff digest is stale")
    approval = engine.current_event(ledger, "human-approval", feature_id)
    if approval is None or approval.get("id") != event.get("approval_event_id") or approval.get("outcome") != "approved":
        raise engine.PrototypeError("checkpoint verification approval is not current")
    if not valid_current_receipt(root, ledger, "human-approval", feature_id):
        raise engine.PrototypeError("checkpoint verification approval receipt is not current")
    binding = {
        "canonical_digest": canonical_digest,
        "checkpoint_revision": observed_revision,
        "feature_id": feature_id,
        "handoff_digest": handoff_digest,
        "profile": "checkpoint-verification",
        "subject_id": subject_id,
    }
    synthetic = {
        "evidence": event.get("evidence"),
        "outcome": event.get("outcome"),
        "tool_version": event.get("tool_version"),
    }
    _validate_session_v2_raw(
        root,
        str(session_id),
        None,
        synthetic,
        expected_revision=str(observed_revision),
        expected_binding=binding,
        allow_receipt_files=True,
    )


def validate_host_checkpoint_conformance_event(
    root: Path,
    ledger: dict[str, dict[str, object]],
    event: dict[str, object],
    *,
    allow_advanced_head: bool = False,
) -> None:
    """Require conformance to consume the current verification, without raw ownership."""
    if event.get("type") != "checkpoint-conformance":
        return
    validate_host_checkpoint_identity(ledger, event)
    feature_id = event_feature(event)
    current_verification = engine.current_event(ledger, "checkpoint-verification", str(event.get("subject_id")))
    current_conformance = engine.current_event(ledger, "checkpoint-conformance", str(event.get("subject_id")))
    if current_verification is None or current_conformance is None or current_conformance.get("id") != event.get("id"):
        raise engine.PrototypeError("checkpoint-conformance is not the current pair member")
    if event.get("checkpoint_verification_event_id") != current_verification.get("id"):
        raise engine.PrototypeError("checkpoint-conformance references a superseded checkpoint verification")
    approval = engine.current_event(ledger, "human-approval", feature_id)
    if (
        approval is None
        or event.get("approval_event_id") != approval.get("id")
        or current_verification.get("approval_event_id") != approval.get("id")
    ):
        raise engine.PrototypeError("checkpoint-conformance approval is not the current verification approval")
    if event.get("identity") == current_verification.get("identity"):
        raise engine.PrototypeError("checkpoint verification and conformance identities must differ")
    if any(field in event for field in ("evidence", "tool_version", "binding", "observed_revision")):
        raise engine.PrototypeError("checkpoint-conformance does not own raw verification evidence")
    validate_host_checkpoint_event(root, ledger, current_verification, allow_advanced_head=allow_advanced_head)


def valid_host_checkpoint_receipt_after_head(
    root: Path,
    ledger: dict[str, dict[str, object]],
    event_type: str,
    subject_id: str,
) -> bool:
    """Validate a checkpoint receipt without treating its pair as reusable."""
    event = engine.current_event(ledger, event_type, subject_id)
    if event is None:
        return False
    try:
        receipt = engine.load_json(receipt_path(root, event))
        engine._validate_receipt_shape(root, receipt, ledger, event_type)
        paths = sorted(project_scope(root, ledger, event))
        return receipt.get("subject", {}).get("paths") == paths and receipt.get("subject", {}).get("digest") == engine.subject_digest(root, paths)
    except (engine.PrototypeError, SessionGateNotSatisfied, KeyError, TypeError):
        return False


def referenced_receipt(root: Path, ledger: dict[str, dict[str, object]], event: dict[str, object], field: str) -> str:
    upstream = ledger.get(str(event.get(field)))
    if upstream is None:
        raise engine.PrototypeError(f"missing referenced event: {field}")
    path = receipt_path(root, upstream)
    if not path.is_file():
        raise engine.PrototypeError(f"missing upstream receipt: {path.relative_to(root)}")
    return path.relative_to(root).as_posix()


def project_scope(
    root: Path,
    ledger: dict[str, dict[str, object]],
    event: dict[str, object],
    *,
    use_effective_current: bool = True,
) -> set[str]:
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
    if event_type in {"checkpoint-verification", "checkpoint-conformance"}:
        approval = ledger.get(str(event.get("approval_event_id")))
        if approval is None:
            raise engine.PrototypeError("checkpoint event cannot resolve approval")
        scope.add(referenced_receipt(root, ledger, approval, "provenance_event_id"))
        scope.add(referenced_receipt(root, ledger, approval, "implementability_event_id"))
        scope.add(receipt_path(root, approval).relative_to(root).as_posix())
        tasks_path = documents / "features" / feature_id / "tasks.md"
        task_manifest_path = documents / "features" / feature_id / "tasks.manifest.json"
        handoff_path = documents / "features" / feature_id / "implementation-handoff.json"
        scope.update({tasks_path.relative_to(root).as_posix(), task_manifest_path.relative_to(root).as_posix(), handoff_path.relative_to(root).as_posix()})
        if event_type == "checkpoint-conformance":
            scope.add(referenced_receipt(root, ledger, event, "checkpoint_verification_event_id"))
            verification = ledger[str(event["checkpoint_verification_event_id"])]
        else:
            verification = event
        evidence = verification.get("evidence", [])
        if not isinstance(evidence, list) or not all(isinstance(item, dict) and isinstance(item.get("path"), str) for item in evidence):
            raise engine.PrototypeError("checkpoint evidence references are malformed")
        validate_checkpoint_raw_paths(root, [str(item["path"]) for item in evidence])
        # Raw capture paths deliberately do not belong to the repository receipt
        # subject.  The receipt's evidence field binds their individual digest;
        # subject.digest covers only canonical/approval repository bytes.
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
    changed_paths = [str(path) for path in implementation.get("changed_paths", [])]
    reject_discussion_receipt_paths(root, changed_paths, "an implementation receipt subject")
    base = implementation.get("base_revision")
    current = implementation.get("current_revision")
    if not isinstance(base, str) or not isinstance(current, str):
        raise engine.PrototypeError("implementation revisions are required for receipt scope")
    if engine._is_git_repository(root):
        # An ordinary attempt (head == current) and the historical side of a
        # frozen attempt only need the recorded revision to calculate their
        # receipt subject.  Full history validation is performed by the gate
        # validator; repeating it for every receipt made host status
        # needlessly expensive.  Only a frozen current scope must derive the
        # effective HEAD from the strict history validator.
        if use_effective_current and implementation.get("head_revision") != current:
            try:
                # Receipt preparation itself creates/updates receipt artifacts;
                # the host gate owns clean-worktree validation with its exact
                # status allowlist.  Keep this scope calculation read-only and
                # bypass only that duplicated status check.
                history = engine.validate_implementation_history(
                    root,
                    implementation,
                    check_clean=False,
                    require_current_head=True,
                )
                current = str(history.get("effective_current_revision", current))
            except engine.PrototypeError as error:
                raise engine.PrototypeError(f"implementation history is invalid for receipt scope: {error}") from error
        scope.update(
            path
            for _status, paths in engine._git_changed_paths(root, base, current)
            for path in paths
        )
    else:
        # The standalone workflow fixtures intentionally use logical revision
        # labels rather than a Git repository; preserve their legacy scope.
        scope.update(changed_paths)
    if event_type == "verification":
        evidence_paths = [str(item["path"]) for item in event.get("evidence", [])]
        reject_discussion_receipt_paths(root, evidence_paths, "verification evidence")
        validate_verification_raw_paths(root, evidence_paths)
        # Absolute OS-temporary captures are bound in receipt.evidence, not in
        # subject.paths; the latter must remain repository-local and digestable.
        scope.update(path for path in evidence_paths if not Path(path).is_absolute())
        return scope
    if event_type == "conformance":
        scope.add(referenced_receipt(root, ledger, event, "verification_event_id"))
        verification = ledger[str(event["verification_event_id"])]
        evidence_paths = [str(item["path"]) for item in verification.get("evidence", [])]
        reject_discussion_receipt_paths(root, evidence_paths, "verification evidence")
        validate_verification_raw_paths(root, evidence_paths)
        scope.update(path for path in evidence_paths if not Path(path).is_absolute())
        return scope
    raise engine.PrototypeError(f"unsupported project receipt event: {event_type}")


def prepare_project_receipt(root: Path, ledger_path: Path, event_id: str) -> Path:
    ledger = engine.load_event_ledger(ledger_path)
    event = ledger.get(event_id)
    if event is None or event["type"] not in engine.RECEIPT_TYPES:
        raise engine.PrototypeError(f"event cannot produce project receipt: {event_id}")
    validate_host_checkpoint_event(root, ledger, event)
    validate_host_checkpoint_conformance_event(root, ledger, event)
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
    if event["type"] in {"verification", "checkpoint-verification"}:
        receipt["evidence"] = event.get("evidence", [])
    engine._validate_receipt_shape(root, receipt, ledger)
    engine.exclusive_atomic_write_json(staging, receipt)
    return staging


def bind_project_receipt(root: Path, ledger_path: Path, event_id: str) -> Path:
    ledger = engine.load_event_ledger(ledger_path)
    event = ledger[event_id]
    validate_host_checkpoint_event(root, ledger, event)
    validate_host_checkpoint_conformance_event(root, ledger, event)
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
    validate_host_checkpoint_event(root, ledger, event)
    validate_host_checkpoint_conformance_event(root, ledger, event)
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
    staging_lock = staging.with_suffix(staging.suffix + ".lock")
    if staging_lock.exists():
        if staging_lock.is_symlink() or not staging_lock.is_file():
            raise engine.PrototypeError("staging receipt lock is not a regular file")
        staging_lock.unlink()
    return final


def valid_current_receipt(root: Path, ledger: dict[str, dict[str, object]], event_type: str, subject_id: str) -> bool:
    event = engine.current_event(ledger, event_type, subject_id)
    if event is None:
        return False
    path = receipt_path(root, event)
    try:
        validate_host_checkpoint_event(root, ledger, event)
        validate_host_checkpoint_conformance_event(root, ledger, event)
        receipt = engine.load_json(path)
        if receipt.get("schema_version") != 3:
            return False
        engine._validate_receipt_shape(root, receipt, ledger, event_type)
        expected_paths = sorted(project_scope(root, ledger, event))
        return receipt["subject"]["paths"] == expected_paths and receipt["subject"]["digest"] == engine.subject_digest(root, expected_paths)
    except (engine.PrototypeError, SessionGateNotSatisfied, KeyError, TypeError):
        return False


def current_receipt_state(
    root: Path,
    ledger: dict[str, dict[str, object]],
    event_type: str,
    subject_id: str,
) -> tuple[str, str | None, dict[str, object] | None]:
    event: dict[str, object] | None = None
    try:
        event = engine.current_event(ledger, event_type, subject_id)
        if event is None:
            return "missing", None, None
        path = receipt_path(root, event)
        validate_host_checkpoint_event(root, ledger, event)
        validate_host_checkpoint_conformance_event(root, ledger, event)
        receipt = engine.load_json(path)
        if receipt.get("schema_version") != 3:
            return "unknown", None, event
        identity, outcome = engine._validate_receipt_shape(root, receipt, ledger, event_type)
        expected_paths = sorted(project_scope(root, ledger, event))
        if receipt["subject"]["paths"] != expected_paths or receipt["subject"]["digest"] != engine.subject_digest(root, expected_paths):
            return "stale", identity, event
        return ("current" if outcome in {"pass", "approved", "not_required"} else str(outcome)), identity, event
    except engine.ReceiptSemanticStale:
        return "stale", None, event
    except (engine.PrototypeError, SessionGateNotSatisfied):
        return "unknown", None, event
    except (KeyError, TypeError):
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
        if (
            not event.get("base_revision")
            or not event.get("head_revision")
            or not event.get("current_revision")
            or event["base_revision"] == event["head_revision"]
        ):
            return "unknown"
        return "observed" if all(engine.safe_path(root, path).is_file() for path in paths) else "absent"
    except (engine.PrototypeError, KeyError, TypeError):
        return "unknown"


def _host_receipt_file(path: Path, *, label: str) -> None:
    if path.is_symlink() or not path.is_file():
        raise SessionGateNotSatisfied(f"{label} must be a regular file")
    if path.stat().st_uid != os.getuid() or stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise SessionGateNotSatisfied(f"{label} owner/mode is invalid")


def _host_receipt_lock(path: Path, *, label: str) -> None:
    if path.is_symlink() or not path.is_file():
        raise SessionGateNotSatisfied(f"{label} must be a regular file")
    if path.stat().st_uid != os.getuid() or stat.S_IMODE(path.stat().st_mode) != 0o644 or path.stat().st_size != 0:
        raise SessionGateNotSatisfied(f"{label} owner/mode/size is invalid")


def _host_receipt_stage(
    root: Path,
    ledger: dict[str, dict[str, object]],
    event: dict[str, object],
    path: Path,
) -> None:
    """Validate a current prepare/bind staging receipt without sealing it."""
    _host_receipt_file(path, label=f"staging receipt {path}")
    receipt = engine.load_json(path)
    engine._validate_receipt_shape(root, receipt, ledger, str(event["type"]))
    if receipt.get("event_id") != event.get("id") or receipt.get("kind") != event.get("type"):
        raise SessionGateNotSatisfied("staging receipt event binding is invalid")
    expected_paths = sorted(project_scope(root, ledger, event))
    if receipt.get("subject", {}).get("paths") != expected_paths:
        raise SessionGateNotSatisfied("staging receipt subject binding is stale")


def _validate_sealed_receipt_subject_history(
    root: Path,
    ledger: dict[str, dict[str, object]],
    event: dict[str, object],
    receipt: dict[str, object],
) -> None:
    """Keep superseded sealed receipt subjects bound to their own attempt.

    Current receipts are checked against the effective worktree elsewhere.  A
    superseded receipt must still be authenticated against the immutable
    implementation revision that produced it; otherwise a changed subject
    digest could be hidden by a later retry.
    """
    # The legacy project adapter also supports standalone (non-Git) fixtures
    # whose revisions are logical labels (for example ``head-001``).  There is
    # no immutable Git tree against which to bind those historical subjects;
    # applying the Git-only check here would retroactively invalidate the
    # established ordinary receipt lifecycle.
    if not engine._is_git_repository(root):
        return
    implementation_id = event.get("implementation_event_id")
    implementation = ledger.get(str(implementation_id)) if implementation_id is not None else None
    if not isinstance(implementation, dict) or implementation.get("type") != "implementation":
        return
    recorded_revision = implementation.get("current_revision")
    if not isinstance(recorded_revision, str) or not recorded_revision:
        return
    paths = receipt.get("subject", {}).get("paths") if isinstance(receipt.get("subject"), dict) else None
    if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
        raise SessionGateNotSatisfied("sealed receipt subject binding is malformed")
    expected_paths = sorted(project_scope(root, ledger, event, use_effective_current=False))
    if paths != expected_paths:
        raise SessionGateNotSatisfied("sealed receipt subject paths are not bound to their attempt")
    try:
        expected_digest = engine.subject_digest_at_revision(root, expected_paths, recorded_revision)
    except engine.PrototypeError as error:
        raise SessionGateNotSatisfied("sealed receipt subject history is unavailable") from error
    if receipt.get("subject", {}).get("digest") != expected_digest:
        raise SessionGateNotSatisfied("sealed receipt subject digest is not bound to its attempt")


def host_receipt_paths(root: Path, ledger: dict[str, dict[str, object]]) -> set[str]:
    """Validate and return exact current receipt/lock paths allowed as dirty."""
    allowed: set[str] = set()
    receipt_root = documents_root(root) / ".ai/workflow/receipts"
    expected_finals: set[Path] = set()
    current_staging: set[Path] = set()
    known_events = [event for event in ledger.values() if event.get("type") in engine.RECEIPT_TYPES]
    for event in known_events:
        final = receipt_path(root, event)
        expected_finals.add(final)
        current = engine.current_event(ledger, str(event["type"]), str(event["subject_id"]))
        if final.exists():
            _host_receipt_file(final, label=f"sealed receipt {final}")
            receipt = engine.load_json(final)
            # Lifecycle validation preserves append-only historical receipts.
            # Currentness against an effective HEAD is evaluated separately by
            # current_receipt_state; otherwise an old but authentic receipt
            # would become a global malformed artifact after a workflow-only
            # extension.
            engine._validate_receipt_shape(
                root,
                receipt,
                ledger,
                str(event["type"]),
                # Historical receipts remain bound to their recorded attempt,
                # while the latest retry must be checked against the effective
                # current HEAD.  Applying the historical mode to every event
                # incorrectly rejects a freshly captured post-head retry.
                enforce_effective_current=current is event,
            )
            if receipt.get("event_id") != event.get("id"):
                raise SessionGateNotSatisfied("sealed receipt event binding is invalid")
            # Only superseded receipts need their historical subject checked.
            # The current retry is intentionally bound to effective HEAD, so
            # comparing it with the implementation's recorded revision would
            # reject a valid post-head verification/conformance receipt.
            if current is not event:
                _validate_sealed_receipt_subject_history(root, ledger, event, receipt)
        if current is event:
            staging = receipt_path(root, event, staging=True)
            if final.exists() and staging.exists():
                raise SessionGateNotSatisfied("sealed receipt may not retain a staging JSON")
            if final.exists():
                expected_paths = sorted(project_scope(root, ledger, event))
                recorded_paths = sorted(project_scope(root, ledger, event, use_effective_current=False))
                subject = receipt.get("subject", {})
                effective_current = (
                    subject.get("paths") == expected_paths
                    and subject.get("digest") == engine.subject_digest(root, expected_paths)
                )
                implementation = ledger.get(str(event.get("implementation_event_id")))
                recorded_revision = implementation.get("current_revision") if implementation is not None else None
                recorded_stale = (
                    engine._is_git_repository(root)
                    and
                    subject.get("paths") == recorded_paths
                    and isinstance(recorded_revision, str)
                    and subject.get("digest") == engine.subject_digest_at_revision(root, recorded_paths, recorded_revision)
                )
                if not effective_current and not recorded_stale:
                    raise SessionGateNotSatisfied("sealed current receipt subject binding is stale")
            if staging.exists():
                current_staging.add(staging)
                _host_receipt_stage(root, ledger, event, staging)
    if receipt_root.is_dir():
        for directory, _subdirectories, filenames in os.walk(receipt_root, followlinks=False):
            for filename in filenames:
                candidate = Path(directory) / filename
                if candidate.name.endswith(".lock"):
                    continue
                if candidate not in expected_finals and candidate not in current_staging:
                    raise SessionGateNotSatisfied(f"unknown or unreferenced receipt path: {candidate.relative_to(root)}")
    expected_targets = expected_finals | current_staging
    for target in expected_targets:
        lock = target.with_suffix(target.suffix + ".lock")
        if lock.exists():
            if target not in expected_finals and target not in current_staging:
                raise SessionGateNotSatisfied("receipt lock target is not canonical")
            _host_receipt_lock(lock, label=f"receipt lock {lock}")
            allowed.add(lock.relative_to(root).as_posix())
        if target.exists():
            allowed.add(target.relative_to(root).as_posix())
    # A lock with no corresponding exact final/current staging target is never
    # an allowable dirty path, including locks under an otherwise known root.
    if receipt_root.is_dir():
        for directory, _subdirectories, filenames in os.walk(receipt_root, followlinks=False):
            for filename in filenames:
                if not filename.endswith(".lock"):
                    continue
                candidate = Path(directory) / filename
                target = Path(str(candidate)[:-len(".lock")])
                if target not in expected_targets:
                    raise SessionGateNotSatisfied(f"unknown or unreferenced receipt lock: {candidate.relative_to(root)}")
    return allowed


def require_host_clean_status(root: Path, ledger: dict[str, dict[str, object]]) -> None:
    result = subprocess.run(["git", "status", "--porcelain=v1"], cwd=root, capture_output=True, check=False, text=True)
    if result.returncode != 0:
        raise SessionGateNotSatisfied("host repository status is unavailable")
    allowed = host_receipt_paths(root, ledger)
    unexpected = []
    for line in result.stdout.splitlines():
        if len(line) < 4:
            unexpected.append(line)
            continue
        relative = line[3:].strip()
        candidate = root / relative.rstrip("/")
        if relative.endswith("/") and candidate.is_dir():
            descendants = {
                (Path(directory) / filename).relative_to(root).as_posix()
                for directory, _subdirectories, filenames in os.walk(candidate, followlinks=False)
                for filename in filenames
            }
            if descendants and descendants <= allowed:
                continue
        if relative not in allowed:
            unexpected.append(relative)
    if unexpected:
        raise SessionGateNotSatisfied("host frozen attempt requires a clean repository outside current workflow receipts")


def validate_host_frozen_attempt(
    root: Path,
    ledger: dict[str, dict[str, object]],
    checkpoint_revision: str,
    checkpoint_pairs: list[tuple[str, dict[str, object], dict[str, object]]],
    preflight_event: dict[str, object],
    implementation_event: dict[str, object],
) -> None:
    """Validate a checkpoint-based host attempt after HEAD has advanced."""
    revisions = [implementation_event.get(name) for name in ("base_revision", "head_revision", "current_revision")]
    if not all(isinstance(value, str) and value for value in revisions):
        raise SessionGateNotSatisfied("host frozen attempt revision evidence is incomplete")
    base, head, current = (str(value) for value in revisions)
    if base != checkpoint_revision:
        raise SessionGateNotSatisfied("host frozen attempt base revision does not match the planning checkpoint")
    for revision in (checkpoint_revision, head, current):
        if _run_git(root, "rev-parse", "--verify", f"{revision}^{{commit}}") != revision:
            raise SessionGateNotSatisfied("host frozen attempt revision is not a repository commit")
    try:
        history = engine.validate_implementation_history(
            root,
            implementation_event,
            allowed_status_paths=host_receipt_paths(root, ledger),
            require_current_head=True,
        )
    except engine.PrototypeError as error:
        raise SessionGateNotSatisfied(str(error)) from error
    repository_head = _run_git(root, "rev-parse", "HEAD")
    effective_current = str(history.get("effective_current_revision", current))
    if effective_current != repository_head:
        raise SessionGateNotSatisfied("host frozen attempt is not at the current repository HEAD")
    if subprocess.run(["git", "merge-base", "--is-ancestor", checkpoint_revision, head], cwd=root, capture_output=True, check=False).returncode != 0:
        raise SessionGateNotSatisfied("host frozen attempt head is not descended from the planning checkpoint")
    require_host_clean_status(root, ledger)
    changed = implementation_event.get("changed_paths")
    if not isinstance(changed, list) or not changed or not all(isinstance(path, str) and path for path in changed):
        raise SessionGateNotSatisfied("host frozen attempt changed_paths is malformed")
    if sorted(str(path) for path in changed) != sorted(_run_git(root, "diff", "--name-only", f"{base}..{head}").splitlines()):
        raise SessionGateNotSatisfied("host frozen attempt changed_paths does not match git diff")
    for relative in changed:
        target = engine.safe_path(root, str(relative))
        if target.is_symlink() or not target.is_file():
            raise SessionGateNotSatisfied("host frozen attempt changed path is unavailable")
    head_digests = implementation_event.get("head_blob_digests")
    current_digests = implementation_event.get("current_blob_digests")
    if not isinstance(head_digests, dict) or not isinstance(current_digests, dict) or set(head_digests) != set(changed) or set(current_digests) != set(changed):
        raise SessionGateNotSatisfied("host frozen attempt blob digests are required for every changed path")
    for relative in changed:
        head_bytes = subprocess.run(["git", "show", f"{head}:{relative}"], cwd=root, capture_output=True, check=False)
        if head_bytes.returncode != 0:
            raise SessionGateNotSatisfied("host frozen attempt changed path blob is unavailable")
        expected_digest = "sha256:" + hashlib.sha256(head_bytes.stdout).hexdigest()
        current_bytes = subprocess.run(["git", "show", f"{effective_current}:{relative}"], cwd=root, capture_output=True, check=False)
        if current_bytes.returncode != 0:
            raise SessionGateNotSatisfied("host frozen attempt changed path blob is unavailable")
        current_digest = "sha256:" + hashlib.sha256(current_bytes.stdout).hexdigest()
        if head_digests.get(relative) != expected_digest or current_digests.get(relative) != current_digest or expected_digest != current_digest:
            raise SessionGateNotSatisfied("host frozen attempt blob digest mismatch")
    preflight_order = preflight_event.get("workflow_sequence")
    implementation_order = implementation_event.get("workflow_sequence")
    if not checkpoint_pairs or not isinstance(preflight_order, int) or not isinstance(implementation_order, int) or not preflight_order < implementation_order:
        raise SessionGateNotSatisfied("host frozen attempt requires preflight before implementation")
    for dependency_task_id, checkpoint_verification, checkpoint_conformance in checkpoint_pairs:
        checkpoint_order = checkpoint_conformance.get("workflow_sequence")
        if (
            checkpoint_verification.get("observed_revision") != checkpoint_revision
            or checkpoint_conformance.get("subject_id") != dependency_task_id
            or checkpoint_conformance.get("checkpoint_verification_event_id") != checkpoint_verification.get("id")
            or not isinstance(checkpoint_order, int)
            or not checkpoint_order < preflight_order
        ):
            raise SessionGateNotSatisfied("host frozen attempt checkpoint pair ordering is invalid")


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
        if (
            engine._is_git_repository(root)
            and implementation_event is not None
            and implementation_event.get("outcome") in {"completed", "observed"}
        ):
            try:
                engine.validate_implementation_history(
                    root,
                    implementation_event,
                    allowed_status_paths=host_receipt_paths(root, ledger),
                )
            except (engine.PrototypeError, SessionGateNotSatisfied):
                # Preserve the adapter's existing status vocabulary while
                # making host and session evidence share the same strict Git
                # history policy.
                implementation_event = dict(implementation_event)
                implementation_event["_history_invalid"] = True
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
        if implementation_event is not None and implementation_event.get("_history_invalid"):
            implementation = "unknown"
    task_definition = next((task for feature in feature_inventory(root) for task in feature["tasks"] if str(task["id"]) == task_id), None)
    frozen_pairs: list[tuple[str, dict[str, object], dict[str, object]]] = []
    if isinstance(task_definition, dict) and preflight_event and implementation_event:
        preflight_order = preflight_event.get("workflow_sequence")
        task_definitions = {
            str(task["id"]): task
            for feature in feature_inventory(root)
            for task in feature["tasks"]
        }
        pending_dependencies = [str(dependency) for dependency in task_definition.get("dependencies", [])]
        visited_dependencies: set[str] = set()
        while pending_dependencies:
            dependency = pending_dependencies.pop(0)
            if dependency in visited_dependencies:
                continue
            visited_dependencies.add(dependency)
            candidate_definition = task_definitions.get(dependency)
            if isinstance(candidate_definition, dict):
                pending_dependencies.extend(str(value) for value in candidate_definition.get("dependencies", []))
            checkpoint_verification = engine.current_event(ledger, "checkpoint-verification", str(dependency))
            checkpoint_conformance = engine.current_event(ledger, "checkpoint-conformance", str(dependency))
            if not checkpoint_verification or not checkpoint_conformance or not isinstance(preflight_order, int):
                continue
            if checkpoint_conformance.get("checkpoint_verification_event_id") != checkpoint_verification.get("id"):
                continue
            if int(checkpoint_conformance.get("workflow_sequence", 0)) >= preflight_order:
                continue
            try:
                validate_host_checkpoint_event(root, ledger, checkpoint_verification, allow_advanced_head=True)
                validate_host_checkpoint_conformance_event(root, ledger, checkpoint_conformance, allow_advanced_head=True)
            except (engine.PrototypeError, SessionGateNotSatisfied, KeyError, TypeError):
                continue
            if not valid_host_checkpoint_receipt_after_head(root, ledger, "checkpoint-verification", str(dependency)) or not valid_host_checkpoint_receipt_after_head(root, ledger, "checkpoint-conformance", str(dependency)):
                continue
            if checkpoint_verification.get("outcome") == "pass" and checkpoint_conformance.get("outcome") == "pass":
                frozen_pairs.append((dependency, checkpoint_verification, checkpoint_conformance))
    if implementation_event and preflight_event and frozen_pairs:
        dependency_task_id, checkpoint_verification, checkpoint_conformance = frozen_pairs[0]
        checkpoint_revision = checkpoint_verification.get("observed_revision")
        current_head = None
        try:
            current_head = _run_git(root, "rev-parse", "HEAD")
        except SessionGateNotSatisfied:
            pass
        if not isinstance(checkpoint_revision, str) or current_head is None:
            raise SessionGateNotSatisfied("host frozen attempt checkpoint binding is incomplete")
        if current_head != checkpoint_revision:
            try:
                validate_host_frozen_attempt(root, ledger, checkpoint_revision, frozen_pairs, preflight_event, implementation_event)
            except (SessionGateNotSatisfied, engine.PrototypeError, KeyError, TypeError):
                # A malformed frozen attempt is an unknown implementation
                # observation, not an adapter crash.  Downstream status/check
                # must fail closed and keep the task incomplete.
                implementation = "unknown"
                frozen_pairs = []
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
        "preflight_event": preflight_event,
        "reviewers_independent": independent,
        "start_order_valid": start_order_valid,
        "verification": verification,
        "frozen_dependencies": [dependency_task_id for dependency_task_id, _verification, _conformance in frozen_pairs],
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


def subject_dependency_closure(root: Path, subject_id: str) -> set[str]:
    """Return Task/Feature IDs whose findings can block one selected subject."""
    inventory = feature_inventory(root)
    features = {str(feature["feature_id"]): feature for feature in inventory}
    tasks: dict[str, dict[str, object]] = {}
    task_features: dict[str, str] = {}
    for feature in inventory:
        feature_id = str(feature["feature_id"])
        for task in feature["tasks"]:
            task_id = str(task["id"])
            tasks[task_id] = task
            task_features[task_id] = feature_id

    selected_feature: str
    if subject_id.startswith("TASK-"):
        match = TASK_ID.fullmatch(subject_id)
        if match is None:
            return {subject_id}
        selected_feature = f"FEAT-{match.group(1)}"
        related_tasks: set[str] = set()
        pending_tasks = [subject_id]
        while pending_tasks:
            task_id = pending_tasks.pop()
            if task_id in related_tasks:
                continue
            related_tasks.add(task_id)
            task = tasks.get(task_id)
            if task is not None:
                pending_tasks.extend(str(dependency) for dependency in task.get("dependencies", []))
    elif subject_id.startswith("FEAT-"):
        if FEATURE_ID.fullmatch(subject_id) is None:
            return {subject_id}
        selected_feature = subject_id
        related_tasks = {
            str(task["id"])
            for task in features.get(selected_feature, {}).get("tasks", [])
        }
    else:
        return {subject_id}

    related_features = {selected_feature}
    pending_features = [selected_feature]
    while pending_features:
        feature_id = pending_features.pop()
        feature = features.get(feature_id)
        if feature is None:
            continue
        if feature_id != selected_feature or not subject_id.startswith("TASK-"):
            related_tasks.update(str(task["id"]) for task in feature["tasks"])
        feature_tasks = [
            tasks[task_id]
            for task_id in related_tasks
            if task_features.get(task_id) == feature_id and task_id in tasks
        ]
        for task in feature_tasks:
            for dependency in task.get("external_dependencies", []):
                if not isinstance(dependency, dict):
                    continue
                dependency_feature = str(dependency.get("feature_id"))
                if dependency_feature not in related_features:
                    related_features.add(dependency_feature)
                    pending_features.append(dependency_feature)

    return related_features | related_tasks


def finding_is_related_to_subject(root: Path, finding: dict[str, object], subject_id: str) -> bool:
    """Scope only a known, structurally parsed finding to the selected closure."""
    closure = subject_dependency_closure(root, subject_id)
    code = finding.get("code")
    if code == EXTERNAL_DEPENDENCY_FINDING_CODE:
        message = finding.get("message")
        if not isinstance(message, str):
            return True
        match = EXTERNAL_DEPENDENCY_FINDING_MESSAGE.fullmatch(message)
        if match is None:
            return True
        task_id = match.group("task")
        feature_id = match.group("feature")
        return task_id in closure or feature_id in closure
    # Semantic attempt/checkpoint state is scoped by the subject's dependency
    # closure. Structural/schema/security findings remain global and therefore
    # fail closed for every subject.
    if code not in {
        "WF-PROJECT-IMPLEMENTATION-HISTORY-BLOCKED",
        "WF-PROJECT-CHECKPOINT-BLOCKED",
        "WF-PROJECT-CHECKPOINT-RECEIPT-STALE",
        "WF-PROJECT-VERIFICATION-STALE",
        "WF-PROJECT-CONFORMANCE-STALE",
    }:
        return True
    message = finding.get("message")
    if not isinstance(message, str):
        return True
    task_match = re.search(r"TASK-\d{3}-\d{2}", message)
    feature_match = re.search(r"FEAT-\d{3}", message)
    if task_match is None and feature_match is None:
        return True
    task_id = task_match.group(0) if task_match else ""
    feature_id = feature_match.group(0) if feature_match else ""
    return task_id in closure or feature_id in closure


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
    discussion_views, discussion_findings = scan_discussion_views(root, feature_ids)
    findings.extend(discussion_findings)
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
        # Receipt lifecycle artifacts are part of the production trust
        # boundary, including for ordinary (non-checkpoint) completions.
        # Frozen-attempt validation also calls this helper, but relying on
        # that path alone lets an unrelated staging/lock artifact survive a
        # normal implementation-completion check.
        try:
            host_receipt_paths(root, ledger)
        except (SessionGateNotSatisfied, engine.PrototypeError, OSError, KeyError, TypeError) as exc:
            findings.append({
                "code": "WF-PROJECT-RECEIPT-LIFECYCLE-BLOCKED",
                "message": str(exc),
                "severity": "blocking",
            })
        feature_approvals: dict[str, dict[str, object] | None] = {}
        task_attempts: dict[str, dict[str, object]] = {}
        frozen_pair_consumers: set[str] = set()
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
            # Checkpoint attestations are an independent host-ledger boundary.
            # They do not participate in ordinary implementation completion, but
            # malformed/stale pairs must still fail closed in project status.
            for task in feature["tasks"]:
                task_id = str(task["id"])
                for checkpoint_type in ("checkpoint-verification", "checkpoint-conformance"):
                    try:
                        checkpoint_event = engine.current_event(ledger, checkpoint_type, task_id)
                    except engine.PrototypeError as exc:
                        findings.append({
                            "code": "WF-PROJECT-CHECKPOINT-CHAIN-MALFORMED",
                            "message": f"{checkpoint_type}: {task_id}: {exc}",
                            "severity": "blocking",
                        })
                        continue
                    if checkpoint_event is None:
                        continue
                    if checkpoint_type == "checkpoint-conformance":
                        checkpoint_verification = engine.current_event(ledger, "checkpoint-verification", task_id)
                    else:
                        checkpoint_verification = checkpoint_event
                    observed_checkpoint = checkpoint_verification.get("observed_revision") if checkpoint_verification else None
                    try:
                        advanced_checkpoint = (
                            isinstance(observed_checkpoint, str)
                            and _run_git(root, "rev-parse", "HEAD") != observed_checkpoint
                            and subprocess.run(
                                ["git", "merge-base", "--is-ancestor", observed_checkpoint, _run_git(root, "rev-parse", "HEAD")],
                                cwd=root,
                                capture_output=True,
                                check=False,
                            ).returncode == 0
                        )
                    except SessionGateNotSatisfied:
                        advanced_checkpoint = False
                    try:
                        validate_host_checkpoint_event(root, ledger, checkpoint_event, allow_advanced_head=advanced_checkpoint)
                        validate_host_checkpoint_conformance_event(root, ledger, checkpoint_event, allow_advanced_head=advanced_checkpoint)
                        if advanced_checkpoint:
                            # Validation above is still required after HEAD
                            # advance, but the pair is not reusable for a new
                            # preflight or another Task.
                            if not valid_host_checkpoint_receipt_after_head(root, ledger, "checkpoint-verification", task_id) or not valid_host_checkpoint_receipt_after_head(root, ledger, "checkpoint-conformance", task_id):
                                findings.append({
                                    "code": "WF-PROJECT-CHECKPOINT-RECEIPT-STALE",
                                    "message": f"checkpoint pair: {task_id}",
                                    "severity": "blocking",
                                })
                            continue
                        checkpoint_state, _checkpoint_identity, _checkpoint = current_receipt_state(
                            root, ledger, checkpoint_type, task_id
                        )
                        if checkpoint_state not in {"current", "pass"}:
                            findings.append({
                                "code": "WF-PROJECT-CHECKPOINT-RECEIPT-STALE",
                                "message": f"{checkpoint_type}: {task_id}",
                                "severity": "blocking",
                            })
                    except (engine.PrototypeError, SessionGateNotSatisfied, KeyError, TypeError) as exc:
                        findings.append({
                            "code": "WF-PROJECT-CHECKPOINT-BLOCKED",
                            "message": f"{checkpoint_type}: {task_id}: {exc}",
                            "severity": "blocking",
                        })
                        # Preserve the existing stale-receipt routing when the
                        # sealed bytes/event binding are invalid.  Repository
                        # dirty or unknown staging remains BLOCKED only.
                        if checkpoint_event is not None:
                            try:
                                sealed = engine.load_json(receipt_path(root, checkpoint_event))
                                engine._validate_receipt_shape(root, sealed, ledger, checkpoint_type)
                            except (engine.PrototypeError, KeyError, TypeError):
                                findings.append({
                                    "code": "WF-PROJECT-CHECKPOINT-RECEIPT-STALE",
                                    "message": f"{checkpoint_type}: {task_id}",
                                    "severity": "blocking",
                                })
            planning_identities = {str(event["identity"]) for event in (design, provenance, implementability) if event}
            feature_inventory_item = next(item for item in inventory if item["feature_id"] == feature_id)
            for task in feature_inventory_item["tasks"]:
                task_id = str(task["id"])
                task_attempts[task_id] = derive_task_attempt(root, ledger, task_id, feature_approvals[feature_id], planning_identities)
                if task_attempts[task_id].get("implementation") == "unknown":
                    findings.append({
                        "code": "WF-PROJECT-IMPLEMENTATION-HISTORY-BLOCKED",
                        "message": task_id,
                        "severity": "blocking",
                    })
                if task_attempts[task_id].get("verification") == "stale":
                    findings.append({
                        "code": "WF-PROJECT-VERIFICATION-STALE",
                        "message": task_id,
                        "severity": "blocking",
                    })
                if task_attempts[task_id].get("conformance") == "stale":
                    findings.append({
                        "code": "WF-PROJECT-CONFORMANCE-STALE",
                        "message": task_id,
                        "severity": "blocking",
                    })
                frozen_dependencies = set(task_attempts[task_id].get("frozen_dependencies", []))
                if frozen_dependencies & frozen_pair_consumers:
                    task_attempts[task_id]["frozen_dependencies"] = []
                else:
                    frozen_pair_consumers.update(frozen_dependencies)

        inventories = inventory
        checkpoint_attested_tasks: set[str] = set()
        checkpoint_attestation_order: dict[str, int] = {}
        for feature in inventories:
            for task in feature["tasks"]:
                task_id = str(task["id"])
                try:
                    verification = engine.current_event(ledger, "checkpoint-verification", task_id)
                    conformance = engine.current_event(ledger, "checkpoint-conformance", task_id)
                    if verification and conformance and conformance.get("checkpoint_verification_event_id") == verification.get("id"):
                        checkpoint_revision = verification.get("observed_revision")
                        if isinstance(checkpoint_revision, str) and _run_git(root, "rev-parse", "HEAD") == checkpoint_revision and valid_current_receipt(root, ledger, "checkpoint-verification", task_id) and valid_current_receipt(root, ledger, "checkpoint-conformance", task_id):
                            checkpoint_attested_tasks.add(task_id)
                            checkpoint_attestation_order[task_id] = int(conformance.get("workflow_sequence", 0))
                except (engine.PrototypeError, SessionGateNotSatisfied, KeyError, TypeError):
                    continue

        completed_tasks: set[str] = set()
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
                    local_ready = all(
                        str(dependency) in completed_tasks
                        or (
                            str(dependency) in checkpoint_attested_tasks
                            and checkpoint_attestation_order.get(str(dependency), 0) < int((task_attempts[task_id].get("preflight_event") or {}).get("workflow_sequence", 0))
                        )
                        or str(dependency) in task_attempts[task_id].get("frozen_dependencies", [])
                        for dependency in task["dependencies"]
                    )
                    external_ready = all(str(dependency["feature_id"]) in completed_feature_set for dependency in task["external_dependencies"])
                    dependencies_ready = local_ready and external_ready
                    start_ready = bool(
                        task_id not in checkpoint_attested_tasks
                        and feature_id in ready_features
                        and dependencies_ready
                        and attempt["preflight"] == "current"
                        and attempt["start_order_valid"]
                    )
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
    report = {
        "finding_count": len(findings),
        "findings": findings,
        "repository": root.resolve().as_posix(),
        "schema_version": 2,
        "state": {
            "discussion_views": discussion_views,
            "features": feature_states,
            "implementation_completed_features": completed_features,
            "implementation_ready_features": ready_features,
        },
    }
    if ledger_path is not None:
        report["evidence_mode"] = {
            "authenticity": "host_supplied",
            "durability": "durable",
            "kind": "host_ledger",
        }
    return report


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
        output = documents / "features" / feature_id / "implementation-handoff.json"
        if not tasks_path.is_file() or feature.get("manifest_error"):
            if check and output.is_file():
                stale.append(output.relative_to(root).as_posix())
            continue
        value = {
            "feature_id": feature_id,
            "schema_version": 1,
            "source_digest": digest(tasks_path),
            "source_path": tasks_path.relative_to(root).as_posix(),
            "global_upstream_digests": global_digests,
            "upstream_digests": feature["source_digests"],
            "tasks": feature["tasks"],
        }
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
        evidence = command.add_mutually_exclusive_group()
        evidence.add_argument("--event-ledger", type=Path)
        evidence.add_argument("--session-evidence", type=Path)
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
    register_discussion = commands.add_parser("register-discussion-view")
    register_discussion.add_argument("root", type=Path)
    register_discussion.add_argument("--feature-id", required=True)
    register_discussion.add_argument("--topic-id", required=True)
    register_discussion.add_argument("--source", action="append", required=True)
    check_discussion = commands.add_parser("check-discussion-views")
    check_discussion.add_argument("root", type=Path)
    check_discussion.add_argument("--output", type=Path)
    append_session = commands.add_parser("append-session-event")
    append_session.add_argument("root", type=Path)
    append_session.add_argument("--session-evidence", required=True, type=Path)
    append_session.add_argument("--event", "--event-file", dest="event_file", default="-")
    append_session.add_argument("--dry-run", action="store_true")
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
    if args.command == "register-discussion-view":
        try:
            manifest = register_discussion_view(args.root, args.feature_id, args.topic_id, args.source)
            print(manifest.relative_to(args.root.resolve()).as_posix())
            return 0
        except (engine.PrototypeError, ValueError) as exc:
            print(f"project-workflow: {exc}", file=sys.stderr)
            return 2
    if args.command == "check-discussion-views":
        resolved = args.root.resolve()
        inventory = feature_inventory(resolved)
        states, findings = scan_discussion_views(resolved, {str(feature["feature_id"]) for feature in inventory})
        result = {"finding_count": len(findings), "findings": findings, "schema_version": 1, "state": {"discussion_views": states}}
        if args.output:
            write_if_changed(args.output, result)
        else:
            sys.stdout.write(stable(result))
        return 1 if findings else 0
    if args.command == "append-session-event":
        try:
            if args.event_file == "-":
                event_bytes = sys.stdin.buffer.read()
            else:
                event_bytes = _read_session_event_file(Path(args.event_file))
            event = _session_json_bytes(event_bytes, "session event")
            result = append_session_event(
                args.root.resolve(),
                args.session_evidence,
                event,
                dry_run=args.dry_run,
            )
            sys.stdout.write(stable(result))
            return 0
        except (engine.PrototypeError, SessionGateNotSatisfied, OSError) as exc:
            print(f"project-workflow: {exc}", file=sys.stderr)
            return 2
    if args.session_evidence is not None:
        if args.command == "audit":
            print("project-workflow: audit does not accept session evidence", file=sys.stderr)
            return 2
        try:
            evidence_root = args.root.resolve()
            evidence_value = engine.load_json(args.session_evidence)
            is_v2 = evidence_value.get("schema_version") == 2
            if is_v2:
                report = session_evidence_status_v2(evidence_root, args.session_evidence)
            else:
                report = session_evidence_status(evidence_root, args.session_evidence)
        except SessionGateNotSatisfied as exc:
            print(f"project-workflow: session gate not satisfied: {exc}", file=sys.stderr)
            return 1
        except engine.PrototypeError as exc:
            print(f"project-workflow: {exc}", file=sys.stderr)
            return 2
        if args.command == "check":
            features = set(report["state"]["features"])
            if not is_v2:
                if args.gate != "planning-ready":
                    return 1
                if args.subject_id is not None and args.subject_id not in features:
                    return 1
            elif args.subject_id is not None and args.subject_id not in features and args.subject_id not in report["state"]["tasks"]:
                return 1
        if is_v2 and args.output is not None:
            output_lexical = args.output.absolute()
            output = args.output.resolve()
            temp_root = Path(tempfile.gettempdir()).resolve()
            if output_lexical == evidence_root or evidence_root in output_lexical.parents or output == evidence_root or evidence_root in output.parents or (output != temp_root and temp_root not in output.parents):
                print("project-workflow: schema v2 session output must be outside repository under the OS temporary root", file=sys.stderr)
                return 1
        try:
            if args.output:
                write_session_output_exclusive(args.output, report)
            else:
                sys.stdout.write(stable(report))
        except engine.PrototypeError as exc:
            print(f"project-workflow: {exc}", file=sys.stderr)
            return 2
        if args.command != "check" or not is_v2:
            return 0
        state = report["state"]
        ready = set(state["implementation_ready_tasks_in_current_session"])
        completed = set(state["implementation_completed_tasks_in_current_session"])
        if args.gate == "implementation-start":
            if args.subject_id:
                if args.subject_id.startswith("FEAT-"):
                    feature_tasks = report["state"]["features"].get(args.subject_id, {}).get("tasks", {})
                    return 0 if feature_tasks and all(task_id in ready for task_id in feature_tasks) else 1
                return 0 if args.subject_id in ready else 1
            return 0 if ready else 1
        if args.gate == "implementation-completion":
            if args.subject_id and args.subject_id.startswith("TASK-"):
                return 0 if args.subject_id in completed else 1
            if args.subject_id and args.subject_id.startswith("FEAT-"):
                return 0 if args.subject_id in report["session_completed_features"] else 1
            return 0 if report["session_completed_features"] else 1
        return 0
    report = status(args.root.resolve(), args.event_ledger)
    rendered = stable(report)
    if args.output:
        write_if_changed(args.output, report)
    else:
        sys.stdout.write(rendered)
    if args.command == "check":
        state = report["state"]
        blocking_findings = [
            item
            for item in report["findings"]
            if item["severity"] == "blocking"
            and item["code"] != "WF-PROJECT-CURRENT-CHAIN-BLOCKED"
            and (args.subject_id is None or finding_is_related_to_subject(args.root.resolve(), item, args.subject_id))
        ]
        if blocking_findings:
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
