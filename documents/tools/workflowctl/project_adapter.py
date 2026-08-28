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
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from typing import BinaryIO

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


class SessionGateNotSatisfied(ValueError):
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


def write_session_output_exclusive(path: Path, value: object) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as output:
            output.write(stable(value))
    except OSError as error:
        raise engine.PrototypeError(f"cannot create session evidence output: {error}") from error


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
        target = engine.safe_path(root, relative)
        if target == discussion_root or discussion_root in target.parents:
            raise engine.PrototypeError(f"discussion view cannot be {context}: {relative}")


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
    changed_paths = [str(path) for path in implementation.get("changed_paths", [])]
    reject_discussion_receipt_paths(root, changed_paths, "an implementation receipt subject")
    scope.update(changed_paths)
    if event_type == "verification":
        evidence_paths = [str(item["path"]) for item in event.get("evidence", [])]
        reject_discussion_receipt_paths(root, evidence_paths, "verification evidence")
        scope.update(evidence_paths)
        return scope
    if event_type == "conformance":
        scope.add(referenced_receipt(root, ledger, event, "verification_event_id"))
        verification = ledger[str(event["verification_event_id"])]
        evidence_paths = [str(item["path"]) for item in verification.get("evidence", [])]
        reject_discussion_receipt_paths(root, evidence_paths, "verification evidence")
        scope.update(evidence_paths)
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
    if finding.get("code") != EXTERNAL_DEPENDENCY_FINDING_CODE:
        return True
    message = finding.get("message")
    if not isinstance(message, str):
        return True
    match = EXTERNAL_DEPENDENCY_FINDING_MESSAGE.fullmatch(message)
    if match is None:
        return True
    task_id = match.group("task")
    feature_id = match.group("feature")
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
    if args.session_evidence is not None:
        if args.command == "audit":
            print("project-workflow: audit does not accept session evidence", file=sys.stderr)
            return 2
        try:
            report = session_evidence_status(args.root.resolve(), args.session_evidence)
        except SessionGateNotSatisfied as exc:
            print(f"project-workflow: session gate not satisfied: {exc}", file=sys.stderr)
            return 1
        except engine.PrototypeError as exc:
            print(f"project-workflow: {exc}", file=sys.stderr)
            return 2
        if args.command == "check":
            feature_id = next(iter(report["state"]["features"]))
            if args.gate != "planning-ready":
                return 1
            if args.subject_id is not None and args.subject_id != feature_id:
                return 1
        try:
            if args.output:
                write_session_output_exclusive(args.output, report)
            else:
                sys.stdout.write(stable(report))
        except engine.PrototypeError as exc:
            print(f"project-workflow: {exc}", file=sys.stderr)
            return 2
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
