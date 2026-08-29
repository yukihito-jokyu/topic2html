#!/usr/bin/env python3
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


class PrototypeError(Exception):
    pass


class ReceiptSemanticStale(PrototypeError):
    """A valid receipt/raw capture that predates the effective current HEAD."""

    pass


VALID_OUTCOMES = {
    "technical-discovery": {"pass", "failed", "decision_required", "not_required", "superseded"},
    "feature-assurance-provenance": {"pass", "changes_requested", "decision_required", "superseded"},
    "feature-assurance-implementability": {"pass", "changes_requested", "decision_required", "superseded"},
    "human-approval": {"approved", "rejected", "decision_required", "superseded"},
    "checkpoint-verification": {"pass", "failed", "changes_requested", "superseded"},
    "checkpoint-conformance": {"pass", "failed", "changes_requested", "decision_required", "superseded"},
    "preflight": {"pass", "failed", "decision_required", "superseded"},
    "verification": {"pass", "failed", "superseded"},
    "conformance": {"pass", "failed", "changes_requested", "decision_required", "superseded"},
}
EVENT_OUTCOMES = {
    **VALID_OUTCOMES,
    "feature-design": {"completed", "failed", "decision_required", "superseded"},
    "implementation": {"completed", "observed", "failed", "rolled_back", "superseded"},
}
EVENT_TYPES = {kind: kind for kind in VALID_OUTCOMES}
TRUSTED_EVENT_SOURCE = {
    "human-approval": "platform-human-event",
    **{kind: "orchestrator-run-event" for kind in VALID_OUTCOMES if kind != "human-approval"},
}
TRUSTED_SOURCE_BY_EVENT = {
    **TRUSTED_EVENT_SOURCE,
    "feature-design": "orchestrator-run-event",
    "implementation": "orchestrator-run-event",
}
EVENT_REFERENCES = {
    "feature-design": [("discovery_event_id", "technical-discovery", "feature")],
    "feature-assurance-provenance": [("design_event_id", "feature-design", "feature")],
    "feature-assurance-implementability": [("design_event_id", "feature-design", "feature"), ("provenance_event_id", "feature-assurance-provenance", "feature")],
    "human-approval": [("provenance_event_id", "feature-assurance-provenance", "feature"), ("implementability_event_id", "feature-assurance-implementability", "feature")],
    "checkpoint-verification": [("approval_event_id", "human-approval", "feature")],
    "checkpoint-conformance": [("approval_event_id", "human-approval", "feature"), ("checkpoint_verification_event_id", "checkpoint-verification", "subject")],
    "preflight": [("approval_event_id", "human-approval", "feature")],
    "implementation": [("preflight_event_id", "preflight", "subject")],
    "verification": [("implementation_event_id", "implementation", "subject")],
    "conformance": [("implementation_event_id", "implementation", "subject"), ("verification_event_id", "verification", "subject")],
}

# The post-implementation exception is intentionally narrower than the
# repository's general workflow namespace.  Keep this list explicit: allowing
# an arbitrary ``.ai``/``.agents`` path would let an implementation hide a
# product change behind a workflow-looking directory.
WORKFLOW_OWNED_PATHS = frozenset({
    ".agents/skills/impl-project-verification/SKILL.md",
    ".agents/skills/implementation-assurance-review/references/profile-contract.md",
    ".agents/skills/implementation-orchestrator/SKILL.md",
    ".ai/skill-tests/CHANGELOG.md",
    ".ai/skill-tests/impl-project-verification/checkpoint-attestation-phase-sensitive.yaml",
    ".ai/skill-tests/implementation-assurance-review/checkpoint-attestation-phase-sensitive.yaml",
    ".ai/skill-tests/implementation-orchestrator/checkpoint-attestation-phase-sensitive.yaml",
    "documents/.agents/skill-references/workflow-contract.md",
    "documents/tools/workflowctl/README.md",
    "documents/tools/workflowctl/capture_command.py",
    "documents/tools/workflowctl/project_adapter.py",
    "documents/tools/workflowctl/tests/test_workflowctl.py",
    "documents/tools/workflowctl/workflowctl.py",
})
WORKFLOW_OWNED_ROOTS = frozenset({
    ".agents/skills/impl-project-verification",
    ".agents/skills/implementation-assurance-review",
    ".agents/skills/implementation-orchestrator",
    ".ai/skill-tests",
    "documents/.agents/skill-references",
    "documents/tools/workflowctl",
})
WORKFLOW_FORBIDDEN_PREFIXES = (
    ".ai/workflow/",
    "documents/.ai/workflow/",
    "documents/features/",
    "documents/discussion-views/",
)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise PrototypeError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_reject_duplicate_keys)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PrototypeError(f"cannot read {path.name}: {exc}") from exc
    if not isinstance(value, dict):
        raise PrototypeError(f"top level must be an object: {path.name}")
    return value


def _stable_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def event_digest(event: dict[str, str]) -> str:
    return "sha256:" + hashlib.sha256(_stable_bytes(event)).hexdigest()


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    # The lock inode is deliberately permanent. Deleting it creates a split-lock race.
    with lock_path.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as temporary:
                temporary.write(_stable_bytes(value))
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_name, path)
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def exclusive_atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if path.exists():
            raise PrototypeError(f"immutable artifact already exists: {path}")
        fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as temporary:
                temporary.write(_stable_bytes(value))
                temporary.flush()
                os.fsync(temporary.fileno())
            try:
                os.link(temporary_name, path)
            except FileExistsError as exc:
                raise PrototypeError(f"immutable artifact already exists: {path}") from exc
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def safe_path(root: Path, relative: str) -> Path:
    if not relative or Path(relative).is_absolute():
        raise PrototypeError(f"invalid relative path: {relative!r}")
    resolved_root = root.resolve()
    resolved = (root / relative).resolve()
    if resolved != resolved_root and resolved_root not in resolved.parents:
        raise PrototypeError(f"path escapes fixture root: {relative}")
    return resolved


def _git_revision(root: Path, revision: str) -> str:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", f"{revision}^{{commit}}"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 or result.stdout.strip() != revision:
        raise PrototypeError(f"implementation revision is not a repository commit: {revision}")
    return revision


def canonical_root_relative_path(relative: str) -> str:
    """Return a canonical lexical repository-relative path.

    Git tree lookups must never be allowed to resolve through the current
    worktree.  Keep this guard lexical and fail closed before invoking Git.
    """
    if not isinstance(relative, str) or not relative or "\x00" in relative:
        raise PrototypeError("repository path must be a non-empty string without NUL")
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts:
        raise PrototypeError(f"repository path must be root-relative: {relative!r}")
    normalized = Path(*[part for part in path.parts if part not in {"", "."}]).as_posix()
    if not normalized or normalized == ".":
        raise PrototypeError(f"repository path must name a file: {relative!r}")
    return normalized


def _git_lookup_path(root: Path, relative: str) -> str:
    """Map a logical root-relative key to the enclosing Git tree path."""
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        raise PrototypeError("cannot determine the repository root")
    git_root = Path(result.stdout.strip()).resolve()
    logical_root = root.resolve()
    try:
        prefix = logical_root.relative_to(git_root)
    except ValueError as error:
        raise PrototypeError("workflow root is outside the Git repository") from error
    mapped = (prefix / relative).as_posix()
    return canonical_root_relative_path(mapped)


def _is_git_repository(root: Path) -> bool:
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], cwd=root, capture_output=True, text=True, check=False,
    )
    return result.returncode == 0 and Path(result.stdout.strip()).resolve() == root.resolve()


def _git_changed_paths(root: Path, old: str, new: str) -> list[tuple[str, list[str]]]:
    """Return status and all path names for a diff, with rename expansion."""
    result = subprocess.run(
        ["git", "diff", "--no-renames", "--name-status", old, new],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise PrototypeError("cannot inspect implementation Git diff")
    changed: list[tuple[str, list[str]]] = []
    for line in result.stdout.splitlines():
        fields = line.split("\t")
        if len(fields) < 2 or not fields[0]:
            raise PrototypeError("implementation Git diff contains malformed status")
        changed.append((fields[0], fields[1:]))
    return changed


def _git_commit_paths(root: Path, base: str, current: str) -> list[tuple[str, list[str], str]]:
    result = subprocess.run(
        ["git", "rev-list", "--reverse", "--parents", f"{base}..{current}"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise PrototypeError("cannot enumerate implementation commits")
    commits: list[tuple[str, list[str], str]] = []
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) != 2:
            raise PrototypeError("implementation history must be linear and non-merge")
        commit, parent = fields
        changes = _git_changed_paths(root, parent, commit)
        if not changes:
            raise PrototypeError("implementation history contains an empty commit")
        for status, paths in changes:
            if status not in {"A", "M"} or len(paths) != 1:
                raise PrototypeError("implementation history contains a deleted, renamed, or type-changed path")
            _git_tree_mode(root, commit, paths[0])
        commits.append((commit, [item for _status, paths in changes for item in paths], parent))
    return commits


def _git_tree_mode(root: Path, revision: str, relative: str) -> str:
    relative = canonical_root_relative_path(relative)
    _git_revision(root, revision)
    git_relative = _git_lookup_path(root, relative)
    result = subprocess.run(
        ["git", "ls-tree", "--full-tree", revision, "--", git_relative],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise PrototypeError(f"cannot inspect implementation tree path: {relative}")
    entries = [line for line in result.stdout.splitlines() if line]
    if len(entries) != 1:
        raise PrototypeError(f"implementation path is deleted or ambiguous: {relative}")
    fields = entries[0].split(None, 3)
    if len(fields) != 4 or fields[1] != "blob":
        raise PrototypeError(f"implementation path is not a regular file: {relative}")
    if fields[0] not in {"100644", "100755"}:
        raise PrototypeError(f"implementation path has an unsupported type: {relative}")
    return fields[0]


def git_blob_bytes(root: Path, revision: str, relative: str) -> bytes:
    relative = canonical_root_relative_path(relative)
    _git_tree_mode(root, revision, relative)
    git_relative = _git_lookup_path(root, relative)
    result = subprocess.run(
        ["git", "show", f"{revision}:{git_relative}"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise PrototypeError(f"implementation blob is unavailable: {relative}")
    return result.stdout


def git_blob_digest(root: Path, revision: str, relative: str) -> str:
    return "sha256:" + hashlib.sha256(git_blob_bytes(root, revision, relative)).hexdigest()


def _git_blob_digest(root: Path, revision: str, relative: str) -> str:
    """Backward-compatible private alias for existing workflow callers."""
    return git_blob_digest(root, revision, relative)


def validate_raw_input_digests(root: Path, raw: dict[str, Any], revision: str) -> dict[str, str]:
    """Validate raw input keys and bind them to an exact Git revision tree."""
    values = raw.get("input_digests")
    if not isinstance(values, dict):
        raise PrototypeError("raw verification evidence input digests are malformed")
    normalized: dict[str, str] = {}
    for relative, expected in values.items():
        canonical = canonical_root_relative_path(relative)
        if canonical != relative or not isinstance(expected, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", expected):
            raise PrototypeError("raw verification evidence input digests are malformed")
        if canonical in normalized:
            raise PrototypeError("raw verification evidence input digest paths are duplicated")
        if git_blob_digest(root, revision, canonical) != expected:
            raise PrototypeError(f"raw verification evidence input digest does not match Git revision: {canonical}")
        normalized[canonical] = expected
    return dict(sorted(normalized.items()))


def _git_blob_oid(root: Path, revision: str, relative: str) -> str | None:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", f"{revision}:{relative}"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _workflow_path_allowed(relative: str) -> bool:
    return relative in WORKFLOW_OWNED_PATHS and any(
        relative == root or relative.startswith(root + "/")
        for root in WORKFLOW_OWNED_ROOTS
    )


def validate_implementation_history(
    root: Path,
    event: dict[str, Any],
    *,
    allowed_status_paths: set[str] | None = None,
    check_clean: bool = True,
    require_current_head: bool = True,
) -> dict[str, list[str] | str]:
    """Validate an implementation's immutable Git range and post-head exception.

    The validator is read-only and deliberately accepts the legacy event shape:
    no new event or schema fields are needed.  ``changed_paths`` describes the
    product implementation range (base..head); only the narrow workflow-owned
    allowlist may appear in the later head..current range.
    """
    revisions = [event.get(name) for name in ("base_revision", "head_revision", "current_revision")]
    if not all(isinstance(value, str) and value for value in revisions):
        raise PrototypeError("implementation revision evidence is incomplete")
    base, head, current = (str(value) for value in revisions)
    for revision in (base, head, current):
        _git_revision(root, revision)
    if base == head or head == current:
        if base == head:
            raise PrototypeError("implementation base and head must differ")
    if subprocess.run(
        ["git", "merge-base", "--is-ancestor", base, head], cwd=root, check=False,
        capture_output=True,
    ).returncode != 0:
        raise PrototypeError("implementation base is not an ancestor of head")
    if subprocess.run(
        ["git", "merge-base", "--is-ancestor", head, current], cwd=root, check=False,
        capture_output=True,
    ).returncode != 0:
        raise PrototypeError("implementation head is not an ancestor of current")
    repository_head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False,
    )
    if repository_head.returncode != 0:
        raise PrototypeError("cannot observe repository HEAD")
    observed_head = repository_head.stdout.strip()
    # A checkpoint-frozen implementation may have recorded a valid current
    # observation before the orchestrator appended workflow-only commits.  In
    # that one shape (base < head < current), derive an effective current from
    # the observed HEAD after revalidating the whole post-head extension.  The
    # event remains immutable: callers must use the returned effective value
    # for raw verification/conformance bindings.
    effective_current = current
    if require_current_head and observed_head != current:
        if head == current:
            raise PrototypeError("implementation current revision is not repository HEAD")
        if subprocess.run(
            ["git", "merge-base", "--is-ancestor", current, observed_head],
            cwd=root,
            capture_output=True,
            check=False,
        ).returncode != 0:
            raise PrototypeError("implementation recorded current revision is not an ancestor of repository HEAD")
        effective_current = observed_head
    if not require_current_head and subprocess.run(
        ["git", "merge-base", "--is-ancestor", current, observed_head],
        cwd=root, capture_output=True, check=False,
    ).returncode != 0:
        raise PrototypeError("historical implementation current revision is not an ancestor of HEAD")

    if check_clean:
        status = subprocess.run(
            ["git", "status", "--porcelain=v1", "--untracked-files=all"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if status.returncode != 0:
            raise PrototypeError("implementation repository status is unavailable")
        allowed = allowed_status_paths or set()
        dirty = []
        for line in status.stdout.splitlines():
            relative = line[3:].strip() if len(line) >= 4 else line
            if relative not in allowed:
                dirty.append(relative)
        if dirty:
            raise PrototypeError("implementation repository is not clean")

    changed = event.get("changed_paths")
    if (
        not isinstance(changed, list)
        or not changed
        or not all(isinstance(path, str) and path for path in changed)
        or len(changed) != len(set(changed))
        or any(Path(path).is_absolute() or ".." in Path(path).parts for path in changed)
    ):
        raise PrototypeError("implementation changed_paths is malformed")
    changed_paths = [str(path) for path in changed]
    aggregate = _git_changed_paths(root, base, head)
    aggregate_paths = [path for _status, paths in aggregate for path in paths]
    if sorted(changed_paths) != sorted(aggregate_paths):
        raise PrototypeError("implementation changed_paths does not match git diff")
    workflow_aggregate_paths: list[str] = []
    # The strict per-commit/post-head policy is only for a frozen checkpoint
    # attempt. Ordinary and historical events with ``head == current`` retain
    # their established compatibility, including prior merge/empty/delete
    # history in the implementation range.
    if head != current:
        commits = _git_commit_paths(root, base, effective_current)
        head_index = next((index for index, item in enumerate(commits) if item[0] == head), None)
        if head_index is None:
            raise PrototypeError("implementation head is not in the linear commit history")
        base_head_commits = commits[: head_index + 1]
        # The commit range is linear, so the first post-head commit is the
        # first commit not contained in base..head. Check every parent diff
        # to prevent add-then-revert paths from disappearing in the aggregate.
        for commit, paths, _parent in base_head_commits:
            if not set(paths) <= set(changed_paths):
                raise PrototypeError("implementation commit changes differ from changed_paths")
            if commit == head:
                break
        post_head = commits[head_index + 1 :]
        workflow_paths = [path for _commit, paths, _parent in post_head for path in paths]
        for _commit, paths, _parent in post_head:
            if any(not _workflow_path_allowed(path) for path in paths):
                raise PrototypeError("post-head commit is outside the workflow-owned allowlist")
            if set(paths) & set(changed_paths):
                raise PrototypeError("post-head workflow commit overlaps implementation changed_paths")
            for path in paths:
                if any(path.startswith(prefix) for prefix in WORKFLOW_FORBIDDEN_PREFIXES):
                    raise PrototypeError("post-head workflow commit crosses a protected artifact boundary")
        path_history: dict[str, list[str | None]] = {
            path: [_git_blob_oid(root, head, path)]
            for path in workflow_paths
        }
        for commit, paths, _parent in post_head:
            for path in paths:
                current_oid = _git_blob_oid(root, commit, path)
                if current_oid in path_history[path]:
                    raise PrototypeError("post-head workflow history contains a modify-then-revert path")
                path_history[path].append(current_oid)
        workflow_aggregate = _git_changed_paths(root, head, effective_current)
        workflow_aggregate_paths = [path for _status, paths in workflow_aggregate for path in paths]
        if set(workflow_paths) != set(workflow_aggregate_paths):
            raise PrototypeError("post-head commit history does not match aggregate workflow diff")
        if any(not _workflow_path_allowed(path) for path in workflow_aggregate_paths):
            raise PrototypeError("aggregate post-head diff is outside the workflow-owned allowlist")

    # Blob maps are required only for the frozen checkpoint form, where the
    # implementation head is followed by workflow-only commits.  Older and
    # ordinary attempts have head == current and remain schema-compatible.
    head_digests = event.get("head_blob_digests")
    current_digests = event.get("current_blob_digests")
    frozen_attempt = head != current
    if frozen_attempt or head_digests is not None or current_digests is not None:
        if not isinstance(head_digests, dict) or not isinstance(current_digests, dict):
            raise PrototypeError("implementation head/current blob digests are required")
        if set(head_digests) != set(changed_paths) or set(current_digests) != set(changed_paths):
            raise PrototypeError("implementation blob digest paths do not match changed_paths")
        for relative in changed_paths:
            target = root / relative
            if target.is_symlink() or not target.is_file():
                raise PrototypeError(f"implementation changed path is not a regular file: {relative}")
            head_digest = _git_blob_digest(root, head, relative)
            current_digest = _git_blob_digest(root, effective_current, relative)
            if head_digests.get(relative) != head_digest or current_digests.get(relative) != current_digest or head_digest != current_digest:
                raise PrototypeError(f"implementation blob changed after head observation: {relative}")
    return {
        "base_revision": base,
        "head_revision": head,
        "current_revision": current,
        "effective_current_revision": effective_current,
        "implementation_paths": sorted(changed_paths),
        "workflow_paths": sorted(set(workflow_aggregate_paths)),
        "aggregate_paths": sorted(set(changed_paths) | set(workflow_aggregate_paths)),
    }


def subject_digest(root: Path, paths: list[str]) -> str:
    if not paths or len(paths) != len(set(paths)):
        raise PrototypeError("receipt subject paths must be non-empty and unique")
    digest = hashlib.sha256()
    for relative in sorted(paths):
        target = safe_path(root, relative)
        if not target.is_file():
            raise PrototypeError(f"receipt subject is not a file: {relative}")
        digest.update(relative.encode())
        digest.update(b"\0")
        digest.update(target.read_bytes())
        digest.update(b"\0")
    return "sha256:" + digest.hexdigest()


def subject_digest_at_revision(root: Path, paths: list[str], revision: str) -> str:
    """Hash a mixed receipt subject at one Git revision.

    Repository-tracked paths use immutable revision bytes. Receipt artifacts
    that are intentionally outside Git use their current append-only bytes.
    """
    if not paths or len(paths) != len(set(paths)):
        raise PrototypeError("receipt subject paths must be non-empty and unique")
    _git_revision(root, revision)
    digest = hashlib.sha256()
    for relative in sorted(paths):
        canonical = canonical_root_relative_path(relative)
        oid = _git_blob_oid(root, revision, _git_lookup_path(root, canonical))
        data = git_blob_bytes(root, revision, canonical) if oid is not None else safe_path(root, canonical).read_bytes()
        digest.update(canonical.encode())
        digest.update(b"\0")
        digest.update(data)
        digest.update(b"\0")
    return "sha256:" + digest.hexdigest()


def _finding(code: str, message: str, area: str, severity: str = "blocking") -> dict[str, str]:
    return {"area": area, "code": code, "message": message, "severity": severity}


def _read_json_isolated(path: Path, findings: list[dict[str, str]], area: str) -> dict[str, Any] | None:
    if not path.is_file():
        findings.append(_finding("WF-ARTIFACT-MISSING", path.as_posix(), area))
        return None
    try:
        return load_json(path)
    except PrototypeError as exc:
        findings.append(_finding("WF-ARTIFACT-MALFORMED", str(exc), area))
        return None


def load_event_ledger(ledger_path: Path, findings: list[dict[str, str]] | None = None) -> dict[str, dict[str, Any]]:
    try:
        ledger = load_json(ledger_path)
        if ledger.get("schema_version") != 2:
            raise PrototypeError("event ledger schema_version must be 2")
        events = ledger.get("events")
        if not isinstance(events, list):
            raise PrototypeError("event ledger requires events")
        result: dict[str, dict[str, Any]] = {}
        workflow_sequences: set[int] = set()
        for event in events:
            string_fields = ("id", "type", "identity", "source", "outcome", "assertion", "assertion_digest", "subject_id")
            if not isinstance(event, dict) or not all(isinstance(event.get(key), str) and event[key].strip() for key in string_fields):
                raise PrototypeError("event entry malformed")
            workflow_sequence = event["workflow_sequence"]
            if not isinstance(workflow_sequence, int) or workflow_sequence <= 0 or workflow_sequence in workflow_sequences:
                raise PrototypeError("workflow_sequence must be a unique positive integer")
            workflow_sequences.add(workflow_sequence)
            if event["id"] in result:
                raise PrototypeError(f"duplicate event id: {event['id']}")
            event_type = event["type"]
            if event_type not in EVENT_OUTCOMES:
                raise PrototypeError(f"unsupported event type: {event_type!r}")
            if event["source"] != TRUSTED_SOURCE_BY_EVENT[event_type]:
                raise PrototypeError(f"untrusted source for {event_type}")
            if event["outcome"] not in EVENT_OUTCOMES[event_type]:
                raise PrototypeError(f"invalid outcome for {event_type}: {event['outcome']!r}")
            if not isinstance(event["assertion"], str) or not event["assertion"].strip():
                raise PrototypeError("event assertion must be a non-empty string")
            assertion_digest = "sha256:" + hashlib.sha256(event["assertion"].encode()).hexdigest()
            if event["assertion_digest"] != assertion_digest:
                raise PrototypeError(f"event assertion digest mismatch: {event['id']}")
            if not isinstance(event["sequence"], int) or event["sequence"] <= 0:
                raise PrototypeError("event sequence must be a positive integer")
            if event.get("supersedes") is not None and not isinstance(event["supersedes"], str):
                raise PrototypeError("event supersedes must be a string")
            if re.fullmatch(r"(?:FEAT-\d{3}|TASK-\d{3}-\d{2})", event["subject_id"]) is None:
                raise PrototypeError(f"invalid event subject: {event['subject_id']}")
            if event_type == "implementation":
                revisions = (event.get("base_revision"), event.get("head_revision"), event.get("current_revision"))
                changed_paths = event.get("changed_paths")
                if event["outcome"] not in {"rolled_back", "superseded"} and (not all(isinstance(item, str) and item for item in revisions) or not isinstance(changed_paths, list) or not changed_paths or not all(isinstance(item, str) and item for item in changed_paths)):
                    raise PrototypeError("implementation event evidence is malformed")
            if event_type == "verification" and not isinstance(event.get("evidence"), list):
                raise PrototypeError("verification event evidence must be a list")
            if event_type == "checkpoint-verification":
                if not isinstance(event.get("observed_revision"), str) or not event["observed_revision"].strip():
                    raise PrototypeError("checkpoint-verification requires observed_revision")
                if not isinstance(event.get("evidence"), list) or not event["evidence"]:
                    raise PrototypeError("checkpoint-verification event evidence must be a list")
                if not isinstance(event.get("tool_version"), str) or not event["tool_version"].strip():
                    raise PrototypeError("checkpoint-verification requires tool_version")
            if event_type == "human-approval" and (not isinstance(event.get("conversation_message_id"), str) or not event["conversation_message_id"].strip()):
                raise PrototypeError("human approval requires conversation_message_id")
            result[event["id"]] = event
        _validate_temporal_order(result)
        return result
    except (PrototypeError, KeyError, TypeError, AttributeError) as exc:
        if findings is None:
            if isinstance(exc, PrototypeError):
                raise
            raise PrototypeError(f"event ledger validation failed: {exc}") from exc
        findings.append(_finding("WF-EVENT-LEDGER-MALFORMED", str(exc), "event"))
        return {}


def _feature_for_subject(subject_id: str) -> str:
    if subject_id.startswith("FEAT-"):
        return subject_id
    match = re.fullmatch(r"TASK-(\d{3})-\d{2}", subject_id)
    if not match:
        raise PrototypeError(f"cannot derive feature from subject: {subject_id}")
    return f"FEAT-{match.group(1)}"


def _validate_temporal_order(ledger: dict[str, dict[str, Any]]) -> None:
    for event in ledger.values():
        for field, expected_type, relation in EVENT_REFERENCES.get(event["type"], []):
            upstream = ledger.get(event.get(field))
            if upstream is None or upstream.get("type") != expected_type:
                raise PrototypeError(f"{event['id']} requires {field} referencing {expected_type}")
            if upstream["workflow_sequence"] >= event["workflow_sequence"]:
                raise PrototypeError(f"workflow temporal order is invalid: {upstream['id']} before {event['id']}")
            if relation == "subject" and upstream["subject_id"] != event["subject_id"]:
                raise PrototypeError(f"workflow subject mismatch: {upstream['id']} -> {event['id']}")
            if relation == "feature" and _feature_for_subject(upstream["subject_id"]) != _feature_for_subject(event["subject_id"]):
                raise PrototypeError(f"workflow feature mismatch: {upstream['id']} -> {event['id']}")
        if event["type"] == "implementation" and event["sequence"] > 1:
            previous = ledger.get(event.get("supersedes"))
            preflight = ledger.get(event.get("preflight_event_id"))
            if previous is None or previous.get("type") != "implementation" or previous.get("subject_id") != event["subject_id"] or previous.get("sequence") != event["sequence"] - 1:
                raise PrototypeError(f"retry implementation requires the previous implementation event: {event['id']}")
            if preflight is None or preflight.get("sequence") != event["sequence"] or preflight["workflow_sequence"] <= previous["workflow_sequence"]:
                raise PrototypeError(f"retry implementation requires a fresh preflight after {previous['id']}")


def upstream_event_digests(event: dict[str, Any], ledger: dict[str, dict[str, Any]]) -> dict[str, str]:
    result: dict[str, str] = {}
    for field, _, _ in EVENT_REFERENCES.get(event["type"], []):
        upstream = ledger.get(event.get(field))
        if upstream is None:
            raise PrototypeError(f"missing upstream event for {field}")
        result[str(upstream["id"])] = event_digest(upstream)
    return dict(sorted(result.items()))


def _validate_receipt_shape(
    root: Path,
    receipt: dict[str, Any],
    ledger: dict[str, dict[str, Any]],
    expected_kind: str | None = None,
    *,
    enforce_effective_current: bool = True,
) -> tuple[str, str]:
    if receipt.get("schema_version") != 3:
        raise PrototypeError("receipt schema_version must be 3")
    kind = receipt.get("kind")
    if kind not in VALID_OUTCOMES:
        raise PrototypeError(f"unsupported receipt kind: {kind!r}")
    if expected_kind is not None and kind != expected_kind:
        raise PrototypeError(f"expected receipt kind {expected_kind}, got {kind}")
    if receipt.get("result") not in VALID_OUTCOMES[kind]:
        raise PrototypeError(f"invalid result for {kind}: {receipt.get('result')!r}")
    if not isinstance(receipt.get("assertion"), str) or not receipt["assertion"].strip():
        raise PrototypeError("receipt requires a non-empty assertion")
    event_id = receipt.get("event_id")
    event = ledger.get(event_id)
    if event is None:
        raise PrototypeError(f"receipt event is not in trusted ledger: {event_id!r}")
    if event["type"] != EVENT_TYPES[kind] or event["source"] != TRUSTED_EVENT_SOURCE[kind]:
        raise PrototypeError(f"event provenance does not authorize {kind}")
    assertion_digest = "sha256:" + hashlib.sha256(receipt["assertion"].encode()).hexdigest()
    if receipt["result"] != event["outcome"] or assertion_digest != event["assertion_digest"]:
        raise PrototypeError("receipt result/assertion does not match trusted event outcome")
    if receipt.get("event_digest") != event_digest(event):
        raise PrototypeError("trusted event changed or is not bound to receipt")
    if receipt.get("upstream_events") != upstream_event_digests(event, ledger):
        raise PrototypeError("upstream event changed or is not bound to receipt")
    subject = receipt.get("subject")
    if not isinstance(subject, dict) or not isinstance(subject.get("paths"), list):
        raise PrototypeError("receipt requires subject.paths")
    paths = subject["paths"]
    if not paths or not all(isinstance(item, str) and item for item in paths):
        raise PrototypeError("receipt subject.paths must be non-empty strings")
    history = None
    if kind == "conformance" and _is_git_repository(root):
        implementation = ledger.get(event.get("implementation_event_id"))
        if implementation is None or implementation.get("type") != "implementation":
            raise PrototypeError("conformance has no implementation event")
        current_for_subject = enforce_effective_current and current_event(ledger, kind, str(event.get("subject_id"))) is event
        history = validate_implementation_history(
            root,
            implementation,
            check_clean=False,
            require_current_head=current_for_subject,
        )
    if kind in {"verification", "checkpoint-verification"}:
        evidence_entries = receipt.get("evidence")
        if not isinstance(evidence_entries, list) or not evidence_entries or evidence_entries != event.get("evidence"):
            raise PrototypeError(f"{kind} receipt requires event-bound raw evidence")
        exits: list[int] = []
        implementation = ledger.get(event.get("implementation_event_id")) if kind == "verification" else None
        if kind == "verification" and (implementation is None or implementation.get("type") != "implementation"):
            raise PrototypeError("verification evidence has no implementation event")
        if kind == "verification" and implementation is not None and _is_git_repository(root):
            current_for_subject = enforce_effective_current and current_event(ledger, kind, str(event.get("subject_id"))) is event
            history = validate_implementation_history(
                root,
                implementation,
                check_clean=False,
                require_current_head=current_for_subject,
            )
        expected_revision = (
            history.get("effective_current_revision", history["current_revision"]) if history is not None
            else implementation.get("head_revision") if implementation is not None
            else event.get("observed_revision")
        )
        if not isinstance(expected_revision, str) or not expected_revision:
            raise PrototypeError(f"{kind} evidence revision is missing")
        for entry in evidence_entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or not isinstance(entry.get("digest"), str):
                raise PrototypeError(f"{kind} evidence reference is malformed")
            candidate = Path(entry["path"])
            if kind in {"verification", "checkpoint-verification"} and candidate.is_absolute():
                temporary_root = Path(tempfile.gettempdir()).resolve()
                path = candidate.resolve()
                parent = candidate.parent
                parent_safe = True
                while parent != temporary_root:
                    if parent == parent.parent or parent.is_symlink() or stat.S_IMODE(parent.stat().st_mode) != 0o700:
                        parent_safe = False
                        break
                    parent = parent.parent
                if temporary_root not in path.parents or path == temporary_root or candidate.is_symlink() or not parent_safe or not path.is_file():
                    raise PrototypeError(f"{kind} raw evidence must be a regular file under the OS temporary root")
                mode = stat.S_IMODE(path.stat().st_mode)
                if mode != 0o600 or path.stat().st_uid != os.getuid():
                    raise PrototypeError(f"{kind} raw evidence owner/mode is invalid")
            else:
                path = safe_path(root, entry["path"])
            if not path.is_file() or "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() != entry["digest"]:
                raise PrototypeError(f"{kind} raw evidence digest mismatch")
            raw = load_json(path)
            environment = raw.get("environment")
            if raw.get("schema_version") != 1 or not isinstance(raw.get("argv"), list) or not raw["argv"] or not isinstance(raw.get("exit_code"), int) or not isinstance(environment, dict):
                raise PrototypeError(f"{kind} raw evidence schema is malformed")
            if environment.get("git_revision") != expected_revision:
                recorded_revision = implementation.get("current_revision") if implementation is not None else None
                if expected_revision != recorded_revision and environment.get("git_revision") == recorded_revision:
                    raise ReceiptSemanticStale(f"{kind} evidence is bound to the recorded revision")
                raise PrototypeError(f"{kind} evidence revision does not match expected revision")
            try:
                validate_raw_input_digests(root, raw, expected_revision)
            except PrototypeError as error:
                raise PrototypeError(f"{kind} raw input digest binding is invalid: {error}") from error
            if history is not None and history["head_revision"] != expected_revision:
                binding = raw.get("binding")
                expected_binding = {
                    "implementation_event_id": str(implementation["id"]),
                    "profile": "verification",
                    "revision": str(expected_revision),
                }
                if binding != expected_binding:
                    recorded_revision = implementation.get("current_revision") if implementation is not None else None
                    recorded_binding = {
                        "implementation_event_id": str(implementation["id"]),
                        "profile": "verification",
                        "revision": str(recorded_revision),
                    } if implementation is not None and isinstance(recorded_revision, str) else None
                    if expected_revision != recorded_revision and binding == recorded_binding:
                        raise ReceiptSemanticStale("verification evidence is bound to the recorded revision")
                    raise PrototypeError("verification evidence must be freshly bound to current revision")
            relative_cwd = environment.get("root_relative_cwd")
            if not isinstance(relative_cwd, str):
                raise PrototypeError(f"{kind} evidence cwd is missing")
            safe_path(root, relative_cwd)
            exits.append(raw["exit_code"])
        if event["outcome"] == "pass" and any(exits):
            raise PrototypeError("passing verification requires all exit codes 0")
        if event["outcome"] == "failed" and not any(exits):
            raise PrototypeError("failed verification requires a nonzero exit code")
    return event["identity"], event["outcome"]


def _finalize_receipt(root: Path, staging_path: Path, final_path: Path, ledger_path: Path) -> None:
    if final_path.exists():
        raise PrototypeError(f"final receipt is immutable: {final_path}")
    receipt = load_json(staging_path)
    ledger = load_event_ledger(ledger_path)
    event = ledger.get(receipt.get("event_id"))
    if event is None:
        raise PrototypeError("cannot seal receipt without trusted event")
    receipt["event_digest"] = event_digest(event)
    _validate_receipt_shape(root, receipt, ledger)
    receipt["subject"]["digest"] = subject_digest(root, receipt["subject"]["paths"])
    exclusive_atomic_write_json(final_path, receipt)
    staging_path.unlink()


def seal_event_receipt(root: Path, ledger_path: Path, event_id: str) -> Path:
    ledger = load_event_ledger(ledger_path)
    event = ledger.get(event_id)
    if event is None:
        raise PrototypeError(f"unknown event: {event_id}")
    final_path = root / receipt_relative(event)
    staging_path = root / staging_relative(event)
    _finalize_receipt(root, staging_path, final_path, ledger_path)
    return final_path


RECEIPT_TYPES = set(VALID_OUTCOMES)


def current_event(ledger: dict[str, dict[str, Any]], event_type: str, subject_id: str) -> dict[str, Any] | None:
    events = sorted(
        (event for event in ledger.values() if event.get("type") == event_type and event.get("subject_id") == subject_id),
        key=lambda event: event.get("sequence", 0),
    )
    if not events:
        return None
    for index, event in enumerate(events):
        if event.get("sequence") != index + 1:
            raise PrototypeError(f"non-monotonic {event_type} event sequence")
        if index and event.get("supersedes") != events[index - 1]["id"]:
            raise PrototypeError(f"broken {event_type} supersedes chain")
    return events[-1]


def receipt_relative(event: dict[str, Any]) -> str:
    return f"receipts/{event['type']}/{event['id']}.json"


def staging_relative(event: dict[str, Any]) -> str:
    return f"receipts/.staging/{event['id']}.json"


def _current_receipt(ledger: dict[str, dict[str, Any]], event_type: str, subject_id: str) -> tuple[dict[str, Any], str]:
    event = current_event(ledger, event_type, subject_id)
    if event is None:
        raise PrototypeError(f"current {event_type} event is missing")
    return event, receipt_relative(event)


def scope_for_event(root: Path, ledger: dict[str, dict[str, Any]], event: dict[str, Any]) -> set[str]:
    event_type, subject_id = event["type"], event["subject_id"]
    feature_id = _feature_for_subject(subject_id)
    discovery_scope = _files(root, ["technical-discovery"])
    if event_type == "technical-discovery":
        return discovery_scope
    _, discovery_receipt = _current_receipt(ledger, "technical-discovery", feature_id)
    upstream = _files(root, ["requirements", "planning", "design", "technical-discovery"], {"index.md"}) | {discovery_receipt}
    if event_type in {"feature-assurance-provenance", "feature-assurance-implementability"}:
        return upstream
    _, provenance = _current_receipt(ledger, "feature-assurance-provenance", feature_id)
    _, implementability = _current_receipt(ledger, "feature-assurance-implementability", feature_id)
    approval = upstream | {provenance, implementability}
    if event_type == "human-approval":
        return approval
    _, approval_receipt = _current_receipt(ledger, "human-approval", feature_id)
    base = approval | {approval_receipt} | _files(root, ["tasks"])
    if event_type in {"checkpoint-verification", "checkpoint-conformance"}:
        verification = event
        if event_type == "checkpoint-conformance":
            checkpoint_event = ledger.get(event.get("checkpoint_verification_event_id"))
            if checkpoint_event is None or checkpoint_event.get("type") != "checkpoint-verification":
                raise PrototypeError("checkpoint-conformance requires checkpoint-verification event")
            base.add(receipt_relative(checkpoint_event))
            verification = checkpoint_event
        evidence = verification.get("evidence", [])
        if not isinstance(evidence, list):
            raise PrototypeError("checkpoint-verification evidence must be a list")
        paths = set(base)
        for entry in evidence:
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                raise PrototypeError("checkpoint evidence reference is malformed")
            paths.add(entry["path"])
        return paths
    if event_type == "preflight":
        return base
    implementation = current_event(ledger, "implementation", subject_id)
    if implementation is None:
        raise PrototypeError("implementation event is required after preflight")
    revision_base = implementation.get("base_revision")
    revision_current = implementation.get("current_revision")
    if isinstance(revision_base, str) and isinstance(revision_current, str) and _is_git_repository(root):
        history = validate_implementation_history(
            root,
            implementation,
            check_clean=False,
            require_current_head=current_event(ledger, event_type, subject_id) is event,
        )
        revision_current = str(history.get("effective_current_revision", revision_current))
        implementation_paths = {
            path for _status, paths in _git_changed_paths(root, revision_base, revision_current) for path in paths
        }
    else:
        implementation_paths = set(implementation.get("changed_paths", []))
    _, preflight = _current_receipt(ledger, "preflight", subject_id)
    execution = base | {preflight} | implementation_paths
    if event_type == "verification":
        return execution
    if event_type == "conformance":
        _, verification = _current_receipt(ledger, "verification", subject_id)
        return execution | {verification}
    raise PrototypeError(f"event type has no receipt scope: {event_type}")


def prepare_receipt(root: Path, ledger_path: Path, event_id: str) -> Path:
    ledger = load_event_ledger(ledger_path)
    event = ledger.get(event_id)
    if event is None or event.get("type") not in RECEIPT_TYPES:
        raise PrototypeError(f"event cannot produce receipt: {event_id}")
    assertion = event.get("assertion")
    if not assertion or "sha256:" + hashlib.sha256(assertion.encode()).hexdigest() != event["assertion_digest"]:
        raise PrototypeError("event assertion does not match its digest")
    final_path = root / receipt_relative(event)
    path = root / staging_relative(event)
    if final_path.exists() or path.exists():
        raise PrototypeError(f"append-only receipt already exists for event: {event_id}")
    receipt = {
        "assertion": assertion,
        "event_digest": event_digest(event),
        "event_id": event_id,
        "kind": event["type"],
        "result": event["outcome"],
        "schema_version": 3,
        "subject": {"digest": "", "paths": sorted(scope_for_event(root, ledger, event))},
        "upstream_events": upstream_event_digests(event, ledger),
    }
    if event["type"] in {"verification", "checkpoint-verification"}:
        receipt["evidence"] = event.get("evidence", [])
    exclusive_atomic_write_json(path, receipt)
    return path


def bind_receipt(root: Path, ledger_path: Path, event_id: str) -> Path:
    ledger = load_event_ledger(ledger_path)
    event = ledger.get(event_id)
    if event is None:
        raise PrototypeError(f"unknown event: {event_id}")
    final_path = root / receipt_relative(event)
    if final_path.exists():
        raise PrototypeError(f"final receipt is immutable: {final_path}")
    path = root / staging_relative(event)
    receipt = load_json(path)
    receipt["subject"]["paths"] = sorted(scope_for_event(root, ledger, event))
    receipt["event_digest"] = event_digest(event)
    receipt["upstream_events"] = upstream_event_digests(event, ledger)
    _validate_receipt_shape(root, receipt, ledger)
    atomic_write_json(path, receipt)
    return path


ATTR_RE = re.compile(r"([a-z_]+)=([^\s\]]+)")
CONTRACT_RE = re.compile(r"\[contract:(?P<id>[A-Z0-9-]+)(?P<attrs>[^\]]*)\]")
OPERATION_RE = re.compile(r"\[operation:(?P<id>[A-Z0-9-]+)\]")
ENTITY_RE = re.compile(r"\[entity:(?P<id>[a-z0-9_-]+)\]")
TASK_RE = re.compile(r"\[task:(?P<id>[A-Z0-9-]+)(?P<attrs>[^\]]*)\]")


def _attrs(raw: str) -> dict[str, str]:
    return {key: value for key, value in ATTR_RE.findall(raw)}


def build_contract_index(root: Path) -> dict[str, Any]:
    source_path = root / "design" / "transactions.md"
    try:
        source = source_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise PrototypeError(f"cannot read transaction contracts: {exc}") from exc
    contracts = []
    for match in CONTRACT_RE.finditer(source):
        attrs = _attrs(match.group("attrs"))
        operations = sorted(filter(None, attrs.get("operations", "").split(",")))
        entities = sorted(filter(None, attrs.get("entities", "").split(",")))
        if not operations and not entities:
            raise PrototypeError(f"contract {match.group('id')} has no structural consumer IDs")
        contracts.append({
            "entity_ids": entities,
            "id": match.group("id"),
            "operation_ids": operations,
            "source": "design/transactions.md",
        })
    if not contracts:
        raise PrototypeError("no contract declarations found")
    ids = [item["id"] for item in contracts]
    if len(ids) != len(set(ids)):
        raise PrototypeError("duplicate contract ID")
    return {"contracts": sorted(contracts, key=lambda item: item["id"]), "schema_version": 2}


def build_task_index(root: Path) -> dict[str, Any]:
    path = root / "tasks" / "tasks.md"
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise PrototypeError(f"cannot read tasks: {exc}") from exc
    tasks = []
    for match in TASK_RE.finditer(source):
        attrs = _attrs(match.group("attrs"))
        tasks.append({
            "dependencies": sorted(filter(None, attrs.get("dependencies", "").split(","))),
            "id": match.group("id"),
        })
    if not tasks:
        raise PrototypeError("no task declarations found")
    ids = [item["id"] for item in tasks]
    if len(ids) != len(set(ids)):
        raise PrototypeError("duplicate task ID")
    known = set(ids)
    if any(dependency not in known for task in tasks for dependency in task["dependencies"]):
        raise PrototypeError("task dependency is missing")
    graph = {task["id"]: task["dependencies"] for task in tasks}
    visiting: set[str] = set()
    visited: set[str] = set()
    def visit(task_id: str) -> None:
        if task_id in visiting:
            raise PrototypeError("task dependency cycle")
        if task_id in visited:
            return
        visiting.add(task_id)
        for dependency in graph[task_id]:
            visit(dependency)
        visiting.remove(task_id)
        visited.add(task_id)
    for task_id in sorted(graph):
        visit(task_id)
    return {"schema_version": 2, "tasks": sorted(tasks, key=lambda item: item["id"])}


def rebuild_indexes(root: Path) -> None:
    contract_index = build_contract_index(root)
    task_index = build_task_index(root)
    atomic_write_json(root / "generated" / "contract-index.json", contract_index)
    atomic_write_json(root / "generated" / "task-index.json", task_index)
    task_source = root / "tasks" / "tasks.md"
    handoff = {
        "schema_version": 1,
        "source_digest": "sha256:" + hashlib.sha256(task_source.read_bytes()).hexdigest(),
        "task_ids": [task["id"] for task in task_index["tasks"]],
    }
    atomic_write_json(root / "tasks" / "implementation-handoff.json", handoff)


def _validate_generated_cache(root: Path, relative: str, expected: dict[str, Any], findings: list[dict[str, str]], area: str) -> None:
    try:
        actual = load_json(root / relative)
    except PrototypeError:
        findings.append(_finding("WF-GENERATED-CACHE-REPAIRABLE", relative, area, "repairable"))
        return
    if actual != expected:
        findings.append(_finding("WF-GENERATED-CACHE-REPAIRABLE", relative, area, "repairable"))


def _contract_state(root: Path, index: dict[str, Any] | None, findings: list[dict[str, str]]) -> str:
    if index is None:
        return "unknown"
    operation_files: dict[str, Path] = {}
    entity_files: dict[str, Path] = {}
    try:
        for path in sorted((root / "design" / "operations").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            matches = list(OPERATION_RE.finditer(text))
            if len(matches) != 1 or matches[0].group("id") in operation_files:
                raise PrototypeError(f"operation file must contain one unique operation ID: {path.name}")
            operation_files[matches[0].group("id")] = path
        for path in sorted((root / "design" / "entities").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            matches = list(ENTITY_RE.finditer(text))
            if len(matches) != 1 or matches[0].group("id") in entity_files:
                raise PrototypeError(f"entity file must contain one unique entity ID: {path.name}")
            entity_files[matches[0].group("id")] = path
    except (OSError, UnicodeError, PrototypeError) as exc:
        findings.append(_finding("WF-CONTRACT-CONSUMER-MALFORMED", str(exc), "contract"))
        return "unknown"
    blocked = False
    for contract in index["contracts"]:
        marker = f"[contract:{contract['id']}]"
        for operation_id in contract["operation_ids"]:
            path = operation_files.get(operation_id)
            if path is None:
                findings.append(_finding("WF-CONTRACT-OPERATION-MISSING", f"{contract['id']}: {operation_id}", "contract"))
                blocked = True
            elif marker not in path.read_text(encoding="utf-8"):
                findings.append(_finding("WF-CONTRACT-CONSUMER-MISSING", f"{contract['id']}: operation {operation_id}", "contract"))
                blocked = True
        for entity_id in contract["entity_ids"]:
            path = entity_files.get(entity_id)
            if path is None:
                findings.append(_finding("WF-CONTRACT-ENTITY-MISSING", f"{contract['id']}: {entity_id}", "contract"))
                blocked = True
            elif marker not in path.read_text(encoding="utf-8"):
                findings.append(_finding("WF-CONTRACT-CONSUMER-MISSING", f"{contract['id']}: entity {entity_id}", "contract"))
                blocked = True
    return "blocking" if blocked else "verified"


def _files(root: Path, directories: list[str], exclude_names: set[str] | None = None) -> set[str]:
    result: set[str] = set()
    excluded = exclude_names or set()
    for directory in directories:
        base = root / directory
        if base.is_dir():
            for path in sorted(base.rglob("*")):
                if path.is_file() and not path.name.endswith(".lock") and path.name not in excluded:
                    result.add(path.relative_to(root).as_posix())
    return result


def _check_receipt(
    root: Path,
    relative: str,
    expected_kind: str,
    expected_scope: set[str],
    ledger: dict[str, dict[str, Any]],
    findings: list[dict[str, str]],
    area: str,
) -> tuple[str, str | None]:
    path = root / relative
    if not path.is_file():
        findings.append(_finding("WF-RECEIPT-MISSING", relative, area))
        return "missing", None
    try:
        receipt = load_json(path)
        identity, outcome = _validate_receipt_shape(root, receipt, ledger, expected_kind)
        paths = receipt["subject"]["paths"]
        if set(paths) != expected_scope:
            findings.append(_finding("WF-RECEIPT-STALE", relative, area))
            return "stale", identity
        current = subject_digest(root, paths)
        if current != receipt["subject"].get("digest"):
            code = "WF-HUMAN-APPROVAL-STALE" if expected_kind == "human-approval" else "WF-RECEIPT-STALE"
            findings.append(_finding(code, relative, area))
            return "stale", identity
        state = "current" if outcome in {"pass", "approved", "not_required"} else outcome
        return state, identity
    except PrototypeError as exc:
        findings.append(_finding("WF-RECEIPT-MALFORMED", f"{relative}: {exc}", area))
        return "unknown", None


def _check_event_receipt(
    root: Path,
    ledger: dict[str, dict[str, Any]],
    event_type: str,
    subject_id: str,
    findings: list[dict[str, str]],
    area: str,
) -> tuple[str, str | None]:
    try:
        event = current_event(ledger, event_type, subject_id)
        if event is None:
            findings.append(_finding("WF-EVENT-MISSING", f"{event_type}: {subject_id}", area))
            return "missing", None
        scope = scope_for_event(root, ledger, event)
        return _check_receipt(root, receipt_relative(event), event_type, scope, ledger, findings, area)
    except PrototypeError as exc:
        findings.append(_finding("WF-EVENT-CHAIN-MALFORMED", f"{event_type}: {exc}", area))
        return "unknown", None


def _task_states(
    root: Path,
    index: dict[str, Any] | None,
    ledger: dict[str, dict[str, Any]],
    human_approval: str,
    reserved_review_identities: set[str],
    findings: list[dict[str, str]],
) -> dict[str, dict[str, str]]:
    if index is None:
        return {}
    result: dict[str, dict[str, str]] = {}
    for task in index["tasks"]:
        task_id = task["id"]
        preflight, preflight_actor = _check_event_receipt(root, ledger, "preflight", task_id, findings, "implementation")
        preflight_event = None
        try:
            preflight_event = current_event(ledger, "preflight", task_id)
            implementation_event = current_event(ledger, "implementation", task_id)
        except PrototypeError as exc:
            findings.append(_finding("WF-EVENT-CHAIN-MALFORMED", f"implementation: {exc}", "implementation"))
            implementation_event = None
            implementation = "unknown"
        else:
            implementation = "absent" if implementation_event is None else implementation_event.get("outcome", "unknown")
        if preflight_event is not None and implementation_event is not None:
            if implementation_event["sequence"] < preflight_event["sequence"]:
                implementation_event = None
                implementation = "absent"
            elif implementation_event["sequence"] > preflight_event["sequence"]:
                findings.append(_finding("WF-EVIDENCE-ATTEMPT-MISMATCH", f"preflight: {task_id}", "implementation"))
                preflight = "stale"
        if implementation_event is None:
            result[task_id] = {
                "completion_gate": "blocked",
                "conformance": "missing",
                "implementation": implementation,
                "preflight": preflight,
                "verification": "missing",
            }
            continue
        try:
            paths = implementation_event.get("changed_paths", [])
            if implementation == "rolled_back":
                paths = []
            elif not paths:
                raise PrototypeError("implementation event has no changed_paths")
            if not implementation_event.get("base_revision") or not implementation_event.get("head_revision") or implementation_event.get("base_revision") == implementation_event.get("head_revision") or implementation_event.get("current_revision") != implementation_event.get("head_revision"):
                raise PrototypeError("implementation revision evidence is invalid")
            targets = [safe_path(root, item) for item in paths]
            if implementation != "rolled_back":
                implementation = "observed" if all(path.is_file() for path in targets) else "absent"
            implementer = implementation_event["identity"]
        except (PrototypeError, KeyError, TypeError) as exc:
            findings.append(_finding("WF-TASK-MALFORMED", f"{task_id}: {exc}", "task"))
            result[task_id] = {"completion_gate": "unknown", "conformance": "unknown", "implementation": "unknown", "preflight": "unknown", "verification": "unknown"}
            continue
        verification, _ = _check_event_receipt(root, ledger, "verification", task_id, findings, "implementation")
        conformance, conformance_actor = _check_event_receipt(root, ledger, "conformance", task_id, findings, "implementation")
        verification_event = current_event(ledger, "verification", task_id)
        conformance_event = current_event(ledger, "conformance", task_id)
        if verification_event is not None and verification_event.get("implementation_event_id") != implementation_event["id"]:
            findings.append(_finding("WF-EVIDENCE-ATTEMPT-MISMATCH", f"verification: {task_id}", "implementation"))
            verification = "stale"
        if conformance_event is not None and (
            conformance_event.get("implementation_event_id") != implementation_event["id"]
            or conformance_event.get("verification_event_id") != (verification_event or {}).get("id")
        ):
            findings.append(_finding("WF-EVIDENCE-ATTEMPT-MISMATCH", f"conformance: {task_id}", "implementation"))
            conformance = "stale"
        if preflight_actor == implementer or conformance_actor == implementer or (preflight_actor is not None and preflight_actor == conformance_actor):
            findings.append(_finding("WF-REVIEWER-NOT-INDEPENDENT", task_id, "implementation"))
            if preflight_actor == implementer:
                preflight = "unknown"
            if conformance_actor == implementer:
                conformance = "unknown"
            if preflight_actor is not None and preflight_actor == conformance_actor:
                preflight = conformance = "unknown"
        if any(identity in reserved_review_identities for identity in (preflight_actor, implementer, conformance_actor) if identity is not None):
            findings.append(_finding("WF-REVIEWER-NOT-INDEPENDENT", f"planning/implementation identity collision: {task_id}", "implementation"))
            preflight = conformance = "unknown"
        if implementation == "observed" and (preflight != "current" or verification != "current" or conformance != "current"):
            findings.append(_finding("WF-IMPLEMENTATION-OBSERVED-UNVERIFIED", task_id, "implementation"))
        completion = "verified" if all((implementation == "observed", human_approval == "current", preflight == "current", verification == "current", conformance == "current")) else "blocked"
        result[task_id] = {
            "completion_gate": completion,
            "conformance": conformance,
            "implementation": implementation,
            "preflight": preflight,
            "verification": verification,
        }
    return result


def scan(root: Path, ledger_path: Path) -> dict[str, Any]:
    root = root.resolve()
    if not root.is_dir():
        raise PrototypeError(f"fixture root does not exist: {root}")
    findings: list[dict[str, str]] = []
    ledger = load_event_ledger(ledger_path, findings)
    try:
        contracts = build_contract_index(root)
        _validate_generated_cache(root, "generated/contract-index.json", contracts, findings, "contract")
    except PrototypeError as exc:
        findings.append(_finding("WF-CONTRACT-SOURCE-MALFORMED", str(exc), "contract"))
        contracts = None
    contract_state = _contract_state(root, contracts, findings)
    try:
        tasks_index = build_task_index(root)
        _validate_generated_cache(root, "generated/task-index.json", tasks_index, findings, "task")
    except PrototypeError as exc:
        findings.append(_finding("WF-TASK-SOURCE-MALFORMED", str(exc), "task"))
        tasks_index = None

    discovery, _ = _check_event_receipt(root, ledger, "technical-discovery", "FEAT-002", findings, "discovery")
    provenance, provenance_actor = _check_event_receipt(root, ledger, "feature-assurance-provenance", "FEAT-002", findings, "assurance")
    implementability, implementability_actor = _check_event_receipt(root, ledger, "feature-assurance-implementability", "FEAT-002", findings, "assurance")
    if provenance_actor is not None and provenance_actor == implementability_actor:
        findings.append(_finding("WF-REVIEWER-NOT-INDEPENDENT", "feature assurance lenses share identity", "assurance"))
        provenance = implementability = "unknown"
    try:
        designer = current_event(ledger, "feature-design", "FEAT-002")
        designer_identity = designer["identity"] if designer else None
    except PrototypeError:
        designer_identity = None
    if designer_identity is None or designer_identity in {provenance_actor, implementability_actor}:
        findings.append(_finding("WF-REVIEWER-NOT-INDEPENDENT", "feature reviewer must differ from designer", "assurance"))
        provenance = implementability = "unknown"
    human_approval, _ = _check_event_receipt(root, ledger, "human-approval", "FEAT-002", findings, "approval")
    if provenance != "current" or implementability != "current":
        human_approval = "stale"
    reserved_identities = {identity for identity in (designer_identity, provenance_actor, implementability_actor) if identity is not None}
    tasks = _task_states(root, tasks_index, ledger, human_approval, reserved_identities, findings)

    findings.sort(key=lambda item: (item["area"], item["code"], item["message"]))
    unknown_codes = {"WF-ARTIFACT-MALFORMED", "WF-EVENT-LEDGER-MALFORMED", "WF-CONTRACT-SOURCE-MALFORMED", "WF-TASK-SOURCE-MALFORMED", "WF-TASK-MALFORMED", "WF-CONTRACT-CONSUMER-MALFORMED"}
    artifact_health = "unknown" if any(item["code"] in unknown_codes for item in findings) else "repairable" if any(item["severity"] == "repairable" for item in findings) else "verified"
    return {
        "finding_count": len(findings),
        "findings": findings,
        "schema_version": 3,
        "state": {
            "artifact_health": artifact_health,
            "contract_coverage": contract_state,
            "feature_assurance": {"implementability": implementability, "provenance": provenance},
            "human_approval": human_approval,
            "tasks": tasks,
            "technical_discovery": discovery,
        },
    }


def gate_failed(report: dict[str, Any], gate: str) -> bool:
    state = report["state"]
    if state["artifact_health"] not in {"verified", "repairable"}:
        return True
    assurance_ready = (
        state["contract_coverage"] == "verified"
        and state["technical_discovery"] == "current"
        and all(value == "current" for value in state["feature_assurance"].values())
        and state["human_approval"] == "current"
    )
    start_ready = assurance_ready and bool(state["tasks"]) and all(task["preflight"] == "current" for task in state["tasks"].values())
    completion_ready = start_ready and all(task["completion_gate"] == "verified" for task in state["tasks"].values())
    return not {"assurance": assurance_ready, "implementation-start": start_ready, "implementation-completion": completion_ready, "all": completion_ready}[gate]


def run_fixture(source: Path, destination: Path, seal: bool, ledger_path: Path) -> dict[str, Any]:
    if destination.exists():
        raise PrototypeError(f"destination already exists: {destination}")
    destination.mkdir(parents=True)
    fixture = destination / "input"
    shutil.copytree(source, fixture)
    shutil.rmtree(fixture / "receipts", ignore_errors=True)
    rebuild_indexes(fixture)
    if seal:
        ledger = load_event_ledger(ledger_path)
        events = sorted((event for event in ledger.values() if event["type"] in RECEIPT_TYPES), key=lambda event: event["workflow_sequence"])
        for event in events:
            prepare_receipt(fixture, ledger_path, event["id"])
            seal_event_receipt(fixture, ledger_path, event["id"])
    report = scan(fixture, ledger_path)
    atomic_write_json(destination / "report.json", report)
    return report


def tree_digest(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(item for item in root.rglob("*") if item.is_file() and not item.name.endswith(".lock")):
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return "sha256:" + digest.hexdigest()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("status", "check"):
        command = commands.add_parser(name)
        command.add_argument("root", type=Path)
        command.add_argument("--event-ledger", required=True, type=Path)
        command.add_argument("--output", type=Path)
        if name == "check":
            command.add_argument("--gate", choices=["assurance", "implementation-start", "implementation-completion", "all"], default="all")
    for name in ("prepare-receipt", "bind-receipt", "seal-receipt"):
        receipt_command = commands.add_parser(name)
        receipt_command.add_argument("root", type=Path)
        receipt_command.add_argument("--event-ledger", required=True, type=Path)
        receipt_command.add_argument("--event-id", required=True)
    rebuild = commands.add_parser("rebuild-indexes")
    rebuild.add_argument("root", type=Path)
    doctor = commands.add_parser("doctor")
    doctor.add_argument("root", type=Path)
    doctor.add_argument("--event-ledger", required=True, type=Path)
    doctor.add_argument("--output", type=Path)
    run = commands.add_parser("run-fixture")
    run.add_argument("source", type=Path)
    run.add_argument("destination", type=Path)
    run.add_argument("--event-ledger", required=True, type=Path)
    run.add_argument("--seal", action="store_true")
    compare = commands.add_parser("compare-tree")
    compare.add_argument("first", type=Path)
    compare.add_argument("second", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command in {"status", "check"}:
            report = scan(args.root, args.event_ledger)
            if args.output:
                atomic_write_json(args.output, report)
            else:
                sys.stdout.buffer.write(_stable_bytes(report))
            return 1 if args.command == "check" and gate_failed(report, args.gate) else 0
        if args.command == "prepare-receipt":
            prepare_receipt(args.root, args.event_ledger, args.event_id)
            return 0
        if args.command == "bind-receipt":
            bind_receipt(args.root, args.event_ledger, args.event_id)
            return 0
        if args.command == "seal-receipt":
            seal_event_receipt(args.root, args.event_ledger, args.event_id)
            return 0
        if args.command == "rebuild-indexes":
            rebuild_indexes(args.root)
            return 0
        if args.command == "doctor":
            rebuild_indexes(args.root)
            report = scan(args.root, args.event_ledger)
            if args.output:
                atomic_write_json(args.output, report)
            else:
                sys.stdout.buffer.write(_stable_bytes(report))
            return 1 if gate_failed(report, "all") else 0
        if args.command == "run-fixture":
            run_fixture(args.source, args.destination, args.seal, args.event_ledger)
            return 0
        if args.command == "compare-tree":
            first, second = tree_digest(args.first), tree_digest(args.second)
            print(json.dumps({"first": first, "second": second, "identical": first == second}, sort_keys=True))
            return 0 if first == second else 1
    except PrototypeError as exc:
        print(f"workflowctl: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
