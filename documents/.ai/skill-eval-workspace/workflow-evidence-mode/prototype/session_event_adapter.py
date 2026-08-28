#!/usr/bin/env python3
"""Build a deterministic, non-durable workflow status from session evidence."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


DIGEST_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")
EXPECTED_EVENTS = (
    ("feature-design", "completed"),
    ("feature-assurance-provenance", "pass"),
    ("feature-assurance-implementability", "pass"),
    ("human-approval", "approved"),
)
ROOT_KEYS = {
    "canonical_digest",
    "events",
    "feature_id",
    "repository",
    "schema_version",
    "session_id",
}
EVENT_KEYS = {
    "canonical_digest",
    "feature_id",
    "id",
    "identity",
    "outcome",
    "sequence",
    "session_id",
    "type",
}


class MalformedInput(ValueError):
    """The input cannot be interpreted as the prototype schema."""


class GateNotSatisfied(ValueError):
    """The input is valid but does not satisfy the session gate."""


def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise MalformedInput(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def require_nonempty_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise MalformedInput(f"{field} must be a non-empty string")
    return value


def load_input(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as error:
        raise MalformedInput(f"cannot read input: {error}") from error

    try:
        value = json.loads(raw, object_pairs_hook=reject_duplicate_keys)
    except (json.JSONDecodeError, UnicodeError) as error:
        raise MalformedInput(f"invalid JSON: {error}") from error

    if not isinstance(value, dict):
        raise MalformedInput("input root must be an object")
    if set(value) != ROOT_KEYS:
        missing = sorted(ROOT_KEYS - set(value))
        extra = sorted(set(value) - ROOT_KEYS)
        raise MalformedInput(f"root keys mismatch; missing={missing}, extra={extra}")
    if value["schema_version"] != 1:
        raise MalformedInput("schema_version must be 1")

    for field in ("repository", "feature_id", "session_id"):
        require_nonempty_string(value[field], field)
    digest = require_nonempty_string(value["canonical_digest"], "canonical_digest")
    if not DIGEST_PATTERN.fullmatch(digest):
        raise MalformedInput("canonical_digest must be sha256 followed by 64 lowercase hex characters")
    if not isinstance(value["events"], list):
        raise MalformedInput("events must be an array")
    return value


def validate_event_shape(event: Any, index: int) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise MalformedInput(f"events[{index}] must be an object")
    if set(event) != EVENT_KEYS:
        missing = sorted(EVENT_KEYS - set(event))
        extra = sorted(set(event) - EVENT_KEYS)
        raise MalformedInput(
            f"events[{index}] keys mismatch; missing={missing}, extra={extra}"
        )
    for field in EVENT_KEYS - {"sequence"}:
        require_nonempty_string(event[field], f"events[{index}].{field}")
    if not isinstance(event["sequence"], int) or isinstance(event["sequence"], bool):
        raise MalformedInput(f"events[{index}].sequence must be an integer")
    return event


def validate_gate(value: dict[str, Any]) -> None:
    events = [validate_event_shape(event, index) for index, event in enumerate(value["events"])]
    if len(events) != len(EXPECTED_EVENTS):
        raise GateNotSatisfied(
            f"expected {len(EXPECTED_EVENTS)} events, received {len(events)}"
        )

    ids: set[str] = set()
    identities: list[str] = []
    for index, (event, expected) in enumerate(zip(events, EXPECTED_EVENTS, strict=True)):
        expected_type, expected_outcome = expected
        if event["sequence"] != index + 1:
            raise GateNotSatisfied("event sequence must be exactly 1, 2, 3, 4")
        if event["type"] != expected_type or event["outcome"] != expected_outcome:
            raise GateNotSatisfied(
                f"event {index + 1} must be {expected_type}/{expected_outcome}"
            )
        if event["id"] in ids:
            raise GateNotSatisfied(f"duplicate event id: {event['id']}")
        ids.add(event["id"])
        identities.append(event["identity"])
        for field in ("feature_id", "session_id", "canonical_digest"):
            if event[field] != value[field]:
                raise GateNotSatisfied(f"event {index + 1} {field} does not match root")

    if len(set(identities[:3])) != 3:
        raise GateNotSatisfied(
            "designer, provenance reviewer, and implementability reviewer identities must differ"
        )


def build_status(value: dict[str, Any]) -> dict[str, Any]:
    feature_id = value["feature_id"]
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
        "repository": value["repository"],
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


def write_exclusive(path: Path, status: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as output:
            json.dump(status, output, ensure_ascii=False, indent=2, sort_keys=True)
            output.write("\n")
    except OSError as error:
        raise MalformedInput(f"cannot create output: {error}") from error


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        value = load_input(args.input)
        validate_gate(value)
        write_exclusive(args.output, build_status(value))
    except GateNotSatisfied as error:
        print(f"session gate not satisfied: {error}", file=sys.stderr)
        return 1
    except MalformedInput as error:
        print(f"malformed input or I/O error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
