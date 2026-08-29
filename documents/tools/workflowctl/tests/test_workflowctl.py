from __future__ import annotations

import importlib.util
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock


PROTOTYPE_ROOT = Path(__file__).resolve().parents[1]
LEDGER = PROTOTYPE_ROOT / "trusted" / "ledger.json"
SESSION_STATUS_MOCK = PROTOTYPE_ROOT.parents[1] / ".ai/skill-eval-workspace/workflow-evidence-mode/mock/session-evidence-status.json"
SPEC = importlib.util.spec_from_file_location("workflowctl", PROTOTYPE_ROOT / "workflowctl.py")
assert SPEC is not None and SPEC.loader is not None
workflowctl = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(workflowctl)
sys.modules["workflowctl"] = workflowctl
PROJECT_SPEC = importlib.util.spec_from_file_location("project_adapter", PROTOTYPE_ROOT / "project_adapter.py")
assert PROJECT_SPEC is not None and PROJECT_SPEC.loader is not None
project_adapter = importlib.util.module_from_spec(PROJECT_SPEC)
PROJECT_SPEC.loader.exec_module(project_adapter)


def discussion_html(body: str = "<main>Screen</main>", head: str = "") -> str:
    csp = "default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'"
    return f'<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{csp}">{head}<title>View</title></head><body>{body}</body></html>\n'


class WorkflowPrototypeTest(unittest.TestCase):
    def setUp(self) -> None:
        session = mock.patch.dict(os.environ, {"CODEX_SESSION_ID": "SESSION-001"})
        session.start()
        self.addCleanup(session.stop)

    def fixture_copy(self, name: str) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        temporary = tempfile.TemporaryDirectory()
        destination = Path(temporary.name) / name
        shutil.copytree(PROTOTYPE_ROOT / "fixtures" / name, destination)
        return temporary, destination

    def ledger_copy(self, root: Path) -> tuple[Path, dict]:
        path = root / "test-ledger.json"
        ledger = workflowctl.load_json(LEDGER)
        workflowctl.atomic_write_json(path, ledger)
        return path, ledger

    def write_session_evidence(self, root: Path) -> tuple[Path, dict]:
        feature_id = "FEAT-002"
        canonical_digest = workflowctl.subject_digest(
            root,
            sorted(project_adapter.canonical_scope(root, feature_id)),
        )
        session_id = "SESSION-001"
        events = [
            ("EV-DESIGN", "feature-designer", "completed", "feature-design"),
            ("EV-PROVENANCE", "provenance-reviewer", "pass", "feature-assurance-provenance"),
            ("EV-IMPLEMENTABILITY", "implementability-reviewer", "pass", "feature-assurance-implementability"),
            ("EV-APPROVAL", "human-user", "approved", "human-approval"),
        ]
        value = {
            "canonical_digest": canonical_digest,
            "events": [
                {
                    "canonical_digest": canonical_digest,
                    "feature_id": feature_id,
                    "id": event_id,
                    "identity": identity,
                    "outcome": outcome,
                    "sequence": sequence,
                    "session_id": session_id,
                    "type": event_type,
                }
                for sequence, (event_id, identity, outcome, event_type) in enumerate(events, start=1)
            ],
            "feature_id": feature_id,
            "repository": root.resolve().as_posix(),
            "schema_version": 1,
            "session_id": session_id,
        }
        path = root / "session-evidence.json"
        workflowctl.atomic_write_json(path, value)
        return path, value

    def session_v2_append_fixture(self, root: Path, directory: Path) -> tuple[Path, dict, dict]:
        feature_id = "FEAT-002"
        canonical = workflowctl.subject_digest(root, sorted(project_adapter.canonical_scope(root, feature_id)))
        checkpoint = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
        handoff = project_adapter.digest(root / "documents/features/FEAT-002/implementation-handoff.json")
        value = {
            "canonical_digest": canonical,
            "checkpoint_canonical_digest": project_adapter._git_tree_digest(root, checkpoint, set(project_adapter.canonical_scope(root, feature_id))),
            "checkpoint_handoff_digest": handoff,
            "checkpoint_revision": checkpoint,
            "events": [],
            "handoff_digest": handoff,
            "repository": root.resolve().as_posix(),
            "schema_version": 2,
            "session_id": "SESSION-001",
        }
        for number, event_type, outcome, identity in (
            (1, "feature-design", "completed", "append-designer"),
            (2, "feature-assurance-provenance", "pass", "append-provenance"),
            (3, "feature-assurance-implementability", "pass", "append-implementability"),
            (4, "human-approval", "approved", "append-approver"),
        ):
            event = {
                "canonical_digest": canonical,
                "feature_id": feature_id,
                "id": f"APPEND-{number}",
                "identity": identity,
                "outcome": outcome,
                "sequence": 1,
                "session_id": "SESSION-001",
                "subject_id": feature_id,
                "type": event_type,
                "workflow_sequence": number,
            }
            if event_type == "feature-assurance-provenance":
                event["design_event_id"] = "APPEND-1"
            elif event_type == "feature-assurance-implementability":
                event.update({"design_event_id": "APPEND-1", "provenance_event_id": "APPEND-2"})
            elif event_type == "human-approval":
                event.update({
                    "conversation_message_id": "APPEND-MSG",
                    "implementability_event_id": "APPEND-3",
                    "provenance_event_id": "APPEND-2",
                    "source": "platform-human-event",
                })
            value["events"].append(event)
        retry = dict(value["events"][-1])
        retry.update({
            "conversation_message_id": "承認\n\\\"quoted\"",
            "id": "APPEND-5",
            "identity": "append-approver-retry",
            "sequence": 2,
            "supersedes": "APPEND-4",
            "workflow_sequence": 5,
        })
        evidence = directory / "session-v2.json"
        evidence.write_bytes(workflowctl._stable_bytes(value))
        evidence.chmod(0o600)
        return evidence, value, retry

    def write_verification_evidence(self, root: Path, name: str, revision: str, exit_code: int) -> dict[str, str]:
        path = root / "evidence" / "runs" / name
        workflowctl.atomic_write_json(path, {
            "argv": ["go", "test", "./..."],
            "environment": {"git_revision": revision, "root_relative_cwd": ".", "tool_version": "go fixture"},
            "exit_code": exit_code,
            "input_digests": {},
            "schema_version": 1,
            "stderr_sha256": "sha256:" + "0" * 64,
            "stdout_sha256": "sha256:" + "0" * 64,
        })
        return {"digest": "sha256:" + __import__("hashlib").sha256(path.read_bytes()).hexdigest(), "path": path.relative_to(root).as_posix()}

    def production_checkpoint_fixture(
        self,
        *,
        checkpoint_outcome: str = "pass",
        conformance_outcome: str = "pass",
        two_features: bool = False,
        dependent_task: bool = False,
        multiple_dependencies: bool = False,
        third_task: bool = False,
    ) -> tuple[tempfile.TemporaryDirectory[str], Path, Path, dict, Path, str, str, str]:
        """Build a clean Git repository and complete the production receipt pair."""
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name) / "repository"
        documents = root / "documents"
        for relative in (
            "requirements/requirements.md",
            "planning/feature-map.md",
            "design/architecture.md",
            "features/FEAT-002/requirements.md",
            "features/FEAT-002/design.md",
        ):
            path = documents / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"# {relative}\n", encoding="utf-8")
        task_file = documents / "features/FEAT-002/tasks.md"
        task_file.write_text(
            "# Tasks\n\n## TASK-002-03 Build\n\n"
            "<!-- acceptance-owner: AC-TASK-002-03 -->\n\n"
            "**受け入れ基準:** works\n",
            encoding="utf-8",
        )
        workflowctl.atomic_write_json(documents / "features/FEAT-002/tasks.manifest.json", {
            "feature_id": "FEAT-002",
            "schema_version": 1,
            "tasks": [{
                "acceptance_ids": ["AC-TASK-002-03"],
                "dependencies": [],
                "external_dependencies": [],
                "id": "TASK-002-03",
                "logical_area": "verification",
                "title": "Build",
            }]
            + ([{
                "acceptance_ids": ["AC-TASK-002-04"],
                "dependencies": ["TASK-002-03"] + (["TASK-002-05"] if multiple_dependencies else []),
                "external_dependencies": [],
                "id": "TASK-002-04",
                "logical_area": "verification",
                "title": "Dependent build",
            }] if dependent_task else [])
            + ([{
                "acceptance_ids": ["AC-TASK-002-05"],
                "dependencies": ["TASK-002-03"],
                "external_dependencies": [],
                "id": "TASK-002-05",
                "logical_area": "verification",
                "title": "Later dependent build",
            }] if third_task else []),
        })
        if dependent_task:
            task_file.write_text(
                task_file.read_text(encoding="utf-8")
                + "\n## TASK-002-04 Dependent build\n\n"
                + "<!-- acceptance-owner: AC-TASK-002-04 -->\n\n"
                + "**受け入れ基準:** dependent works\n",
                encoding="utf-8",
            )
            if multiple_dependencies:
                task_file.write_text(
                    task_file.read_text(encoding="utf-8")
                    + "\n## TASK-002-05 Missing prerequisite\n\n"
                    + "<!-- acceptance-owner: AC-TASK-002-05 -->\n\n"
                    + "**受け入れ基準:** missing\n",
                    encoding="utf-8",
                )
                manifest = workflowctl.load_json(documents / "features/FEAT-002/tasks.manifest.json")
                manifest["tasks"].append({
                    "acceptance_ids": ["AC-TASK-002-05"],
                    "dependencies": [],
                    "external_dependencies": [],
                    "id": "TASK-002-05",
                    "logical_area": "verification",
                    "title": "Missing prerequisite",
                })
                workflowctl.atomic_write_json(documents / "features/FEAT-002/tasks.manifest.json", manifest)
            if third_task:
                task_file.write_text(
                    task_file.read_text(encoding="utf-8")
                    + "\n## TASK-002-05 Later dependent build\n\n"
                    + "<!-- acceptance-owner: AC-TASK-002-05 -->\n\n"
                    + "**受け入れ基準:** later\n",
                    encoding="utf-8",
                )
        if two_features:
            feature_three = documents / "features/FEAT-003"
            (feature_three / "requirements.md").parent.mkdir(parents=True, exist_ok=True)
            (feature_three / "requirements.md").write_text("# FEAT-003 requirements\n", encoding="utf-8")
            (feature_three / "design.md").write_text("# FEAT-003 design\n", encoding="utf-8")
            (feature_three / "tasks.md").write_text(
                "# Tasks\n\n## TASK-003-01 Dependent\n\n"
                "<!-- acceptance-owner: AC-TASK-003-01 -->\n\n"
                "**受け入れ基準:** dependent\n",
                encoding="utf-8",
            )
            workflowctl.atomic_write_json(feature_three / "tasks.manifest.json", {
                "feature_id": "FEAT-003",
                "schema_version": 1,
                "tasks": [{
                    "acceptance_ids": ["AC-TASK-003-01"],
                    "dependencies": [],
                    "external_dependencies": [{"feature_id": "FEAT-002", "gate": "implementation-completion"}],
                    "id": "TASK-003-01",
                    "logical_area": "verification",
                    "title": "Dependent",
                }],
            })
        self.assertEqual(project_adapter.generate_handoffs(root, check=False), 0)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "Production Test"], cwd=root, check=True)
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "planning checkpoint"], cwd=root, check=True)

        checkpoint = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True
        ).stdout.strip()
        canonical = workflowctl.subject_digest(root, sorted(project_adapter.canonical_scope(root, "FEAT-002")))
        handoff_path = documents / "features/FEAT-002/implementation-handoff.json"
        handoff = project_adapter.digest(handoff_path)
        raw_directory = tempfile.TemporaryDirectory()
        raw_path = Path(raw_directory.name) / "checkpoint-raw.json"
        capture_command = "pass" if checkpoint_outcome == "pass" else "import sys; sys.exit(1)"
        capture = subprocess.run(
            [
                sys.executable,
                str(PROTOTYPE_ROOT / "capture_command.py"),
                "--root", str(root),
                "--output", str(raw_path),
                "--profile", "checkpoint-verification",
                "--subject-id", "TASK-002-03",
                "--feature-id", "FEAT-002",
                "--checkpoint-revision", checkpoint,
                "--canonical-digest", canonical,
                "--handoff-digest", handoff,
                "--", sys.executable, "-c", capture_command,
            ],
            cwd=PROTOTYPE_ROOT,
            check=False,
            capture_output=True,
            text=True,
            env={**os.environ, "CODEX_SESSION_ID": "SESSION-001"},
        )
        self.assertEqual(capture.returncode, 0 if checkpoint_outcome == "pass" else 1, capture.stderr)
        raw = workflowctl.load_json(raw_path)
        events = workflowctl.load_json(LEDGER)["events"]
        discovery = next(event for event in events if event["id"] == "EV-DISCOVERY")
        discovery["outcome"] = "not_required"
        discovery["assertion"] = "no unresolved technology claim"
        discovery["assertion_digest"] = "sha256:" + hashlib.sha256(discovery["assertion"].encode()).hexdigest()
        event_by_id = {event["id"]: event for event in events}
        ledger_path = Path(temporary.name) / "host-events.json"

        def write_ledger(selected: list[dict]) -> None:
            workflowctl.atomic_write_json(ledger_path, {"events": selected, "schema_version": 2})

        initial = [event_by_id[event_id] for event_id in ("EV-DISCOVERY", "EV-DESIGN", "EV-PROVENANCE", "EV-IMPLEMENTABILITY", "EV-APPROVAL")]
        write_ledger(initial)
        for event_id in ("EV-DISCOVERY", "EV-PROVENANCE", "EV-IMPLEMENTABILITY", "EV-APPROVAL"):
            project_adapter.prepare_project_receipt(root, ledger_path, event_id)
            project_adapter.bind_project_receipt(root, ledger_path, event_id)
            project_adapter.seal_project_receipt(root, ledger_path, event_id)
        subprocess.run(["git", "add", "documents/.ai/workflow/receipts"], cwd=root, check=True)

        checkpoint_event = {
            "approval_event_id": "EV-APPROVAL",
            "assertion": "checkpoint observed from clean repository",
            "assertion_digest": "",
            "canonical_digest": canonical,
            "evidence": [{"digest": project_adapter.digest(raw_path), "path": raw_path.resolve().as_posix()}],
            "handoff_digest": handoff,
            "id": "EV-CHECKPOINT-VERIFY",
            "identity": "checkpoint-verification-agent",
            "observed_revision": checkpoint,
            "outcome": checkpoint_outcome,
            "sequence": 1,
            "session_id": "SESSION-001",
            "source": "orchestrator-run-event",
            "subject_id": "TASK-002-03",
            "tool_version": raw["environment"]["tool_version"],
            "type": "checkpoint-verification",
            "workflow_sequence": 6,
        }
        checkpoint_event["assertion_digest"] = "sha256:" + hashlib.sha256(checkpoint_event["assertion"].encode()).hexdigest()
        conformance_event = {
            "approval_event_id": "EV-APPROVAL",
            "assertion": "checkpoint conforms to approved planning",
            "assertion_digest": "",
            "checkpoint_verification_event_id": checkpoint_event["id"],
            "id": "EV-CHECKPOINT-CONFORMANCE",
            "identity": "checkpoint-conformance-agent",
            "outcome": conformance_outcome,
            "sequence": 1,
            "source": "orchestrator-run-event",
            "subject_id": "TASK-002-03",
            "type": "checkpoint-conformance",
            "workflow_sequence": 7,
        }
        conformance_event["assertion_digest"] = "sha256:" + hashlib.sha256(conformance_event["assertion"].encode()).hexdigest()
        all_events = initial + [checkpoint_event, conformance_event]
        write_ledger(all_events)
        project_adapter.prepare_project_receipt(root, ledger_path, checkpoint_event["id"])
        project_adapter.bind_project_receipt(root, ledger_path, checkpoint_event["id"])
        project_adapter.seal_project_receipt(root, ledger_path, checkpoint_event["id"])
        subprocess.run(["git", "add", "documents/.ai/workflow/receipts"], cwd=root, check=True)
        project_adapter.prepare_project_receipt(root, ledger_path, conformance_event["id"])
        project_adapter.bind_project_receipt(root, ledger_path, conformance_event["id"])
        project_adapter.seal_project_receipt(root, ledger_path, conformance_event["id"])
        self.addCleanup(raw_directory.cleanup)
        return temporary, root, ledger_path, checkpoint_event, raw_path, checkpoint, canonical, handoff

    def production_dependent_attempt_fixture(self, *, later_task: bool = False) -> tuple[tempfile.TemporaryDirectory[str], Path, Path, str, str, list[str]]:
        """Create a real host-ledger pair→dependent attempt ending at a Git HEAD."""
        temporary, root, ledger_path, _pair_event, _raw, checkpoint, _canonical, _handoff = self.production_checkpoint_fixture(
            dependent_task=True,
            third_task=later_task,
        )
        ledger = workflowctl.load_json(ledger_path)
        preflight = {
            "approval_event_id": "EV-APPROVAL",
            "assertion": "dependent implementation start conditions are satisfied",
            "assertion_digest": "",
            "id": "EV-PREFLIGHT-B",
            "identity": "preflight-reviewer-b",
            "outcome": "pass",
            "sequence": 1,
            "source": "orchestrator-run-event",
            "subject_id": "TASK-002-04",
            "type": "preflight",
            "workflow_sequence": 8,
        }
        preflight["assertion_digest"] = "sha256:" + hashlib.sha256(preflight["assertion"].encode()).hexdigest()
        ledger["events"].append(preflight)
        workflowctl.atomic_write_json(ledger_path, ledger)
        project_adapter.prepare_project_receipt(root, ledger_path, preflight["id"])
        project_adapter.bind_project_receipt(root, ledger_path, preflight["id"])
        project_adapter.seal_project_receipt(root, ledger_path, preflight["id"])
        later_preflight = None
        if later_task:
            later_preflight = {
                "approval_event_id": "EV-APPROVAL",
                "assertion": "later implementation start conditions are satisfied",
                "assertion_digest": "",
                "id": "EV-PREFLIGHT-C",
                "identity": "preflight-reviewer-c",
                "outcome": "pass",
                "sequence": 1,
                "source": "orchestrator-run-event",
                "subject_id": "TASK-002-05",
                "type": "preflight",
                "workflow_sequence": 9,
            }
            later_preflight["assertion_digest"] = "sha256:" + hashlib.sha256(later_preflight["assertion"].encode()).hexdigest()
            ledger["events"].append(later_preflight)
            workflowctl.atomic_write_json(ledger_path, ledger)
            project_adapter.prepare_project_receipt(root, ledger_path, later_preflight["id"])
            project_adapter.bind_project_receipt(root, ledger_path, later_preflight["id"])
            project_adapter.seal_project_receipt(root, ledger_path, later_preflight["id"])

        changed_paths = ["backend/usecase/dependent_a.go", "backend/usecase/dependent_b.go"]
        for path in changed_paths:
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("package usecase\n\n// dependent implementation\n", encoding="utf-8")
        subprocess.run(["git", "add", *changed_paths], cwd=root, check=True)
        subprocess.run(["git", "commit", "--only", "-qm", "dependent implementation", "--", *changed_paths], cwd=root, check=True)
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True
        ).stdout.strip()
        blob_digests = {path: project_adapter.digest(root / path) for path in changed_paths}
        implementation = {
            "assertion": "dependent implementation observed",
            "assertion_digest": "",
            "base_revision": checkpoint,
            "changed_paths": changed_paths,
            "current_blob_digests": blob_digests,
            "current_revision": head,
            "head_blob_digests": blob_digests,
            "head_revision": head,
            "id": "EV-IMPLEMENT-B",
            "identity": "implementation-agent-b",
            "outcome": "observed",
            "preflight_event_id": preflight["id"],
            "sequence": 1,
            "source": "orchestrator-run-event",
            "subject_id": "TASK-002-04",
            "type": "implementation",
            "workflow_sequence": 10,
        }
        implementation["assertion_digest"] = "sha256:" + hashlib.sha256(implementation["assertion"].encode()).hexdigest()
        ledger["events"].append(implementation)
        later_implementation = None
        if later_preflight is not None:
            later_implementation = dict(implementation)
            later_implementation.update({
                "assertion": "later implementation observed",
                "id": "EV-IMPLEMENT-C",
                "identity": "implementation-agent-c",
                "preflight_event_id": later_preflight["id"],
                "subject_id": "TASK-002-05",
            })
            later_implementation["assertion_digest"] = "sha256:" + hashlib.sha256(later_implementation["assertion"].encode()).hexdigest()
            later_implementation["workflow_sequence"] = 11
            ledger["events"].append(later_implementation)
        workflowctl.atomic_write_json(ledger_path, ledger)

        raw_directory = tempfile.TemporaryDirectory()
        raw_path = Path(raw_directory.name) / "verification.json"
        capture = subprocess.run(
            [
                sys.executable,
                str(PROTOTYPE_ROOT / "capture_command.py"),
                "--root", str(root),
                "--output", str(raw_path),
                "--profile", "verification",
                "--", sys.executable, "-c", "pass",
            ],
            cwd=PROTOTYPE_ROOT,
            check=False,
            capture_output=True,
            text=True,
            env={**os.environ, "CODEX_SESSION_ID": "SESSION-001"},
        )
        self.assertEqual(capture.returncode, 0, capture.stderr)
        verification = {
            "assertion": "dependent verification passed",
            "assertion_digest": "",
            "evidence": [{"digest": project_adapter.digest(raw_path), "path": raw_path.resolve().as_posix()}],
            "id": "EV-VERIFY-B",
            "identity": "verification-agent-b",
            "implementation_event_id": implementation["id"],
            "outcome": "pass",
            "sequence": 1,
            "source": "orchestrator-run-event",
            "subject_id": "TASK-002-04",
            "type": "verification",
            "workflow_sequence": 12,
            "tool_version": "capture fixture",
        }
        verification["assertion_digest"] = "sha256:" + hashlib.sha256(verification["assertion"].encode()).hexdigest()
        conformance = {
            "assertion": "dependent implementation conforms",
            "assertion_digest": "",
            "id": "EV-CONFORMANCE-B",
            "identity": "conformance-reviewer-b",
            "implementation_event_id": implementation["id"],
            "outcome": "pass",
            "sequence": 1,
            "source": "orchestrator-run-event",
            "subject_id": "TASK-002-04",
            "type": "conformance",
            "verification_event_id": verification["id"],
            "workflow_sequence": 13,
        }
        conformance["assertion_digest"] = "sha256:" + hashlib.sha256(conformance["assertion"].encode()).hexdigest()
        ledger["events"].extend([verification, conformance])
        workflowctl.atomic_write_json(ledger_path, ledger)
        for event in (verification, conformance):
            project_adapter.prepare_project_receipt(root, ledger_path, event["id"])
            project_adapter.bind_project_receipt(root, ledger_path, event["id"])
            project_adapter.seal_project_receipt(root, ledger_path, event["id"])
        self.addCleanup(raw_directory.cleanup)
        return temporary, root, ledger_path, head, checkpoint, changed_paths

    def test_production_host_checkpoint_pair_subject_excludes_raw(self) -> None:
        temporary, root, ledger_path, checkpoint_event, raw_path, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
        self.addCleanup(temporary.cleanup)
        verification_receipt = workflowctl.load_json(project_adapter.receipt_path(root, checkpoint_event))
        self.assertEqual(verification_receipt["evidence"][0]["path"], raw_path.resolve().as_posix())
        self.assertNotIn(raw_path.resolve().as_posix(), verification_receipt["subject"]["paths"])
        self.assertTrue(project_adapter.valid_current_receipt(root, workflowctl.load_event_ledger(ledger_path), "checkpoint-verification", "TASK-002-03"))
        conformance = workflowctl.load_json(ledger_path)["events"][-1]
        conformance_receipt = workflowctl.load_json(project_adapter.receipt_path(root, conformance))
        self.assertNotIn(raw_path.resolve().as_posix(), conformance_receipt["subject"]["paths"])
        self.assertEqual(project_adapter.status(root, ledger_path)["finding_count"], 0)

    def test_production_checkpoint_pair_does_not_unlock_attested_task(self) -> None:
        temporary, root, ledger_path, _event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
        self.addCleanup(temporary.cleanup)
        report = project_adapter.status(root, ledger_path)
        task = report["state"]["features"]["FEAT-002"]["tasks"]["TASK-002-03"]
        self.assertEqual(task["start_gate"], "blocked")
        self.assertEqual(task["completion_gate"], "blocked")

    def test_production_checkpoint_pair_is_not_fresh_normal_completion(self) -> None:
        temporary, root, ledger_path, _event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
        self.addCleanup(temporary.cleanup)
        ledger = workflowctl.load_event_ledger(ledger_path)
        self.assertIsNone(workflowctl.current_event(ledger, "implementation", "TASK-002-03"))
        report = project_adapter.status(root, ledger_path)
        self.assertNotIn("FEAT-002", report["state"]["implementation_completed_features"])

    def test_production_checkpoint_cli_gates_are_fail_closed_for_pair(self) -> None:
        temporary, root, ledger_path, _event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
        self.addCleanup(temporary.cleanup)
        for gate in ("implementation-start", "implementation-completion"):
            self.assertEqual(
                project_adapter.main([
                    "check", str(root), "--event-ledger", str(ledger_path),
                    "--gate", gate, "--subject-id", "TASK-002-03",
                ]),
                1,
                gate,
            )
        self.assertEqual(
            project_adapter.main([
                "check", str(root), "--event-ledger", str(ledger_path),
                "--gate", "implementation-completion", "--subject-id", "FEAT-002",
            ]),
            1,
        )

    def test_production_checkpoint_does_not_unlock_external_feature_dependency(self) -> None:
        temporary, root, ledger_path, _event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture(two_features=True)
        self.addCleanup(temporary.cleanup)
        report = project_adapter.status(root, ledger_path)
        dependent = report["state"]["features"]["FEAT-003"]["tasks"]["TASK-003-01"]
        self.assertEqual(dependent["start_gate"], "blocked")
        self.assertEqual(
            project_adapter.main([
                "check", str(root), "--event-ledger", str(ledger_path),
                "--gate", "implementation-start", "--subject-id", "TASK-003-01",
            ]),
            1,
        )

    def test_production_checkpoint_head_advance_is_rejected(self) -> None:
        temporary, root, ledger_path, event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
        self.addCleanup(temporary.cleanup)
        (root / "after-checkpoint.txt").write_text("advanced\n", encoding="utf-8")
        subprocess.run(["git", "add", "after-checkpoint.txt"], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "advance"], cwd=root, check=True)
        with self.assertRaises(workflowctl.PrototypeError):
            project_adapter.prepare_project_receipt(root, ledger_path, event["id"])

    def test_production_checkpoint_stale_approval_is_rejected(self) -> None:
        temporary, root, ledger_path, event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
        self.addCleanup(temporary.cleanup)
        ledger = workflowctl.load_json(ledger_path)
        approval = next(item for item in ledger["events"] if item["id"] == "EV-APPROVAL")
        approval["assertion"] = "stale approval"
        approval["assertion_digest"] = "sha256:" + hashlib.sha256(approval["assertion"].encode()).hexdigest()
        workflowctl.atomic_write_json(ledger_path, ledger)
        with self.assertRaises(workflowctl.PrototypeError):
            project_adapter.prepare_project_receipt(root, ledger_path, event["id"])

    def test_production_checkpoint_missing_conformance_is_blocking(self) -> None:
        temporary, root, ledger_path, event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
        self.addCleanup(temporary.cleanup)
        conformance = next(item for item in workflowctl.load_json(ledger_path)["events"] if item["type"] == "checkpoint-conformance")
        project_adapter.receipt_path(root, conformance).unlink()
        codes = {item["code"] for item in project_adapter.status(root, ledger_path)["findings"]}
        self.assertIn("WF-PROJECT-CHECKPOINT-RECEIPT-STALE", codes)

    def test_production_checkpoint_order_and_identity_are_fail_closed(self) -> None:
        for mutation in ("order", "identity"):
            with self.subTest(mutation=mutation):
                temporary, root, ledger_path, event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
                ledger = workflowctl.load_json(ledger_path)
                conformance = next(item for item in ledger["events"] if item["type"] == "checkpoint-conformance")
                if mutation == "order":
                    conformance["workflow_sequence"] = 5
                else:
                    conformance["identity"] = event["identity"]
                workflowctl.atomic_write_json(ledger_path, ledger)
                with self.assertRaises(workflowctl.PrototypeError):
                    project_adapter.prepare_project_receipt(root, ledger_path, conformance["id"])
                temporary.cleanup()

    def test_production_checkpoint_failed_and_changes_requested_are_routable(self) -> None:
        for outcome in ("failed", "changes_requested"):
            with self.subTest(outcome=outcome):
                temporary, root, ledger_path, event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture(
                    checkpoint_outcome="failed" if outcome == "failed" else "pass",
                    conformance_outcome="pass" if outcome == "failed" else "changes_requested",
                )
                ledger = workflowctl.load_json(ledger_path)
                target_id = event["id"] if outcome == "failed" else "EV-CHECKPOINT-CONFORMANCE"
                target = next(item for item in ledger["events"] if item["id"] == target_id)
                final_path = project_adapter.receipt_path(root, target)
                sealed_bytes = final_path.read_bytes()
                state, _identity, _event = project_adapter.current_receipt_state(
                    root, workflowctl.load_event_ledger(ledger_path), target["type"], target["subject_id"]
                )
                self.assertEqual(state, outcome)
                target["assertion"] = "attempted post-seal mutation"
                target["assertion_digest"] = "sha256:" + hashlib.sha256(target["assertion"].encode()).hexdigest()
                workflowctl.atomic_write_json(ledger_path, ledger)
                report = project_adapter.status(root, ledger_path)
                self.assertIn("WF-PROJECT-CHECKPOINT-RECEIPT-STALE", {item["code"] for item in report["findings"]})
                self.assertEqual(
                    report["state"]["features"]["FEAT-002"]["tasks"]["TASK-002-03"]["completion_gate"],
                    "blocked",
                )
                self.assertEqual(final_path.read_bytes(), sealed_bytes)
                temporary.cleanup()

    def test_production_checkpoint_raw_security_matrix(self) -> None:
        mutations = {
            "mode": lambda value, raw: raw.chmod(0o644),
            "session": lambda value, raw: value.update({"session_id": "SESSION-OTHER"}),
            "repository": lambda value, raw: value.update({"repository": "/outside"}),
            "cwd": lambda value, raw: value.update({"cwd": "/outside"}),
            "revision": lambda value, raw: value.update({"revision": "0" * 40}),
            "input": lambda value, raw: value["input_digests"].update({"requirements/requirements.md": "sha256:" + "0" * 64}),
            "projection": lambda value, raw: value.update({"comparison_projection_sha256": "sha256:" + "0" * 64}),
            "binding": lambda value, raw: value["binding"].update({"subject_id": "TASK-002-01"}),
        }
        for mutation, mutate in mutations.items():
            with self.subTest(mutation=mutation):
                temporary, root, ledger_path, event, raw_path, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
                ledger = workflowctl.load_json(ledger_path)
                if mutation == "mode":
                    mutate({}, raw_path)
                else:
                    raw = workflowctl.load_json(raw_path)
                    mutate(raw, raw_path)
                    workflowctl.atomic_write_json(raw_path, raw)
                if mutation != "mode":
                    checkpoint = next(item for item in ledger["events"] if item["id"] == event["id"])
                    checkpoint["evidence"][0]["digest"] = project_adapter.digest(raw_path)
                    workflowctl.atomic_write_json(ledger_path, ledger)
                with self.assertRaises((workflowctl.PrototypeError, project_adapter.SessionGateNotSatisfied)):
                    project_adapter.prepare_project_receipt(root, ledger_path, event["id"])
                temporary.cleanup()

    def test_production_checkpoint_raw_owner_mismatch_is_rejected(self) -> None:
        temporary, root, ledger_path, event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
        self.addCleanup(temporary.cleanup)
        with mock.patch.object(project_adapter.os, "geteuid", return_value=os.getuid() + 1):
            with self.assertRaisesRegex(project_adapter.SessionGateNotSatisfied, "owner"):
                project_adapter.validate_host_checkpoint_event(
                    root, workflowctl.load_event_ledger(ledger_path), event
                )

    def test_production_checkpoint_raw_symlink_input_and_output_are_rejected(self) -> None:
        for mutation in ("symlink", "input", "output"):
            with self.subTest(mutation=mutation):
                temporary, root, ledger_path, event, raw_path, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
                if mutation == "symlink":
                    target = raw_path.with_name("raw-target.json")
                    shutil.copyfile(raw_path, target)
                    raw_path.unlink()
                    raw_path.symlink_to(target)
                else:
                    raw = workflowctl.load_json(raw_path)
                    if mutation == "input":
                        raw["input_digests"]["requirements/requirements.md"] = project_adapter.digest(root / "documents/requirements/requirements.md")
                    else:
                        raw["stdout_sha256"] = "sha256:" + "0" * 64
                    workflowctl.atomic_write_json(raw_path, raw)
                with self.assertRaises((workflowctl.PrototypeError, project_adapter.SessionGateNotSatisfied)):
                    project_adapter.prepare_project_receipt(root, ledger_path, event["id"])
                temporary.cleanup()

    def test_production_checkpoint_canonical_and_handoff_binding_are_rejected(self) -> None:
        for field in ("canonical_digest", "handoff_digest"):
            with self.subTest(field=field):
                temporary, root, ledger_path, event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
                ledger = workflowctl.load_json(ledger_path)
                target = next(item for item in ledger["events"] if item["id"] == event["id"])
                target[field] = "sha256:" + "0" * 64
                workflowctl.atomic_write_json(ledger_path, ledger)
                with self.assertRaises(workflowctl.PrototypeError):
                    project_adapter.prepare_project_receipt(root, ledger_path, event["id"])
                temporary.cleanup()

    def test_production_checkpoint_discussion_path_cannot_enter_raw_scope(self) -> None:
        temporary, root, _ledger_path, event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
        self.addCleanup(temporary.cleanup)
        discussion = root / "documents/discussion-views/FEAT-002/view.html"
        discussion.parent.mkdir(parents=True)
        discussion.write_text("view\n", encoding="utf-8")
        forged = dict(event)
        forged["evidence"] = [{"digest": project_adapter.digest(discussion), "path": discussion.resolve().as_posix()}]
        with self.assertRaises(workflowctl.PrototypeError):
            project_adapter.project_scope(root, workflowctl.load_event_ledger(_ledger_path), forged)

    def test_production_checkpoint_retry_cannot_reuse_old_conformance(self) -> None:
        temporary, root, ledger_path, event, _raw, checkpoint, canonical, handoff = self.production_checkpoint_fixture()
        ledger = workflowctl.load_json(ledger_path)
        retry = dict(event)
        retry.update({
            "id": "EV-CHECKPOINT-VERIFY-RETRY",
            "identity": "checkpoint-verification-agent-retry",
            "sequence": 2,
            "supersedes": event["id"],
            "workflow_sequence": 8,
        })
        ledger["events"].append(retry)
        workflowctl.atomic_write_json(ledger_path, ledger)
        conformance = next(item for item in ledger["events"] if item["type"] == "checkpoint-conformance")
        with self.assertRaises(workflowctl.PrototypeError):
            project_adapter.prepare_project_receipt(root, ledger_path, conformance["id"])
        temporary.cleanup()

    def test_production_checkpoint_v1_raw_v2_ledger_host_receipt_compatibility(self) -> None:
        temporary, root, ledger_path, event, raw_path, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
        self.addCleanup(temporary.cleanup)
        self.assertEqual(workflowctl.load_json(raw_path)["schema_version"], 1)
        self.assertEqual(workflowctl.load_json(ledger_path)["schema_version"], 2)
        self.assertEqual(workflowctl.load_json(project_adapter.receipt_path(root, event))["schema_version"], 3)

    def test_production_pair_to_dependent_task_completion_uses_real_head_and_temp_raw(self) -> None:
        temporary, root, ledger_path, head, checkpoint, changed_paths = self.production_dependent_attempt_fixture()
        self.addCleanup(temporary.cleanup)
        self.assertNotEqual(head, checkpoint)
        implementation = next(event for event in workflowctl.load_json(ledger_path)["events"] if event["id"] == "EV-IMPLEMENT-B")
        self.assertEqual(implementation["changed_paths"], changed_paths)
        self.assertEqual(set(implementation["head_blob_digests"]), set(changed_paths))
        self.assertEqual(implementation["head_revision"], head)
        report = project_adapter.status(root, ledger_path)
        dependent = report["state"]["features"]["FEAT-002"]["tasks"]["TASK-002-04"]
        self.assertEqual(dependent["start_gate"], "ready")
        self.assertEqual(dependent["completion_gate"], "verified")
        self.assertEqual(report["state"]["features"]["FEAT-002"]["tasks"]["TASK-002-03"]["completion_gate"], "blocked")
        self.assertNotEqual(report["state"]["features"]["FEAT-002"]["current_gate"], "implementation_completed")
        self.assertEqual(
            project_adapter.main([
                "check", str(root), "--event-ledger", str(ledger_path),
                "--gate", "implementation-completion", "--subject-id", "TASK-002-04",
            ]),
            0,
        )
    def test_production_frozen_attempt_status_and_completion_cli_use_post_head_current(self) -> None:
        temporary, root, ledger_path, head, _checkpoint, _changed_paths = self.production_dependent_attempt_fixture()
        self.addCleanup(temporary.cleanup)
        ledger = workflowctl.load_json(ledger_path)
        implementation = next(event for event in ledger["events"] if event["id"] == "EV-IMPLEMENT-B")
        verification = next(event for event in ledger["events"] if event["id"] == "EV-VERIFY-B")
        conformance = next(event for event in ledger["events"] if event["id"] == "EV-CONFORMANCE-B")

        workflow_path = root / "documents/tools/workflowctl/README.md"
        workflow_path.parent.mkdir(parents=True, exist_ok=True)
        workflow_path.write_text("workflow-only post-head change\n", encoding="utf-8")
        subprocess.run(["git", "add", str(workflow_path.relative_to(root))], cwd=root, check=True)
        subprocess.run(
            ["git", "commit", "--only", "-qm", "workflow-only post-head change", "--", str(workflow_path.relative_to(root))],
            cwd=root,
            check=True,
        )
        current = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True).stdout.strip()
        implementation["current_revision"] = current

        raw_directory = tempfile.TemporaryDirectory()
        self.addCleanup(raw_directory.cleanup)
        raw_path = Path(raw_directory.name) / "verification.json"
        capture = subprocess.run(
            [
                sys.executable,
                str(PROTOTYPE_ROOT / "capture_command.py"),
                "--root", str(root),
                "--output", str(raw_path),
                "--profile", "verification",
                "--implementation-event-id", implementation["id"],
                "--revision", current,
                "--", sys.executable, "-c", "pass",
            ],
            cwd=PROTOTYPE_ROOT,
            check=False,
            capture_output=True,
            text=True,
            env={**os.environ, "CODEX_SESSION_ID": "SESSION-001"},
        )
        self.assertEqual(capture.returncode, 0, capture.stderr)
        raw = workflowctl.load_json(raw_path)
        verification["evidence"] = [{"digest": project_adapter.digest(raw_path), "path": raw_path.resolve().as_posix()}]
        verification["tool_version"] = raw["environment"]["tool_version"]
        for event in (verification, conformance):
            final = project_adapter.receipt_path(root, event)
            staging = project_adapter.receipt_path(root, event, staging=True)
            lock = final.with_suffix(final.suffix + ".lock")
            for path in (final, staging, lock):
                if path.exists() or path.is_symlink():
                    path.unlink()
        workflowctl.atomic_write_json(ledger_path, ledger)
        for event in (verification, conformance):
            project_adapter.prepare_project_receipt(root, ledger_path, event["id"])
            project_adapter.bind_project_receipt(root, ledger_path, event["id"])
            project_adapter.seal_project_receipt(root, ledger_path, event["id"])

        report = project_adapter.status(root, ledger_path)
        task = report["state"]["features"]["FEAT-002"]["tasks"]["TASK-002-04"]
        self.assertEqual(task["completion_gate"], "verified")
        self.assertEqual(
            project_adapter.main([
                "status", str(root), "--event-ledger", str(ledger_path),
            ]),
            0,
        )
        self.assertEqual(
            project_adapter.main([
                "check", str(root), "--event-ledger", str(ledger_path),
                "--gate", "implementation-completion", "--subject-id", "TASK-002-04",
            ]),
            0,
        )

        workflow_path.write_text("workflow-only effective current\n", encoding="utf-8")
        subprocess.run(["git", "add", str(workflow_path.relative_to(root))], cwd=root, check=True)
        subprocess.run(
            ["git", "commit", "--only", "-qm", "advance effective current", "--", str(workflow_path.relative_to(root))],
            cwd=root,
            check=True,
        )
        effective_current = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True,
        ).stdout.strip()
        stale_report = project_adapter.status(root, ledger_path)
        stale_task = stale_report["state"]["features"]["FEAT-002"]["tasks"]["TASK-002-04"]
        self.assertEqual(stale_task["completion_gate"], "blocked")
        self.assertIn("WF-PROJECT-VERIFICATION-STALE", {item["code"] for item in stale_report["findings"]})

        old_receipt_path = project_adapter.receipt_path(root, verification)
        old_receipt_bytes = old_receipt_path.read_bytes()
        tampered_receipt = workflowctl.load_json(old_receipt_path)
        tampered_receipt["subject"]["digest"] = "sha256:" + "0" * 64
        workflowctl.atomic_write_json(old_receipt_path, tampered_receipt)
        tampered_report = project_adapter.status(root, ledger_path)
        self.assertIn("WF-PROJECT-RECEIPT-LIFECYCLE-BLOCKED", {item["code"] for item in tampered_report["findings"]})
        old_receipt_path.write_bytes(old_receipt_bytes)

        retry_raw_path = Path(raw_directory.name) / "verification-retry.json"
        retry_capture = subprocess.run(
            [
                sys.executable,
                str(PROTOTYPE_ROOT / "capture_command.py"),
                "--root", str(root),
                "--output", str(retry_raw_path),
                "--profile", "verification",
                "--implementation-event-id", implementation["id"],
                "--revision", effective_current,
                "--", sys.executable, "-c", "pass",
            ],
            cwd=PROTOTYPE_ROOT,
            check=False,
            capture_output=True,
            text=True,
            env={**os.environ, "CODEX_SESSION_ID": "SESSION-001"},
        )
        self.assertEqual(retry_capture.returncode, 0, retry_capture.stderr)
        retry_raw = workflowctl.load_json(retry_raw_path)
        retry_verification = dict(verification)
        retry_verification.update({
            "assertion": "effective current verification passed",
            "evidence": [{"digest": project_adapter.digest(retry_raw_path), "path": retry_raw_path.resolve().as_posix()}],
            "id": "EV-VERIFY-B-2",
            "identity": "verification-agent-b-retry",
            "sequence": 2,
            "supersedes": verification["id"],
            "tool_version": retry_raw["environment"]["tool_version"],
            "workflow_sequence": 14,
        })
        retry_verification["assertion_digest"] = "sha256:" + hashlib.sha256(retry_verification["assertion"].encode()).hexdigest()
        retry_conformance = dict(conformance)
        retry_conformance.update({
            "assertion": "effective current conformance passed",
            "id": "EV-CONFORMANCE-B-2",
            "identity": "conformance-reviewer-b-retry",
            "sequence": 2,
            "supersedes": conformance["id"],
            "verification_event_id": retry_verification["id"],
            "workflow_sequence": 15,
        })
        retry_conformance["assertion_digest"] = "sha256:" + hashlib.sha256(retry_conformance["assertion"].encode()).hexdigest()
        ledger["events"].extend([retry_verification, retry_conformance])
        workflowctl.atomic_write_json(ledger_path, ledger)
        for event in (retry_verification, retry_conformance):
            project_adapter.prepare_project_receipt(root, ledger_path, event["id"])
            project_adapter.bind_project_receipt(root, ledger_path, event["id"])
            project_adapter.seal_project_receipt(root, ledger_path, event["id"])
        retry_report = project_adapter.status(root, ledger_path)
        self.assertEqual(
            retry_report["state"]["features"]["FEAT-002"]["tasks"]["TASK-002-04"]["completion_gate"],
            "verified",
            retry_report,
        )

        superseded_receipt = project_adapter.receipt_path(root, verification)
        superseded_bytes = superseded_receipt.read_bytes()
        superseded_value = workflowctl.load_json(superseded_receipt)
        superseded_value["subject"]["digest"] = "sha256:" + "0" * 64
        workflowctl.atomic_write_json(superseded_receipt, superseded_value)
        superseded_report = project_adapter.status(root, ledger_path)
        self.assertIn(
            "WF-PROJECT-RECEIPT-LIFECYCLE-BLOCKED",
            {item["code"] for item in superseded_report["findings"]},
        )
        superseded_receipt.write_bytes(superseded_bytes)

        workflow_path.write_text("workflow-only effective current again\n", encoding="utf-8")
        subprocess.run(["git", "add", str(workflow_path.relative_to(root))], cwd=root, check=True)
        subprocess.run(
            ["git", "commit", "--only", "-qm", "advance effective current again", "--", str(workflow_path.relative_to(root))],
            cwd=root,
            check=True,
        )
        further_report = project_adapter.status(root, ledger_path)
        self.assertEqual(
            further_report["state"]["features"]["FEAT-002"]["tasks"]["TASK-002-04"]["completion_gate"],
            "blocked",
        )

    def test_production_host_clean_status_allows_only_current_receipts(self) -> None:
        temporary, root, ledger_path, _head, _checkpoint, _paths = self.production_dependent_attempt_fixture()
        self.addCleanup(temporary.cleanup)
        cases = {
            "product": root / "backend/usecase/product-dirty.go",
            "raw": root / "evidence/runs/unreferenced.json",
            "unknown_receipt": root / "documents/.ai/workflow/receipts/FEAT-002/unknown.json",
        }
        for name, target in cases.items():
            with self.subTest(name=name):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("dirty\n", encoding="utf-8")
                report = project_adapter.status(root, ledger_path)
                self.assertNotEqual(
                    project_adapter.main([
                        "check", str(root), "--event-ledger", str(ledger_path),
                        "--gate", "implementation-completion", "--subject-id", "TASK-002-04",
                    ]),
                    0,
                )
                self.assertTrue(report["finding_count"] >= 0)
                target.unlink()

    def test_production_host_rejects_mutated_or_unreferenced_sealed_receipt(self) -> None:
        temporary, root, ledger_path, _head, _checkpoint, _paths = self.production_dependent_attempt_fixture()
        self.addCleanup(temporary.cleanup)
        receipt = project_adapter.receipt_path(
            root,
            next(event for event in workflowctl.load_json(ledger_path)["events"] if event["id"] == "EV-VERIFY-B"),
        )
        original = receipt.read_bytes()
        receipt.write_bytes(original + b"mutated\n")
        report = project_adapter.status(root, ledger_path)
        self.assertEqual(
            project_adapter.main([
                "check", str(root), "--event-ledger", str(ledger_path),
                "--gate", "implementation-completion", "--subject-id", "TASK-002-04",
            ]),
            1,
        )
        self.assertEqual(report["state"]["features"]["FEAT-002"]["tasks"]["TASK-002-04"]["completion_gate"], "blocked")
        receipt.write_bytes(original)

    def test_production_host_receipt_exclusion_requires_valid_lifecycle_artifacts(self) -> None:
        temporary, root, ledger_path, event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
        self.addCleanup(temporary.cleanup)
        final = project_adapter.receipt_path(root, event)
        staging = project_adapter.receipt_path(root, event, staging=True)
        lock = final.with_suffix(final.suffix + ".lock")
        self.assertTrue(final.is_file())
        self.assertFalse(staging.exists())
        self.assertTrue(lock.is_file())
        self.assertEqual(lock.stat().st_size, 0)
        self.assertEqual(project_adapter.status(root, ledger_path)["finding_count"], 0)

        for mutation in ("staging-bytes", "staging-wrong-event", "staging-wrong-upstream", "unreferenced-final", "unknown-lock", "lock-nonempty", "lock-mode", "lock-symlink"):
            with self.subTest(mutation=mutation):
                if mutation == "staging-bytes":
                    staging.parent.mkdir(parents=True, exist_ok=True)
                    staging.write_bytes(b"not json\n")
                elif mutation == "staging-wrong-event":
                    staging.parent.mkdir(parents=True, exist_ok=True)
                    value = workflowctl.load_json(final)
                    value["event_id"] = "EV-UNKNOWN"
                    workflowctl.atomic_write_json(staging, value)
                elif mutation == "staging-wrong-upstream":
                    staging.parent.mkdir(parents=True, exist_ok=True)
                    value = workflowctl.load_json(final)
                    value["upstream_events"] = {}
                    workflowctl.atomic_write_json(staging, value)
                elif mutation == "unreferenced-final":
                    target = final.with_name("unreferenced.json")
                    target.write_bytes(final.read_bytes())
                elif mutation == "unknown-lock":
                    target = final.with_name("unreferenced.json.lock")
                    target.write_bytes(b"")
                elif mutation == "lock-nonempty":
                    lock.write_bytes(b"unexpected lock content\n")
                elif mutation == "lock-mode":
                    lock.chmod(0o600)
                else:
                    target = lock.with_name("final-lock-target")
                    target.write_bytes(b"")
                    lock.unlink()
                    lock.symlink_to(target)
                report = project_adapter.status(root, ledger_path)
                self.assertGreater(report["finding_count"], 0)
                self.assertEqual(
                    project_adapter.main([
                        "check", str(root), "--event-ledger", str(ledger_path),
                        "--gate", "implementation-start", "--subject-id", "TASK-002-03",
                    ]),
                    1,
                )
                if staging.exists():
                    staging.unlink()
                staging_lock = staging.with_suffix(staging.suffix + ".lock")
                if staging_lock.exists():
                    staging_lock.unlink()
                if lock.is_symlink():
                    lock.unlink()
                    lock.write_bytes(b"")
                lock.chmod(0o644)
                target = lock.with_name("final-lock-target")
                if target.exists():
                    target.unlink()
                for unknown in (final.with_name("unreferenced.json"), final.with_name("unreferenced.json.lock")):
                    if unknown.exists():
                        unknown.unlink()

        temporary, root, ledger_path, _event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture(
            dependent_task=True,
        )
        self.addCleanup(temporary.cleanup)
        preflight = {
            "approval_event_id": "EV-APPROVAL",
            "assertion": "staging preflight is valid",
            "assertion_digest": "",
            "id": "EV-PREFLIGHT-STAGING",
            "identity": "staging-preflight-reviewer",
            "outcome": "pass",
            "sequence": 1,
            "source": "orchestrator-run-event",
            "subject_id": "TASK-002-04",
            "type": "preflight",
            "workflow_sequence": 8,
        }
        preflight["assertion_digest"] = "sha256:" + hashlib.sha256(preflight["assertion"].encode()).hexdigest()
        ledger = workflowctl.load_json(ledger_path)
        ledger["events"].append(preflight)
        workflowctl.atomic_write_json(ledger_path, ledger)
        project_adapter.prepare_project_receipt(root, ledger_path, preflight["id"])
        project_adapter.bind_project_receipt(root, ledger_path, preflight["id"])
        staging = project_adapter.receipt_path(root, preflight, staging=True)
        self.assertTrue(staging.is_file())
        self.assertFalse(project_adapter.receipt_path(root, preflight).exists())
        self.assertEqual(project_adapter.status(root, ledger_path)["finding_count"], 0)
        project_adapter.seal_project_receipt(root, ledger_path, preflight["id"])
        self.assertFalse(staging.exists())

    def test_production_frozen_attempt_matrix_is_fail_closed(self) -> None:
        mutations = ("missing", "extra", "deleted", "current-drift", "base", "head", "ancestry", "dirty")
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                temporary, root, ledger_path, _head, checkpoint, changed_paths = self.production_dependent_attempt_fixture()
                ledger = workflowctl.load_json(ledger_path)
                implementation = next(event for event in ledger["events"] if event["id"] == "EV-IMPLEMENT-B")
                original_event = json.loads(json.dumps(implementation))
                target = root / changed_paths[0]
                if mutation == "missing":
                    implementation["changed_paths"] = changed_paths[1:]
                elif mutation == "extra":
                    implementation["changed_paths"] = changed_paths + ["backend/usecase/extra.go"]
                elif mutation == "deleted":
                    target.unlink()
                elif mutation == "current-drift":
                    target.write_text("package usecase\n\n// drift\n", encoding="utf-8")
                elif mutation == "base":
                    implementation["base_revision"] = implementation["head_revision"]
                elif mutation == "head":
                    implementation["head_revision"] = "0" * 40
                elif mutation == "ancestry":
                    implementation["base_revision"] = implementation["head_revision"]
                elif mutation == "dirty":
                    target.write_text("package usecase\n\n// dirty\n", encoding="utf-8")
                workflowctl.atomic_write_json(ledger_path, ledger)
                report = project_adapter.status(root, ledger_path)
                task = report["state"]["features"]["FEAT-002"]["tasks"]["TASK-002-04"]
                self.assertEqual(task["completion_gate"], "blocked")
                self.assertEqual(
                    project_adapter.main([
                        "check", str(root), "--event-ledger", str(ledger_path),
                        "--gate", "implementation-completion", "--subject-id", "TASK-002-04",
                    ]),
                    1,
                )
                if mutation == "deleted":
                    target.write_text("package usecase\n\n// dependent implementation\n", encoding="utf-8")
                elif mutation in {"current-drift", "dirty"}:
                    target.write_bytes(subprocess.run(["git", "show", f"{original_event['head_revision']}:{changed_paths[0]}"], cwd=root, check=True, capture_output=True).stdout)
                temporary.cleanup()

    def test_implementation_history_ordinary_shape_is_compatible(self) -> None:
        temporary, root, ledger_path, _head, _checkpoint, _changed_paths = self.production_dependent_attempt_fixture()
        self.addCleanup(temporary.cleanup)
        ledger = workflowctl.load_json(ledger_path)
        implementation = next(event for event in ledger["events"] if event["id"] == "EV-IMPLEMENT-B")
        implementation.pop("head_blob_digests")
        implementation.pop("current_blob_digests")
        history = workflowctl.validate_implementation_history(root, implementation, check_clean=False)
        self.assertEqual(history["head_revision"], history["current_revision"])

    def test_implementation_history_post_head_allowlist_and_boundary_matrix(self) -> None:
        temporary, root, ledger_path, _head, _checkpoint, _changed_paths = self.production_dependent_attempt_fixture()
        self.addCleanup(temporary.cleanup)
        ledger = workflowctl.load_json(ledger_path)
        implementation = next(event for event in ledger["events"] if event["id"] == "EV-IMPLEMENT-B")

        allowed = root / "documents/tools/workflowctl/README.md"
        capture_allowed = root / "documents/tools/workflowctl/capture_command.py"
        allowed.parent.mkdir(parents=True, exist_ok=True)
        allowed.write_text("# workflow receipt note\n", encoding="utf-8")
        capture_allowed.write_text("# capture producer\n", encoding="utf-8")
        subprocess.run(["git", "add", str(allowed.relative_to(root)), str(capture_allowed.relative_to(root))], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "workflow receipt note", "--", str(allowed.relative_to(root)), str(capture_allowed.relative_to(root))], cwd=root, check=True)
        implementation["current_revision"] = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True
        ).stdout.strip()
        history = workflowctl.validate_implementation_history(root, implementation, check_clean=False)
        self.assertEqual(
            history["workflow_paths"],
            ["documents/tools/workflowctl/README.md", "documents/tools/workflowctl/capture_command.py"],
        )

        allowed.write_text("# workflow receipt note v2\n", encoding="utf-8")
        subprocess.run(["git", "add", str(allowed.relative_to(root))], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "workflow receipt note update", "--", str(allowed.relative_to(root))], cwd=root, check=True)
        implementation["current_revision"] = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True
        ).stdout.strip()
        history = workflowctl.validate_implementation_history(root, implementation, check_clean=False)
        self.assertEqual(
            history["workflow_paths"],
            ["documents/tools/workflowctl/README.md", "documents/tools/workflowctl/capture_command.py"],
        )

        forbidden = root / "backend/usecase/forbidden.go"
        forbidden.write_text("package usecase\n", encoding="utf-8")
        subprocess.run(["git", "add", str(forbidden.relative_to(root))], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "forbidden product change", "--", str(forbidden.relative_to(root))], cwd=root, check=True)
        implementation["current_revision"] = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True
        ).stdout.strip()
        with self.assertRaises(workflowctl.PrototypeError):
            workflowctl.validate_implementation_history(root, implementation, check_clean=False)

    def test_frozen_recorded_current_derives_effective_head_without_event_rewrite(self) -> None:
        temporary, root, ledger_path, head, _checkpoint, _changed_paths = self.production_dependent_attempt_fixture()
        self.addCleanup(temporary.cleanup)
        ledger = workflowctl.load_json(ledger_path)
        implementation = next(event for event in ledger["events"] if event["id"] == "EV-IMPLEMENT-B")
        workflow_path = root / "documents/tools/workflowctl/README.md"
        workflow_path.parent.mkdir(parents=True, exist_ok=True)
        workflow_path.write_text("recorded current\n", encoding="utf-8")
        subprocess.run(["git", "add", str(workflow_path.relative_to(root))], cwd=root, check=True)
        subprocess.run(["git", "commit", "--only", "-qm", "record workflow current", "--", str(workflow_path.relative_to(root))], cwd=root, check=True)
        recorded_current = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True).stdout.strip()
        implementation["current_revision"] = recorded_current
        workflow_path.write_text("effective current\n", encoding="utf-8")
        subprocess.run(["git", "add", str(workflow_path.relative_to(root))], cwd=root, check=True)
        subprocess.run(["git", "commit", "--only", "-qm", "advance workflow current", "--", str(workflow_path.relative_to(root))], cwd=root, check=True)
        effective_current = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True).stdout.strip()
        history = workflowctl.validate_implementation_history(root, implementation, check_clean=False)
        self.assertEqual(implementation["current_revision"], recorded_current)
        self.assertEqual(history["current_revision"], recorded_current)
        self.assertEqual(history["effective_current_revision"], effective_current)
        self.assertEqual(history["head_revision"], head)

    def test_implementation_history_rejects_non_current_merge_and_add_revert(self) -> None:
        temporary, root, ledger_path, _head, _checkpoint, _changed_paths = self.production_dependent_attempt_fixture()
        self.addCleanup(temporary.cleanup)
        ledger = workflowctl.load_json(ledger_path)
        implementation = next(event for event in ledger["events"] if event["id"] == "EV-IMPLEMENT-B")

        non_current = dict(implementation)
        non_current["current_revision"] = non_current["base_revision"]
        with self.assertRaises(workflowctl.PrototypeError):
            workflowctl.validate_implementation_history(root, non_current, check_clean=False)

        non_descendant = dict(implementation)
        non_descendant["head_revision"] = non_descendant["base_revision"]
        with self.assertRaises(workflowctl.PrototypeError):
            workflowctl.validate_implementation_history(root, non_descendant, check_clean=False)

        reverted = root / "backend/usecase/reverted.go"
        reverted.write_text("package usecase\n", encoding="utf-8")
        subprocess.run(["git", "add", str(reverted.relative_to(root))], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "temporary product path", "--", str(reverted.relative_to(root))], cwd=root, check=True)
        reverted.unlink()
        subprocess.run(["git", "add", "-u", str(reverted.relative_to(root))], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "revert temporary product path", "--", str(reverted.relative_to(root))], cwd=root, check=True)
        non_current["current_revision"] = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True
        ).stdout.strip()
        with self.assertRaises(workflowctl.PrototypeError):
            workflowctl.validate_implementation_history(root, non_current, check_clean=False)

        subprocess.run(["git", "add", "-A"], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "workflow receipt snapshot"], cwd=root, check=True)
        subprocess.run(["git", "checkout", "-qb", "workflow-side"], cwd=root, check=True)
        side = root / "documents/tools/workflowctl/profile-contract.md"
        side.parent.mkdir(parents=True, exist_ok=True)
        side.write_text("# profile\n", encoding="utf-8")
        subprocess.run(["git", "add", str(side.relative_to(root))], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "workflow side", "--", str(side.relative_to(root))], cwd=root, check=True)
        subprocess.run(["git", "checkout", "-q", "-"], cwd=root, check=True)
        main = root / "documents/tools/workflowctl/README.md"
        main.parent.mkdir(parents=True, exist_ok=True)
        main.write_text("# workflow main\n", encoding="utf-8")
        subprocess.run(["git", "add", str(main.relative_to(root))], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "workflow main", "--", str(main.relative_to(root))], cwd=root, check=True)
        subprocess.run(["git", "merge", "--no-ff", "-qm", "workflow merge", "workflow-side"], cwd=root, check=True)
        non_current["current_revision"] = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True
        ).stdout.strip()
        with self.assertRaises(workflowctl.PrototypeError):
            workflowctl.validate_implementation_history(root, non_current, check_clean=False)

    def test_frozen_allowlist_rejects_modify_revert_rename_delete_and_type_change(self) -> None:
        for mutation in ("modify_revert", "rename", "delete", "type_change"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "repo"
                root.mkdir()
                readme = root / "documents/tools/workflowctl/README.md"
                readme.parent.mkdir(parents=True)
                readme.write_text("baseline workflow\n", encoding="utf-8")

                def git(*args: str) -> str:
                    return subprocess.run(
                        ["git", *args],
                        cwd=root,
                        capture_output=True,
                        check=True,
                        text=True,
                    ).stdout.strip()

                git("init", "-q")
                git("config", "user.email", "test@example.invalid")
                git("config", "user.name", "Test")
                git("add", ".")
                git("commit", "-qm", "checkpoint")
                checkpoint = git("rev-parse", "HEAD")
                implementation_path = root / "implementation.txt"
                implementation_path.write_text("implementation\n", encoding="utf-8")
                git("add", "implementation.txt")
                git("commit", "-qm", "implementation")
                head = git("rev-parse", "HEAD")
                implementation_digest = project_adapter.digest(implementation_path)

                if mutation == "modify_revert":
                    readme.write_text("workflow v1\n", encoding="utf-8")
                    git("add", str(readme.relative_to(root)))
                    git("commit", "-qm", "workflow modify")
                    readme.write_text("baseline workflow\n", encoding="utf-8")
                    git("add", str(readme.relative_to(root)))
                    git("commit", "-qm", "workflow revert")
                elif mutation == "rename":
                    renamed = readme.with_name("renamed.md")
                    git("mv", str(readme.relative_to(root)), str(renamed.relative_to(root)))
                    git("commit", "-qm", "workflow rename")
                elif mutation == "delete":
                    readme.unlink()
                    git("add", "-u", str(readme.relative_to(root)))
                    git("commit", "-qm", "workflow delete")
                else:
                    outside = root.parent / "outside-workflow-target"
                    outside.write_text("outside\n", encoding="utf-8")
                    readme.unlink()
                    readme.symlink_to(outside)
                    git("add", "-A", str(readme.relative_to(root)))
                    git("commit", "-qm", "workflow type change")

                current = git("rev-parse", "HEAD")
                implementation = {
                    "base_revision": checkpoint,
                    "head_revision": head,
                    "current_revision": current,
                    "changed_paths": ["implementation.txt"],
                    "head_blob_digests": {"implementation.txt": implementation_digest},
                    "current_blob_digests": {"implementation.txt": implementation_digest},
                }
                with self.assertRaises(workflowctl.PrototypeError):
                    workflowctl.validate_implementation_history(root, implementation)

    def test_frozen_attempt_session_host_and_capture_use_post_head_current(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            root.mkdir()
            implementation_path = root / "implementation.txt"
            implementation_path.write_text("baseline\n", encoding="utf-8")
            readme_path = root / "documents/tools/workflowctl/README.md"
            readme_path.parent.mkdir(parents=True)
            readme_path.write_text("baseline workflow\n", encoding="utf-8")

            def git(*args: str) -> str:
                return subprocess.run(
                    ["git", *args],
                    cwd=root,
                    capture_output=True,
                    check=True,
                    text=True,
                ).stdout.strip()

            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            git("add", ".")
            git("commit", "-qm", "checkpoint")
            checkpoint = git("rev-parse", "HEAD")
            implementation_path.write_text("implementation\n", encoding="utf-8")
            git("add", "implementation.txt")
            git("commit", "-qm", "implementation")
            head = git("rev-parse", "HEAD")
            head_digest = project_adapter.digest(implementation_path)
            readme_path.write_text("workflow-only follow-up\n", encoding="utf-8")
            git("add", "documents/tools/workflowctl/README.md")
            git("commit", "-qm", "workflow follow-up")
            current = git("rev-parse", "HEAD")
            implementation = {
                "base_revision": checkpoint,
                "head_revision": head,
                "current_revision": current,
                "changed_paths": ["implementation.txt"],
                "head_blob_digests": {"implementation.txt": head_digest},
                "current_blob_digests": {"implementation.txt": head_digest},
            }
            history = workflowctl.validate_implementation_history(root, implementation)
            self.assertEqual(history["workflow_paths"], ["documents/tools/workflowctl/README.md"])
            project_adapter._validate_session_v2_implementation(
                root,
                implementation,
                latest_for_task=True,
                head_required=True,
                expected_base=checkpoint,
            )
            pair = (
                "TASK-001-01",
                {"id": "CHECKPOINT-VERIFY", "observed_revision": checkpoint},
                {
                    "id": "CHECKPOINT-CONFORMANCE",
                    "subject_id": "TASK-001-01",
                    "checkpoint_verification_event_id": "CHECKPOINT-VERIFY",
                    "workflow_sequence": 1,
                },
            )
            project_adapter.validate_host_frozen_attempt(
                root,
                {},
                checkpoint,
                [pair],
                {"workflow_sequence": 2},
                {**implementation, "workflow_sequence": 3},
            )
            self.assertEqual(
                project_adapter.implementation_observation(root, {**implementation, "outcome": "observed"}),
                "observed",
            )

            with tempfile.TemporaryDirectory() as evidence_directory:
                raw_path = Path(evidence_directory) / "verification.json"
                capture = subprocess.run(
                    [
                        sys.executable,
                        str(PROTOTYPE_ROOT / "capture_command.py"),
                        "--root",
                        str(root),
                        "--output",
                        str(raw_path),
                        "--profile",
                        "verification",
                        "--implementation-event-id",
                        "IMPLEMENT-POST-HEAD",
                        "--revision",
                        current,
                        "--",
                        sys.executable,
                        "-c",
                        "pass",
                    ],
                    cwd=PROTOTYPE_ROOT,
                    check=False,
                    capture_output=True,
                    text=True,
                    env={**os.environ, "CODEX_SESSION_ID": "SESSION-POST-HEAD"},
                )
                self.assertEqual(capture.returncode, 0, capture.stderr)
                raw = workflowctl.load_json(raw_path)
                self.assertEqual(
                    raw["binding"],
                    {
                        "implementation_event_id": "IMPLEMENT-POST-HEAD",
                        "profile": "verification",
                        "revision": current,
                    },
                )
                project_adapter._validate_session_v2_raw(
                    root,
                    "SESSION-POST-HEAD",
                    implementation,
                    {
                        "evidence": [{"path": raw_path.resolve().as_posix(), "digest": project_adapter.digest(raw_path)}],
                        "outcome": "pass",
                        "tool_version": raw["environment"]["tool_version"],
                    },
                    expected_revision=current,
                    expected_binding={
                        "implementation_event_id": "IMPLEMENT-POST-HEAD",
                        "profile": "verification",
                        "revision": current,
                    },
                )

    def test_production_multiple_dependencies_last_missing_stays_blocked(self) -> None:
        temporary, root, ledger_path, _event, _raw, _checkpoint, _canonical, _handoff = self.production_checkpoint_fixture(
            dependent_task=True,
            multiple_dependencies=True,
        )
        self.addCleanup(temporary.cleanup)
        report = project_adapter.status(root, ledger_path)
        task = report["state"]["features"]["FEAT-002"]["tasks"]["TASK-002-04"]
        self.assertEqual(task["dependencies"], "blocked")
        self.assertEqual(
            project_adapter.main([
                "check", str(root), "--event-ledger", str(ledger_path),
                "--gate", "implementation-start", "--subject-id", "TASK-002-04",
            ]),
            1,
        )

    def test_production_later_dependent_task_cannot_reuse_consumed_pair(self) -> None:
        temporary, root, ledger_path, _head, _checkpoint, _paths = self.production_dependent_attempt_fixture(later_task=True)
        self.addCleanup(temporary.cleanup)
        report = project_adapter.status(root, ledger_path)
        tasks = report["state"]["features"]["FEAT-002"]["tasks"]
        self.assertEqual(tasks["TASK-002-04"]["frozen_dependencies"], ["TASK-002-03"])
        self.assertEqual(tasks["TASK-002-05"]["frozen_dependencies"], [])
        self.assertEqual(tasks["TASK-002-05"]["completion_gate"], "blocked")
        self.assertEqual(
            project_adapter.main([
                "check", str(root), "--event-ledger", str(ledger_path),
                "--gate", "implementation-start", "--subject-id", "TASK-002-05",
            ]),
            1,
        )

    def test_broken_fixture_detects_contract_and_dependency_closure_staleness(self) -> None:
        result = workflowctl.scan(PROTOTYPE_ROOT / "fixtures" / "broken", LEDGER)
        codes = {item["code"] for item in result["findings"]}
        self.assertIn("WF-CONTRACT-CONSUMER-MISSING", codes)
        self.assertIn("WF-HUMAN-APPROVAL-STALE", codes)
        self.assertEqual(result["state"]["feature_assurance"]["provenance"], "stale")
        task = result["state"]["tasks"]["TASK-002-03"]
        self.assertEqual(task["preflight"], "stale")
        self.assertEqual(task["verification"], "stale")
        self.assertEqual(task["conformance"], "stale")
        self.assertEqual(task["completion_gate"], "blocked")

    def test_real_repository_is_safe_blocked_until_current_receipts_exist(self) -> None:
        repository_root = PROTOTYPE_ROOT.parents[2]
        result = project_adapter.status(repository_root)
        self.assertEqual(set(result["state"]["features"]), {"FEAT-001", "FEAT-002"})
        self.assertEqual(result["state"]["implementation_ready_features"], [])
        self.assertTrue(all(feature["current_gate"] == "blocked_missing_current_receipts" for feature in result["state"]["features"].values()))
        feature = result["state"]["features"]["FEAT-002"]
        self.assertEqual(feature["task_count"], len(feature["tasks"]))
        self.assertTrue(all(task["start_gate"] == "blocked" for task in feature["tasks"].values()))
        self.assertEqual(project_adapter.generate_handoffs(repository_root, check=True), 0)

    def test_subject_check_scopes_blocking_findings_to_dependency_closure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "documents/features/FEAT-002/tasks.manifest.json"
            manifest.parent.mkdir(parents=True)
            workflowctl.atomic_write_json(
                manifest,
                {
                    "feature_id": "FEAT-002",
                    "schema_version": 1,
                    "tasks": [
                        {
                            "acceptance_ids": ["AC-TASK-002-01"],
                            "dependencies": [],
                            "external_dependencies": [
                                {"feature_id": "FEAT-001", "gate": "implementation-completion"},
                            ],
                            "id": "TASK-002-01",
                            "logical_area": "test",
                            "title": "base",
                        },
                        {
                            "acceptance_ids": ["AC-TASK-002-05"],
                            "dependencies": ["TASK-002-01"],
                            "external_dependencies": [
                                {"feature_id": "FEAT-003", "gate": "implementation-completion"},
                            ],
                            "id": "TASK-002-05",
                            "logical_area": "test",
                            "title": "dependent",
                        },
                        {
                            "acceptance_ids": ["AC-TASK-002-04"],
                            "dependencies": [],
                            "external_dependencies": [],
                            "id": "TASK-002-04",
                            "logical_area": "test",
                            "title": "unrelated",
                        },
                        {
                            "acceptance_ids": ["AC-TASK-002-06"],
                            "dependencies": ["TASK-002-05"],
                            "external_dependencies": [],
                            "id": "TASK-002-06",
                            "logical_area": "test",
                            "title": "stale dependent",
                        },
                    ],
                },
            )
            task_one_closure = project_adapter.subject_dependency_closure(root, "TASK-002-01")
            self.assertIn("TASK-002-01", task_one_closure)
            self.assertIn("FEAT-001", task_one_closure)
            self.assertNotIn("TASK-002-05", task_one_closure)
            self.assertNotIn("FEAT-003", task_one_closure)
            task_five_closure = project_adapter.subject_dependency_closure(root, "TASK-002-05")
            self.assertTrue({"TASK-002-01", "TASK-002-05", "FEAT-001", "FEAT-002", "FEAT-003"} <= task_five_closure)
            feature_closure = project_adapter.subject_dependency_closure(root, "FEAT-002")
            self.assertTrue({"TASK-002-01", "TASK-002-05", "FEAT-001", "FEAT-002", "FEAT-003"} <= feature_closure)
            report = {
                "findings": [
                    {
                        "code": "WF-PROJECT-EXTERNAL-DEPENDENCY-MISSING",
                        "message": "TASK-002-05: FEAT-003",
                        "severity": "blocking",
                    },
                ],
                "state": {
                    "features": {
                        "FEAT-002": {
                            "tasks": {
                                "TASK-002-01": {"start_gate": "ready"},
                                "TASK-002-04": {"start_gate": "ready"},
                                "TASK-002-05": {"start_gate": "blocked"},
                                "TASK-002-06": {"start_gate": "ready"},
                            },
                        },
                    },
                },
            }
            output = root / "subject-check.json"
            with mock.patch.object(project_adapter, "status", return_value=report):
                self.assertEqual(
                    project_adapter.main(
                        [
                            "check",
                            str(root),
                            "--gate",
                            "implementation-start",
                            "--subject-id",
                            "TASK-002-01",
                            "--output",
                            str(output),
                        ]
                    ),
                    0,
                )
            self.assertEqual(workflowctl.load_json(output)["findings"], report["findings"])

            semantic_unrelated = {
                **report,
                "findings": [{
                    "code": "WF-PROJECT-IMPLEMENTATION-HISTORY-BLOCKED",
                    "message": "TASK-002-05",
                    "severity": "blocking",
                }],
            }
            with mock.patch.object(project_adapter, "status", return_value=semantic_unrelated):
                self.assertEqual(
                    project_adapter.main([
                        "check", str(root), "--gate", "implementation-start",
                        "--subject-id", "TASK-002-01",
                    ]),
                    0,
                )
                self.assertEqual(
                    project_adapter.main([
                        "check", str(root), "--gate", "implementation-start",
                        "--subject-id", "TASK-002-04",
                    ]),
                    0,
                )
                self.assertEqual(
                    project_adapter.main([
                        "check", str(root), "--gate", "implementation-start",
                        "--subject-id", "TASK-002-06",
                    ]),
                    1,
                )
            semantic_dependency = {
                **report,
                "findings": [{
                    "code": "WF-PROJECT-IMPLEMENTATION-HISTORY-BLOCKED",
                    "message": "TASK-002-01",
                    "severity": "blocking",
                }],
            }
            with mock.patch.object(project_adapter, "status", return_value=semantic_dependency):
                self.assertEqual(
                    project_adapter.main([
                        "check", str(root), "--gate", "implementation-start",
                        "--subject-id", "TASK-002-01",
                    ]),
                    1,
                )

            audit_report = {
                "findings": report["findings"],
                "state": {
                    "features": {"FEAT-002": {"current_gate": "blocked_missing_current_receipts"}},
                    "implementation_ready_features": [],
                },
            }
            status_output = root / "status.json"
            with mock.patch.object(project_adapter, "status", return_value=report):
                self.assertEqual(project_adapter.main(["status", str(root), "--output", str(status_output)]), 0)
            self.assertEqual(workflowctl.load_json(status_output)["findings"], report["findings"])
            audit_output = root / "audit.json"
            with mock.patch.object(project_adapter, "status", return_value=audit_report):
                self.assertEqual(project_adapter.main(["audit", str(root), "--output", str(audit_output)]), 1)
            self.assertEqual(workflowctl.load_json(audit_output)["findings"], audit_report["findings"])

            direct_dependency_report = {
                **report,
                "findings": [
                    {
                        "code": "WF-PROJECT-EXTERNAL-DEPENDENCY-MISSING",
                        "message": "TASK-002-01: FEAT-001",
                        "severity": "blocking",
                    },
                ],
            }
            with mock.patch.object(project_adapter, "status", return_value=direct_dependency_report):
                self.assertEqual(
                    project_adapter.main(
                        [
                            "check",
                            str(root),
                            "--gate",
                            "implementation-start",
                            "--subject-id",
                            "TASK-002-01",
                        ]
                    ),
                    1,
                )
                self.assertEqual(
                    project_adapter.main(
                        [
                            "check",
                            str(root),
                            "--gate",
                            "implementation-start",
                        ]
                    ),
                    1,
                )

            fail_closed_findings = [
                {
                    "code": "WF-PROJECT-EXTERNAL-DEPENDENCY-MISSING",
                    "message": "TASK-002-05: FEAT-003 extra",
                    "severity": "blocking",
                },
                {
                    "code": "WF-PROJECT-EXTERNAL-DEPENDENCY-MISSING",
                    "message": "TASK-002-010: FEAT-003",
                    "severity": "blocking",
                },
                {
                    "code": "WF-SECURITY-BLOCKING",
                    "message": "TASK-002-05: FEAT-003",
                    "severity": "blocking",
                },
                {
                    "code": "WF-UNKNOWN-BLOCKING",
                    "message": "",
                    "severity": "blocking",
                },
            ]
            for finding in fail_closed_findings:
                blocked_report = {**report, "findings": [finding]}
                with mock.patch.object(project_adapter, "status", return_value=blocked_report):
                    self.assertEqual(
                        project_adapter.main(
                            [
                                "check",
                                str(root),
                                "--gate",
                                "implementation-start",
                                "--subject-id",
                                "TASK-002-01",
                            ]
                        ),
                        1,
                    )

    def test_missing_task_manifest_is_reported_without_handoff_exception(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "documents"
            for relative in ("requirements/requirements.md", "planning/feature-map.md", "design/architecture.md", "features/FEAT-002/design.md", "features/FEAT-002/requirements.md"):
                path = documents / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"# {relative}\n", encoding="utf-8")

            report = project_adapter.status(root)

            self.assertIn("WF-PROJECT-TASKS-MISSING", {item["code"] for item in report["findings"]})
            self.assertIn("WF-PROJECT-DERIVED-VIEW-MISSING", {item["code"] for item in report["findings"]})
            self.assertEqual(project_adapter.generate_handoffs(root, check=True), 0)
            self.assertFalse((documents / "features/FEAT-002/implementation-handoff.json").exists())

    def test_session_evidence_reaches_task_breakdown_without_host_receipts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "documents"
            for relative in ("requirements/requirements.md", "planning/feature-map.md", "design/architecture.md", "features/FEAT-002/design.md", "features/FEAT-002/requirements.md"):
                path = documents / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"# {relative}\n", encoding="utf-8")
            evidence_path, _ = self.write_session_evidence(root)

            report = project_adapter.session_evidence_status(root, evidence_path)

            feature = report["state"]["features"]["FEAT-002"]
            expected = workflowctl.load_json(SESSION_STATUS_MOCK)
            expected["repository"] = root.resolve().as_posix()
            self.assertEqual(report, expected)
            self.assertEqual(report["evidence_mode"], {
                "authenticity": "active_orchestrator_observation",
                "durability": "current_session_only",
                "kind": "session_evidence",
            })
            self.assertEqual(feature["current_gate"], "task_breakdown_ready_in_session")
            self.assertTrue(feature["requires_reconfirmation_after_session"])
            output = root / "status.json"
            self.assertEqual(project_adapter.main([
                "check",
                str(root),
                "--session-evidence",
                str(evidence_path),
                "--gate",
                "planning-ready",
                "--subject-id",
                "FEAT-002",
                "--output",
                str(output),
            ]), 0)
            self.assertEqual(workflowctl.load_json(output), report)
            second_output = root / "status-second.json"
            self.assertEqual(project_adapter.main([
                "check",
                str(root),
                "--session-evidence",
                str(evidence_path),
                "--gate",
                "planning-ready",
                "--subject-id",
                "FEAT-002",
                "--output",
                str(second_output),
            ]), 0)
            self.assertEqual(output.read_bytes(), second_output.read_bytes())
            self.assertEqual(output.read_text(encoding="utf-8"), project_adapter.stable(expected))
            self.assertEqual(project_adapter.main([
                "check",
                str(root),
                "--session-evidence",
                str(evidence_path),
                "--gate",
                "planning-ready",
                "--subject-id",
                "FEAT-002",
                "--output",
                str(output),
            ]), 2)
            invalid_gate_output = root / "invalid-gate.json"
            self.assertEqual(project_adapter.main([
                "check",
                str(root),
                "--session-evidence",
                str(evidence_path),
                "--gate",
                "implementation-start",
                "--subject-id",
                "TASK-002-01",
                "--output",
                str(invalid_gate_output),
            ]), 1)
            self.assertFalse(invalid_gate_output.exists())
            invalid_subject_output = root / "invalid-subject.json"
            self.assertEqual(project_adapter.main([
                "check",
                str(root),
                "--session-evidence",
                str(evidence_path),
                "--gate",
                "planning-ready",
                "--subject-id",
                "FEAT-001",
                "--output",
                str(invalid_subject_output),
            ]), 1)
            self.assertFalse(invalid_subject_output.exists())

            replay_output = root / "replay.json"
            with mock.patch.dict(os.environ, {"CODEX_SESSION_ID": "SESSION-002"}):
                self.assertEqual(project_adapter.main([
                    "check",
                    str(root),
                    "--session-evidence",
                    str(evidence_path),
                    "--gate",
                    "planning-ready",
                    "--subject-id",
                    "FEAT-002",
                    "--output",
                    str(replay_output),
                ]), 1)
            self.assertFalse(replay_output.exists())

    def test_session_evidence_rejects_missing_approval_identity_collision_and_stale_digest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "documents"
            for relative in ("requirements/requirements.md", "planning/feature-map.md", "design/architecture.md", "features/FEAT-002/design.md", "features/FEAT-002/requirements.md"):
                path = documents / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"# {relative}\n", encoding="utf-8")
            evidence_path, value = self.write_session_evidence(root)

            missing = dict(value)
            missing["events"] = value["events"][:-1]
            missing_path = root / "missing-approval.json"
            workflowctl.atomic_write_json(missing_path, missing)
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter.session_evidence_status(root, missing_path)

            collision = json.loads(json.dumps(value))
            collision["events"][1]["identity"] = collision["events"][0]["identity"]
            collision_path = root / "identity-collision.json"
            workflowctl.atomic_write_json(collision_path, collision)
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter.session_evidence_status(root, collision_path)

            design = documents / "features/FEAT-002/design.md"
            design.write_text("# changed after approval\n", encoding="utf-8")
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter.session_evidence_status(root, evidence_path)

    def test_session_evidence_v2_is_current_session_projection_only(self) -> None:
        root = PROTOTYPE_ROOT.parents[2]
        feature_id = "FEAT-002"
        canonical = workflowctl.subject_digest(root, sorted(project_adapter.canonical_scope(root, feature_id)))
        checkpoint = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
        handoff = project_adapter.digest(root / "documents/features/FEAT-002/implementation-handoff.json")
        checkpoint_canonical = project_adapter._git_tree_digest(root, checkpoint, set(project_adapter.canonical_scope(root, feature_id)))
        checkpoint_handoff = handoff

        def event(number: int, event_type: str, outcome: str, **references: str) -> dict[str, object]:
            return {
                "canonical_digest": canonical,
                "feature_id": feature_id,
                "id": f"V2-{number}",
                "identity": f"v2-identity-{number}",
                "outcome": outcome,
                "sequence": 1,
                "session_id": "SESSION-001",
                "subject_id": feature_id,
                "type": event_type,
                "workflow_sequence": number,
                **references,
            }

        value = {
            "canonical_digest": canonical,
            "checkpoint_canonical_digest": checkpoint_canonical,
            "checkpoint_handoff_digest": checkpoint_handoff,
            "checkpoint_revision": checkpoint,
            "events": [
                event(1, "feature-design", "completed"),
                event(2, "feature-assurance-provenance", "pass", design_event_id="V2-1"),
                event(3, "feature-assurance-implementability", "pass", design_event_id="V2-1", provenance_event_id="V2-2"),
                event(4, "human-approval", "approved", provenance_event_id="V2-2", implementability_event_id="V2-3", conversation_message_id="MSG-V2", source="platform-human-event"),
            ],
            "handoff_digest": handoff,
            "repository": root.resolve().as_posix(),
            "schema_version": 2,
            "session_id": "SESSION-001",
        }
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory) / "session-v2.json"
            evidence.write_text(json.dumps(value), encoding="utf-8")
            evidence.chmod(0o600)
            report = project_adapter.session_evidence_status_v2(root, evidence)
            self.assertEqual(report["evidence_mode"]["durability"], "current_session_only")
            self.assertEqual(report["state"]["implementation_completed_tasks_in_current_session"], [])
            self.assertEqual(report["session_completed_features"], [])
            repository_output = root / "session-v2-output.json"
            self.assertEqual(project_adapter.main([
                "check", str(root), "--session-evidence", str(evidence),
                "--gate", "planning-ready", "--subject-id", feature_id,
                "--output", str(repository_output),
            ]), 1)
            self.assertFalse(repository_output.exists())
            self.assertEqual(project_adapter.main([
                "check", str(root), "--session-evidence", str(evidence),
                "--gate", "implementation-start", "--subject-id", "TASK-002-03",
            ]), 1)
            self.assertEqual(project_adapter.main([
                "check", str(root), "--session-evidence", str(evidence),
                "--gate", "implementation-completion", "--subject-id", feature_id,
            ]), 1)

            malformed = json.loads(json.dumps(value))
            malformed["events"][1]["sequence"] = 2
            malformed_path = Path(directory) / "sequence-gap.json"
            malformed_path.write_text(json.dumps(malformed), encoding="utf-8")
            malformed_path.chmod(0o600)
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter.session_evidence_status_v2(root, malformed_path)

            checkpoint_changed = json.loads(json.dumps(value))
            checkpoint_changed["checkpoint_canonical_digest"] = "sha256:" + "0" * 64
            checkpoint_path = Path(directory) / "checkpoint-mismatch.json"
            checkpoint_path.write_text(json.dumps(checkpoint_changed), encoding="utf-8")
            checkpoint_path.chmod(0o600)
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter.session_evidence_status_v2(root, checkpoint_path)

            raw = Path(directory) / "raw.json"
            raw.write_text("{}", encoding="utf-8")
            raw.chmod(0o644)
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter._regular_temp_file(raw, root)
            raw.chmod(0o600)
            symlink = Path(directory) / "raw-link.json"
            symlink.symlink_to(raw)
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter._regular_temp_file(symlink, root)
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter._session_v2_subject({"subject_id": "TASK-002-03", "feature_id": "FEAT-001"})

    def test_session_evidence_v2_append_is_locked_validated_and_atomic(self) -> None:
        root = PROTOTYPE_ROOT.parents[2]
        with tempfile.TemporaryDirectory() as directory:
            evidence, value, retry = self.session_v2_append_fixture(root, Path(directory))
            original = evidence.read_bytes()
            lock_path = Path(str(evidence) + ".lock")
            dry = project_adapter.append_session_event(root, evidence, retry, dry_run=True)
            self.assertFalse(dry["changed"])
            self.assertEqual(evidence.read_bytes(), original)
            self.assertTrue(lock_path.is_file())
            self.assertEqual(stat.S_IMODE(lock_path.stat().st_mode), 0o600)
            project_adapter.append_session_event(root, evidence, retry)
            appended = project_adapter._session_json_bytes(evidence.read_bytes(), "session evidence")
            self.assertEqual(appended["events"][:4], value["events"])
            self.assertEqual(appended["events"][-1]["conversation_message_id"], retry["conversation_message_id"])
            self.assertEqual(appended["events"][-1]["workflow_sequence"], 5)
            after = evidence.read_bytes()
            with self.assertRaises(project_adapter.engine.PrototypeError):
                project_adapter.append_session_event(root, evidence, retry)
            self.assertEqual(evidence.read_bytes(), after)

    def test_session_evidence_v2_append_cli_accepts_json_file_and_stdin(self) -> None:
        root = PROTOTYPE_ROOT.parents[2]
        with tempfile.TemporaryDirectory() as directory:
            evidence, _value, retry = self.session_v2_append_fixture(root, Path(directory))
            event_path = Path(directory) / "event.json"
            event_path.write_bytes(workflowctl._stable_bytes(retry))
            event_path.chmod(0o600)
            command = [
                sys.executable,
                str(PROTOTYPE_ROOT / "project_adapter.py"),
                "append-session-event",
                str(root),
                "--session-evidence",
                str(evidence),
            ]
            file_result = subprocess.run([*command, "--event", str(event_path)], capture_output=True, text=True, check=False)
            self.assertEqual(file_result.returncode, 0, file_result.stderr)
            stdin_retry = dict(retry)
            stdin_retry.update({
                "conversation_message_id": "stdin-event",
                "id": "APPEND-6",
                "identity": "append-approver-stdin",
                "sequence": 3,
                "supersedes": "APPEND-5",
                "workflow_sequence": 6,
            })
            stdin_result = subprocess.run(
                [*command, "--event", "-"],
                input=json.dumps(stdin_retry, ensure_ascii=False),
                capture_output=True,
                text=True,
                check=False,
                env={**os.environ, "CODEX_SESSION_ID": "SESSION-001"},
            )
            self.assertEqual(stdin_result.returncode, 0, stdin_result.stderr)
            appended = workflowctl.load_json(evidence)
            self.assertEqual([event["id"] for event in appended["events"][-2:]], ["APPEND-5", "APPEND-6"])

    def test_session_evidence_v2_append_rejects_concurrent_lost_update(self) -> None:
        root = PROTOTYPE_ROOT.parents[2]
        with tempfile.TemporaryDirectory() as directory:
            evidence, _value, retry = self.session_v2_append_fixture(root, Path(directory))
            other = dict(retry)
            other.update({"id": "APPEND-5-OTHER", "identity": "append-approver-other"})
            barrier = threading.Barrier(3)
            results: list[str] = []

            def worker(candidate: dict) -> None:
                barrier.wait()
                try:
                    project_adapter.append_session_event(root, evidence, candidate)
                    results.append("pass")
                except project_adapter.engine.PrototypeError:
                    results.append("rejected")

            threads = [threading.Thread(target=worker, args=(candidate,)) for candidate in (retry, other)]
            for thread in threads:
                thread.start()
            barrier.wait()
            for thread in threads:
                thread.join(timeout=30)
                self.assertFalse(thread.is_alive())
            self.assertCountEqual(results, ["pass", "rejected"])
            appended = workflowctl.load_json(evidence)
            self.assertEqual(len(appended["events"]), 5)
            self.assertIn(appended["events"][-1]["id"], {"APPEND-5", "APPEND-5-OTHER"})

    def test_session_evidence_v2_append_rejects_malformed_chain_and_binding(self) -> None:
        root = PROTOTYPE_ROOT.parents[2]
        mutations = {
            "sequence": lambda event: event.update({"sequence": 3}),
            "supersedes": lambda event: event.update({"supersedes": "APPEND-3"}),
            "reference": lambda event: event.update({"implementability_event_id": "MISSING"}),
            "identity": lambda event: event.update({"identity": "append-designer"}),
            "binding": lambda event: event.update({"canonical_digest": "sha256:" + "0" * 64}),
        }
        for label, mutate in mutations.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                evidence, _value, retry = self.session_v2_append_fixture(root, Path(directory))
                original = evidence.read_bytes()
                mutate(retry)
                with self.assertRaises(project_adapter.engine.PrototypeError):
                    project_adapter.append_session_event(root, evidence, retry)
                self.assertEqual(evidence.read_bytes(), original)

        with tempfile.TemporaryDirectory() as directory:
            evidence, value, retry = self.session_v2_append_fixture(root, Path(directory))
            malformed_event = Path(directory) / "malformed-event.json"
            malformed_event.write_bytes(b"{malformed")
            malformed_event.chmod(0o600)
            original = evidence.read_bytes()
            self.assertEqual(project_adapter.main([
                "append-session-event", str(root), "--session-evidence", str(evidence),
                "--event", str(malformed_event),
            ]), 2)
            self.assertEqual(evidence.read_bytes(), original)
            evidence.write_bytes(b"{malformed")
            evidence.chmod(0o600)
            original = evidence.read_bytes()
            with self.assertRaises(project_adapter.engine.PrototypeError):
                project_adapter.append_session_event(root, evidence, retry)
            self.assertEqual(evidence.read_bytes(), original)
            value["schema_version"] = 1
            evidence.write_bytes(workflowctl._stable_bytes(value))
            original = evidence.read_bytes()
            with self.assertRaises(project_adapter.engine.PrototypeError):
                project_adapter.append_session_event(root, evidence, retry)
            self.assertEqual(evidence.read_bytes(), original)

    def test_session_evidence_v2_append_rejects_unsafe_paths_and_modes(self) -> None:
        root = PROTOTYPE_ROOT.parents[2]
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            evidence, _value, retry = self.session_v2_append_fixture(root, base)
            evidence.chmod(0o644)
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter.append_session_event(root, evidence, retry)
            evidence.chmod(0o600)

            link = base / "evidence-link.json"
            link.symlink_to(evidence)
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter.append_session_event(root, link, retry)

            real_parent = base / "real-parent"
            real_parent.mkdir(mode=0o700)
            nested_evidence, _value, nested_retry = self.session_v2_append_fixture(root, real_parent)
            linked_parent = base / "linked-parent"
            linked_parent.symlink_to(real_parent, target_is_directory=True)
            with self.assertRaises(project_adapter.engine.PrototypeError):
                project_adapter.append_session_event(root, linked_parent / nested_evidence.name, nested_retry)

            lock_path = Path(str(evidence) + ".lock")
            lock_target = base / "lock-target"
            lock_target.write_bytes(b"")
            lock_target.chmod(0o600)
            lock_path.symlink_to(lock_target)
            with self.assertRaises(project_adapter.engine.PrototypeError):
                project_adapter.append_session_event(root, evidence, retry)
            lock_path.unlink()
            lock_path.write_bytes(b"")
            lock_path.chmod(0o644)
            with self.assertRaises(project_adapter.engine.PrototypeError):
                project_adapter.append_session_event(root, evidence, retry)

            candidate = base / "candidate.json"
            candidate.write_bytes(workflowctl._stable_bytes(retry))
            candidate.chmod(0o644)
            with self.assertRaises(project_adapter.engine.PrototypeError):
                project_adapter._read_session_event_file(candidate)
            candidate.chmod(0o600)
            candidate_link = base / "candidate-link.json"
            candidate_link.symlink_to(candidate)
            with self.assertRaises(project_adapter.engine.PrototypeError):
                project_adapter._read_session_event_file(candidate_link)

    def test_session_evidence_v2_append_replace_and_fsync_failure_contract(self) -> None:
        root = PROTOTYPE_ROOT.parents[2]
        with tempfile.TemporaryDirectory() as directory:
            evidence, _value, retry = self.session_v2_append_fixture(root, Path(directory))
            original = evidence.read_bytes()
            with mock.patch.object(project_adapter.os, "replace", side_effect=OSError("replace failed")):
                with self.assertRaisesRegex(project_adapter.engine.PrototypeError, "before replacement"):
                    project_adapter.append_session_event(root, evidence, retry)
            self.assertEqual(evidence.read_bytes(), original)

        with tempfile.TemporaryDirectory() as directory:
            evidence, _value, retry = self.session_v2_append_fixture(root, Path(directory))
            original = evidence.read_bytes()
            real_fsync = os.fsync
            calls = 0

            def fail_first_directory_fsync(descriptor: int) -> None:
                nonlocal calls
                calls += 1
                if calls == 4:
                    raise OSError("directory fsync failed")
                real_fsync(descriptor)

            with mock.patch.object(project_adapter.os, "fsync", side_effect=fail_first_directory_fsync):
                with self.assertRaisesRegex(project_adapter.engine.PrototypeError, "original bytes restored"):
                    project_adapter.append_session_event(root, evidence, retry)
            self.assertEqual(evidence.read_bytes(), original)

        with tempfile.TemporaryDirectory() as directory:
            evidence, _value, retry = self.session_v2_append_fixture(root, Path(directory))
            real_replace = os.replace
            real_fsync = os.fsync
            replace_calls = 0
            fsync_calls = 0

            def fail_rollback_replace(*args, **kwargs) -> None:
                nonlocal replace_calls
                replace_calls += 1
                if replace_calls == 2:
                    raise OSError("rollback replace failed")
                real_replace(*args, **kwargs)

            def fail_directory_fsync(descriptor: int) -> None:
                nonlocal fsync_calls
                fsync_calls += 1
                if fsync_calls == 4:
                    raise OSError("directory fsync failed")
                real_fsync(descriptor)

            with (
                mock.patch.object(project_adapter.os, "replace", side_effect=fail_rollback_replace),
                mock.patch.object(project_adapter.os, "fsync", side_effect=fail_directory_fsync),
            ):
                with self.assertRaisesRegex(project_adapter.engine.PrototypeError, "CRITICAL.*indeterminate"):
                    project_adapter.append_session_event(root, evidence, retry)
            recovery = list(Path(directory).glob(".session-v2.json.recovery.*"))
            self.assertTrue(recovery)
            self.assertTrue(all(path.read_bytes() for path in recovery))

    def test_session_evidence_v2_cli_gates_use_only_current_session_projection(self) -> None:
        root = PROTOTYPE_ROOT.parents[2]
        report = {
            "state": {
                "features": {"FEAT-002": {"tasks": {"TASK-002-03": {}}}},
                "tasks": {"TASK-002-03": {}},
                "implementation_ready_tasks_in_current_session": ["TASK-002-03"],
                "implementation_completed_tasks_in_current_session": ["TASK-002-03"],
            },
            "session_completed_features": ["FEAT-002"],
        }
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory) / "v2.json"
            evidence.write_text('{"schema_version": 2}', encoding="utf-8")
            evidence.chmod(0o600)
            with mock.patch.object(project_adapter, "session_evidence_status_v2", return_value=report):
                self.assertEqual(project_adapter.main(["check", str(root), "--session-evidence", str(evidence), "--gate", "implementation-start", "--subject-id", "TASK-002-03"]), 0)
                self.assertEqual(project_adapter.main(["check", str(root), "--session-evidence", str(evidence), "--gate", "implementation-completion", "--subject-id", "TASK-002-03"]), 0)
                self.assertEqual(project_adapter.main(["check", str(root), "--session-evidence", str(evidence), "--gate", "implementation-completion", "--subject-id", "FEAT-002"]), 0)

    def test_session_evidence_v2_full_git_fixture_derives_task_and_feature_completion(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            root.mkdir()
            documents = root / "documents"
            for relative in ("requirements/requirements.md", "planning/feature-map.md", "design/architecture.md"):
                path = documents / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"# {relative}\n", encoding="utf-8")
            for feature_id, task_id, dependency in (("FEAT-001", "TASK-001-01", []), ("FEAT-002", "TASK-002-01", [{"feature_id": "FEAT-001", "gate": "implementation-completion"}])):
                feature = documents / "features" / feature_id
                feature.mkdir(parents=True)
                (feature / "requirements.md").write_text("# Requirements\n", encoding="utf-8")
                (feature / "design.md").write_text("# Design\n", encoding="utf-8")
                (feature / "tasks.md").write_text(f"# Tasks\n\n<!-- acceptance-owner: AC-{task_id} -->\n", encoding="utf-8")
                workflowctl.atomic_write_json(feature / "tasks.manifest.json", {
                    "feature_id": feature_id,
                    "schema_version": 1,
                    "tasks": [{
                        "acceptance_ids": [f"AC-{task_id}"],
                        "dependencies": [],
                        "external_dependencies": dependency,
                        "id": task_id,
                        "logical_area": "test",
                        "title": "test",
                    }],
                })
            self.assertEqual(project_adapter.generate_handoffs(root, check=False), 0)
            def git(*args: str) -> str:
                return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            git("add", ".")
            git("commit", "-qm", "baseline")
            checkpoint = git("rev-parse", "HEAD")
            scope = set().union(*(project_adapter.canonical_scope(root, feature_id) for feature_id in ("FEAT-001", "FEAT-002")))
            checkpoint_canonical = project_adapter._git_tree_digest(root, checkpoint, scope)
            handoff_digests = {feature_id: project_adapter.digest(documents / "features" / feature_id / "implementation-handoff.json") for feature_id in ("FEAT-001", "FEAT-002")}

            def commit_file(name: str, content: str) -> str:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                git("add", name)
                git("commit", "-qm", name)
                return git("rev-parse", "HEAD")

            head_one = commit_file("impl-one.txt", "one\n")
            head_two = commit_file("impl-two.txt", "two\n")
            canonical = workflowctl.subject_digest(root, sorted(scope))
            session_id = "SESSION-001"
            events: list[dict[str, object]] = []
            sequence = 0
            def add(event_type: str, outcome: str, feature_id: str, subject_id: str, **extra: object) -> str:
                nonlocal sequence
                sequence += 1
                event_id = f"V2-{sequence}"
                event = {
                    "canonical_digest": canonical,
                    "feature_id": feature_id,
                    "id": event_id,
                    "identity": f"identity-{sequence}",
                    "outcome": outcome,
                    "sequence": 1,
                    "session_id": session_id,
                    "subject_id": subject_id,
                    "type": event_type,
                    "workflow_sequence": sequence,
                }
                event.update(extra)
                events.append(event)
                return event_id
            task_data: list[tuple[str, str, str, str]] = []
            for feature_id, task_id, _ in (("FEAT-001", "TASK-001-01", []), ("FEAT-002", "TASK-002-01", [])):
                design = add("feature-design", "completed", feature_id, feature_id)
                provenance = add("feature-assurance-provenance", "pass", feature_id, feature_id, design_event_id=design)
                implementability = add("feature-assurance-implementability", "pass", feature_id, feature_id, design_event_id=design, provenance_event_id=provenance)
                approval = add("human-approval", "approved", feature_id, feature_id, provenance_event_id=provenance, implementability_event_id=implementability, conversation_message_id=f"MSG-{feature_id}", source="platform-human-event")
                preflight = add("preflight", "pass", feature_id, task_id, approval_event_id=approval)
                task_data.append((feature_id, task_id, preflight, approval))
            def blob(path: str) -> str:
                return "sha256:" + hashlib.sha256((root / path).read_bytes()).hexdigest()
            def impl(feature_id: str, task_id: str, preflight: str, base: str, head: str, path: str) -> str:
                return add("implementation", "completed", feature_id, task_id, preflight_event_id=preflight, base_revision=base, head_revision=head, current_revision=head, changed_paths=[path], head_blob_digests={path: blob(path)}, current_blob_digests={path: blob(path)})
            deferred_preflight = next(event for event in events if event["id"] == task_data[1][2])
            events.remove(deferred_preflight)
            impl_one = impl("FEAT-001", "TASK-001-01", task_data[0][2], checkpoint, head_one, "impl-one.txt")

            evidence_dir = Path(directory) / "evidence"
            evidence_dir.mkdir(mode=0o700)
            def raw(path: str, revision: str) -> dict[str, str]:
                status = subprocess.run(["git", "status", "--porcelain=v1"], cwd=root, capture_output=True, check=True).stdout
                value: dict[str, object] = {
                    "argv": ["go", "test", "./..."], "cwd": root.resolve().as_posix(), "duration_ms": 1,
                    "ended_at": "2026-08-28T00:00:01+00:00", "environment": {
                        "cwd": root.resolve().as_posix(), "execution_identity": {"effective_uid": os.geteuid(), "uid": os.getuid(), "user": __import__("getpass").getuser()},
                        "git_dirty": False, "git_revision": revision, "git_status_sha256": "sha256:" + hashlib.sha256(status).hexdigest(), "git_untracked": False,
                        "platform": "test", "python": "test", "repository": root.resolve().as_posix(), "root_relative_cwd": ".", "session_id": session_id, "tool_version": "go test",
                    }, "exit_code": 0, "input_digests": {}, "repository": root.resolve().as_posix(), "revision": revision, "schema_version": 1, "session_id": session_id,
                    "started_at": "2026-08-28T00:00:00+00:00", "stderr_sha256": "sha256:" + "0" * 64, "stdout_sha256": "sha256:" + "0" * 64,
                }
                projection = {key: item for key, item in value.items() if key not in {"duration_ms", "ended_at", "started_at"}}
                projection["environment"] = {key: item for key, item in projection["environment"].items() if key != "cwd"}  # type: ignore[union-attr]
                projection["input_digests"] = {}
                value["comparison_excludes"] = ["duration_ms", "started_at", "ended_at", "environment.cwd", "absolute input root"]
                value["comparison_projection_sha256"] = "sha256:" + hashlib.sha256(json.dumps(projection, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
                target = evidence_dir / f"{path.replace('/', '-')}.json"
                target.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
                target.chmod(0o600)
                return {"path": target.resolve().as_posix(), "digest": project_adapter.digest(target)}
            verify_one = add("verification", "pass", "FEAT-001", "TASK-001-01", implementation_event_id=impl_one, evidence=[raw("one", head_one)], tool_version="go test")
            add("conformance", "pass", "FEAT-001", "TASK-001-01", implementation_event_id=impl_one, verification_event_id=verify_one)
            events.append(deferred_preflight)
            impl_two = impl("FEAT-002", "TASK-002-01", task_data[1][2], head_one, head_two, "impl-two.txt")
            workflow_path = root / "documents/tools/workflowctl/README.md"
            workflow_path.parent.mkdir(parents=True, exist_ok=True)
            workflow_path.write_text("workflow-only follow-up\n", encoding="utf-8")
            git("add", "documents/tools/workflowctl/README.md")
            git("commit", "-qm", "workflow-only follow-up")
            current_two = git("rev-parse", "HEAD")
            implementation_event = next(event for event in events if event["id"] == impl_two)
            implementation_event["current_revision"] = current_two
            implementation_event["current_blob_digests"] = dict(implementation_event["head_blob_digests"])
            captured_two = evidence_dir / "two-captured.json"
            capture = subprocess.run(
                [
                    sys.executable,
                    str(PROTOTYPE_ROOT / "capture_command.py"),
                    "--root", str(root),
                    "--output", str(captured_two),
                    "--profile", "verification",
                    "--implementation-event-id", impl_two,
                    "--revision", current_two,
                    "--", sys.executable, "-c", "pass",
                ],
                cwd=PROTOTYPE_ROOT,
                check=False,
                capture_output=True,
                text=True,
                env={**os.environ, "CODEX_SESSION_ID": session_id},
            )
            self.assertEqual(capture.returncode, 0, capture.stderr)
            captured_value = workflowctl.load_json(captured_two)
            verify_two = add(
                "verification",
                "pass",
                "FEAT-002",
                "TASK-002-01",
                implementation_event_id=impl_two,
                evidence=[{"path": captured_two.resolve().as_posix(), "digest": project_adapter.digest(captured_two)}],
                tool_version=captured_value["environment"]["tool_version"],
            )
            add("conformance", "pass", "FEAT-002", "TASK-002-01", implementation_event_id=impl_two, verification_event_id=verify_two)
            for workflow_sequence, event in enumerate(events, start=1):
                event["workflow_sequence"] = workflow_sequence
            value = {"canonical_digest": canonical, "checkpoint_canonical_digest": checkpoint_canonical, "checkpoint_handoff_digests": handoff_digests, "checkpoint_revision": checkpoint, "events": events, "handoff_digests": handoff_digests, "repository": root.resolve().as_posix(), "schema_version": 2, "session_id": session_id}
            evidence = evidence_dir / "envelope.json"
            evidence.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
            evidence.chmod(0o600)
            report = project_adapter.session_evidence_status_v2(root, evidence)
            self.assertEqual(report["session_completed_features"], ["FEAT-001", "FEAT-002"])
            self.assertEqual(set(report["implementation_completed_tasks_in_current_session"]), {"TASK-001-01", "TASK-002-01"})
            self.assertEqual(set(report["implementation_ready_tasks_in_current_session"]), {"TASK-001-01", "TASK-002-01"})
            for gate, subject in (("implementation-start", "TASK-002-01"), ("implementation-completion", "TASK-002-01"), ("implementation-completion", "FEAT-002")):
                output = Path(directory) / f"{gate}-{subject}.json"
                self.assertEqual(project_adapter.main(["check", str(root), "--session-evidence", str(evidence), "--gate", gate, "--subject-id", subject, "--output", str(output)]), 0)
            self.assertEqual(project_adapter.main(["status", str(root), "--session-evidence", str(evidence)]), 0)
            inverse = json.loads(json.dumps(value))
            inverse_preflight = next(event for event in inverse["events"] if event["id"] == task_data[1][2])
            inverse["events"].remove(inverse_preflight)
            inverse["events"].insert(next(index for index, event in enumerate(inverse["events"]) if event["id"] == impl_one), inverse_preflight)
            for workflow_sequence, event in enumerate(inverse["events"], start=1):
                event["workflow_sequence"] = workflow_sequence
            inverse_path = evidence_dir / "inverse-order.json"
            inverse_path.write_text(json.dumps(inverse, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
            inverse_path.chmod(0o600)
            inverse_report = project_adapter.session_evidence_status_v2(root, inverse_path)
            self.assertEqual(inverse_report["session_completed_features"], ["FEAT-001"])

            retry = json.loads(json.dumps(value))
            old_verify = next(event for event in retry["events"] if event["id"] == verify_one)
            old_conformance = next(event for event in retry["events"] if event["type"] == "conformance" and event["feature_id"] == "FEAT-001")
            retry_verify = dict(old_verify)
            retry_verify.update({"id": "V2-RETRY-VERIFY", "identity": "identity-retry-verify", "sequence": 2, "supersedes": old_verify["id"]})
            retry_conformance = dict(old_conformance)
            retry_conformance.update({"id": "V2-RETRY-CONFORMANCE", "identity": "identity-retry-conformance", "sequence": 2, "supersedes": old_conformance["id"], "verification_event_id": retry_verify["id"]})
            retry["events"].extend([retry_verify, retry_conformance])
            for workflow_sequence, event in enumerate(retry["events"], start=1):
                event["workflow_sequence"] = workflow_sequence
            retry_path = evidence_dir / "verification-retry.json"
            retry_path.write_text(json.dumps(retry, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
            retry_path.chmod(0o600)
            retry_report = project_adapter.session_evidence_status_v2(root, retry_path)
            self.assertEqual(set(retry_report["implementation_completed_tasks_in_current_session"]), {"TASK-001-01"})
            self.assertIn(verify_one, {event["id"] for event in retry["events"]})
            self.assertIn(old_conformance["id"], {event["id"] for event in retry["events"]})

            def rejects_raw(name: str, mutate: object) -> None:
                broken = json.loads(json.dumps(value))
                source_event = next(event for event in broken["events"] if event["id"] == verify_one)
                source_entry = source_event["evidence"][0]
                raw_path = Path(source_entry["path"])
                raw_value = json.loads(raw_path.read_text(encoding="utf-8"))
                mutate(raw_value)
                changed_raw = evidence_dir / f"raw-{name}.json"
                changed_raw.write_text(json.dumps(raw_value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
                changed_raw.chmod(0o600)
                source_event["evidence"] = [{"path": changed_raw.resolve().as_posix(), "digest": project_adapter.digest(changed_raw)}]
                target = evidence_dir / f"raw-{name}-envelope.json"
                target.write_text(json.dumps(broken, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
                target.chmod(0o600)
                with self.assertRaises((project_adapter.SessionGateNotSatisfied, workflowctl.PrototypeError)):
                    project_adapter.session_evidence_status_v2(root, target)

            rejects_raw("traversal", lambda raw: raw.update({"input_digests": {"../escape": "sha256:" + "0" * 64}}))
            rejects_raw("binding", lambda raw: raw["environment"].update({"cwd": "/tmp/other"}))
            rejects_raw("bool-status", lambda raw: raw["environment"].update({"git_dirty": "false"}))
            rejects_raw("projection", lambda raw: raw.update({"comparison_projection_sha256": "sha256:" + "0" * 64}))

            stale_path = root / "documents/features/FEAT-001/design.md"
            stale_path.write_text("# stale canonical change\n", encoding="utf-8")
            git("add", "documents/features/FEAT-001/design.md")
            git("commit", "-qm", "stale canonical")
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter.session_evidence_status_v2(root, evidence)

            deleted = root / "impl-two.txt"
            deleted.unlink()
            git("add", "impl-two.txt")
            git("commit", "-qm", "delete implementation path")
            deleted_event = {
                "base_revision": head_two,
                "head_revision": git("rev-parse", "HEAD"),
                "current_revision": git("rev-parse", "HEAD"),
                "changed_paths": ["impl-two.txt"],
                "head_blob_digests": {"impl-two.txt": "sha256:" + "0" * 64},
                "current_blob_digests": {"impl-two.txt": "sha256:" + "0" * 64},
            }
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter._validate_session_v2_implementation(root, deleted_event, latest_for_task=True, head_required=True)

            def rejects(name: str, change: object) -> None:
                broken = json.loads(json.dumps(value))
                change(broken)
                target = evidence_dir / f"{name}.json"
                target.write_text(json.dumps(broken, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
                target.chmod(0o600)
                with self.assertRaises((project_adapter.SessionGateNotSatisfied, workflowctl.PrototypeError)):
                    project_adapter.session_evidence_status_v2(root, target)

            rejects("workflow-sequence-bool", lambda broken: broken["events"][0].update({"workflow_sequence": True}))
            rejects("per-type-extra", lambda broken: broken["events"][0].update({"source": "unexpected"}))
            rejects("per-type-missing", lambda broken: broken["events"][0].pop("feature_id"))
            rejects("cross-task-reference", lambda broken: broken["events"][-1].update({"verification_event_id": verify_one}))
            rejects("identity-collision", lambda broken: broken["events"][events.index(next(event for event in events if event["type"] == "conformance" and event["feature_id"] == "FEAT-002"))].update({"identity": events[1]["identity"]}))
            with mock.patch.dict(os.environ, {"CODEX_SESSION_ID": "SESSION-OLD"}):
                with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                    project_adapter.session_evidence_status_v2(root, evidence)

    def test_checkpoint_attestation_unlocks_only_local_dependent_task(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            documents = root / "documents"
            for relative in ("requirements/requirements.md", "planning/feature-map.md", "design/architecture.md"):
                path = documents / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"# {relative}\n", encoding="utf-8")
            feature = documents / "features/FEAT-001"
            feature.mkdir(parents=True)
            (feature / "requirements.md").write_text("# Requirements\n", encoding="utf-8")
            (feature / "design.md").write_text("# Design\n", encoding="utf-8")
            (feature / "tasks.md").write_text(
                "# Tasks\n\n<!-- acceptance-owner: AC-TASK-001-01 -->\n"
                "<!-- acceptance-owner: AC-TASK-001-02 -->\n",
                encoding="utf-8",
            )
            workflowctl.atomic_write_json(feature / "tasks.manifest.json", {
                "feature_id": "FEAT-001",
                "schema_version": 1,
                "tasks": [
                    {
                        "acceptance_ids": ["AC-TASK-001-01"],
                        "dependencies": [],
                        "external_dependencies": [],
                        "id": "TASK-001-01",
                        "logical_area": "checkpoint",
                        "title": "attested dependency",
                    },
                    {
                        "acceptance_ids": ["AC-TASK-001-02"],
                        "dependencies": ["TASK-001-01"],
                        "external_dependencies": [],
                        "id": "TASK-001-02",
                        "logical_area": "dependent",
                        "title": "dependent implementation",
                    },
                ],
            })
            self.assertEqual(project_adapter.generate_handoffs(root, check=False), 0)

            def git(*args: str) -> str:
                return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()

            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            git("add", ".")
            git("commit", "-qm", "baseline")
            checkpoint = git("rev-parse", "HEAD")
            scope = sorted(project_adapter.canonical_scope(root, "FEAT-001"))
            canonical = workflowctl.subject_digest(root, scope)
            handoff = project_adapter.digest(feature / "implementation-handoff.json")
            evidence = Path(directory) / "checkpoint-raw.json"
            capture = subprocess.run([
                sys.executable,
                str(PROTOTYPE_ROOT / "capture_command.py"),
                "--root", str(root),
                "--output", str(evidence),
                "--profile", "checkpoint-verification",
                "--subject-id", "TASK-001-01",
                "--feature-id", "FEAT-001",
                "--checkpoint-revision", checkpoint,
                "--canonical-digest", canonical,
                "--handoff-digest", handoff,
                "--", sys.executable, "-c", "pass",
            ], check=False, capture_output=True, text=True, env={**os.environ, "CODEX_SESSION_ID": "SESSION-001"})
            self.assertEqual(capture.returncode, 0, capture.stderr)
            raw_capture = workflowctl.load_json(evidence)

            sequence = 0
            events: list[dict[str, object]] = []

            def add(event_type: str, outcome: str, subject_id: str, **extra: object) -> str:
                nonlocal sequence
                sequence += 1
                event_id = f"ATT-{sequence}"
                event = {
                    "canonical_digest": canonical,
                    "feature_id": "FEAT-001",
                    "id": event_id,
                    "identity": f"identity-{sequence}",
                    "outcome": outcome,
                    "sequence": 1,
                    "session_id": "SESSION-001",
                    "subject_id": subject_id,
                    "type": event_type,
                    "workflow_sequence": sequence,
                }
                event.update(extra)
                events.append(event)
                return event_id

            design = add("feature-design", "completed", "FEAT-001")
            provenance = add("feature-assurance-provenance", "pass", "FEAT-001", design_event_id=design)
            implementability = add(
                "feature-assurance-implementability", "pass", "FEAT-001",
                design_event_id=design, provenance_event_id=provenance,
            )
            approval = add(
                "human-approval", "approved", "FEAT-001",
                provenance_event_id=provenance, implementability_event_id=implementability,
                conversation_message_id="MSG-ATT", source="platform-human-event",
            )
            checkpoint_verification = add(
                "checkpoint-verification", "pass", "TASK-001-01",
                approval_event_id=approval, observed_revision=checkpoint,
                evidence=[{"path": evidence.resolve().as_posix(), "digest": project_adapter.digest(evidence)}],
                tool_version=raw_capture["environment"]["tool_version"],
            )
            add(
                "checkpoint-conformance", "pass", "TASK-001-01",
                approval_event_id=approval,
                checkpoint_verification_event_id=checkpoint_verification,
            )
            add("preflight", "pass", "TASK-001-02", approval_event_id=approval)
            envelope = {
                "canonical_digest": canonical,
                "checkpoint_canonical_digest": project_adapter._git_tree_digest(root, checkpoint, set(scope)),
                "checkpoint_handoff_digest": handoff,
                "checkpoint_revision": checkpoint,
                "events": events,
                "handoff_digest": handoff,
                "repository": root.resolve().as_posix(),
                "schema_version": 2,
                "session_id": "SESSION-001",
            }
            envelope_path = Path(directory) / "envelope.json"
            envelope_path.write_text(json.dumps(envelope, sort_keys=True) + "\n", encoding="utf-8")
            envelope_path.chmod(0o600)
            report = project_adapter.session_evidence_status_v2(root, envelope_path)
            self.assertEqual(report["dependency_attested_tasks_in_current_session"], ["TASK-001-01"])
            self.assertEqual(report["implementation_ready_tasks_in_current_session"], ["TASK-001-02"])
            self.assertEqual(report["implementation_completed_tasks_in_current_session"], [])
            self.assertEqual(report["session_completed_features"], [])
            self.assertFalse(report["state"]["features"]["FEAT-001"]["tasks"]["TASK-001-01"]["start_in_current_session"])

            missing = json.loads(json.dumps(envelope))
            missing["events"] = [event for event in missing["events"] if event["type"] != "checkpoint-conformance"]
            for sequence, event in enumerate(missing["events"], start=1):
                event["workflow_sequence"] = sequence
            missing_path = Path(directory) / "missing-conformance.json"
            missing_path.write_text(json.dumps(missing) + "\n", encoding="utf-8")
            missing_path.chmod(0o600)
            missing_report = project_adapter.session_evidence_status_v2(root, missing_path)
            self.assertEqual(missing_report["dependency_attested_tasks_in_current_session"], [])
            self.assertEqual(missing_report["implementation_ready_tasks_in_current_session"], [])

            (root / "non-canonical.txt").write_text("advance\n", encoding="utf-8")
            git("add", "non-canonical.txt")
            git("commit", "-qm", "advance head")
            advanced = json.loads(json.dumps(envelope))
            envelope_path.write_text(json.dumps(advanced, sort_keys=True) + "\n", encoding="utf-8")
            self.assertNotEqual(git("rev-parse", "HEAD"), checkpoint)
            report = project_adapter.session_evidence_status_v2(root, envelope_path)
            self.assertEqual(report["dependency_attested_tasks_in_current_session"], [])
            self.assertEqual(report["implementation_ready_tasks_in_current_session"], [])
            head = git("rev-parse", "HEAD")
            workflow_path = root / "documents/tools/workflowctl/README.md"
            workflow_path.parent.mkdir(parents=True, exist_ok=True)
            workflow_path.write_text("recorded session current\n", encoding="utf-8")
            git("add", str(workflow_path.relative_to(root)))
            git("commit", "-qm", "record session workflow current")
            recorded_current = git("rev-parse", "HEAD")
            implementation = {
                "base_revision": checkpoint,
                "canonical_digest": canonical,
                "changed_paths": ["non-canonical.txt"],
                "current_blob_digests": {"non-canonical.txt": project_adapter.digest(root / "non-canonical.txt")},
                "current_revision": recorded_current,
                "feature_id": "FEAT-001",
                "head_blob_digests": {"non-canonical.txt": project_adapter.digest(root / "non-canonical.txt")},
                "head_revision": head,
                "id": "ATT-9",
                "identity": "implementation-after-checkpoint",
                "outcome": "observed",
                "preflight_event_id": "ATT-7",
                "sequence": 1,
                "session_id": "SESSION-001",
                "subject_id": "TASK-001-02",
                "type": "implementation",
                "workflow_sequence": 8,
            }
            advanced["events"].append(implementation)
            envelope_path.write_text(json.dumps(advanced, sort_keys=True) + "\n", encoding="utf-8")
            report = project_adapter.session_evidence_status_v2(root, envelope_path)
            self.assertEqual(report["dependency_attested_tasks_in_current_session"], [])
            self.assertEqual(report["implementation_ready_tasks_in_current_session"], ["TASK-001-02"])
            verification_path = Path(directory) / "verification-after-checkpoint.json"
            capture = subprocess.run([
                sys.executable,
                str(PROTOTYPE_ROOT / "capture_command.py"),
                "--root", str(root),
                "--output", str(verification_path),
                "--profile", "verification",
                "--implementation-event-id", "ATT-9",
                "--revision", recorded_current,
                "--", sys.executable, "-c", "pass",
            ], check=False, capture_output=True, text=True, env={**os.environ, "CODEX_SESSION_ID": "SESSION-001"})
            self.assertEqual(capture.returncode, 0, capture.stderr)
            verification = {
                "canonical_digest": canonical,
                "evidence": [{"digest": project_adapter.digest(verification_path), "path": verification_path.resolve().as_posix()}],
                "feature_id": "FEAT-001",
                "id": "ATT-10",
                "identity": "verification-after-checkpoint",
                "implementation_event_id": "ATT-9",
                "outcome": "pass",
                "sequence": 1,
                "session_id": "SESSION-001",
                "subject_id": "TASK-001-02",
                "tool_version": workflowctl.load_json(verification_path)["environment"]["tool_version"],
                "type": "verification",
                "workflow_sequence": 9,
            }
            conformance = {
                "canonical_digest": canonical,
                "feature_id": "FEAT-001",
                "id": "ATT-11",
                "identity": "conformance-after-checkpoint",
                "implementation_event_id": "ATT-9",
                "outcome": "pass",
                "sequence": 1,
                "session_id": "SESSION-001",
                "subject_id": "TASK-001-02",
                "type": "conformance",
                "verification_event_id": "ATT-10",
                "workflow_sequence": 10,
            }
            advanced["events"].extend([verification, conformance])
            envelope_path.write_text(json.dumps(advanced, sort_keys=True) + "\n", encoding="utf-8")
            report = project_adapter.session_evidence_status_v2(root, envelope_path)
            self.assertEqual(report["implementation_completed_tasks_in_current_session"], ["TASK-001-02"])
            self.assertEqual(report["session_completed_features"], [])

            workflow_path.write_text("effective session current\n", encoding="utf-8")
            git("add", str(workflow_path.relative_to(root)))
            git("commit", "-qm", "advance session workflow current")
            effective_current = git("rev-parse", "HEAD")
            stale_report = project_adapter.session_evidence_status_v2(root, envelope_path)
            self.assertEqual(stale_report["implementation_completed_tasks_in_current_session"], [])
            self.assertIn("WF-PROJECT-VERIFICATION-STALE", {item["code"] for item in stale_report["findings"]})

            retry_path = Path(directory) / "verification-effective-current.json"
            retry_capture = subprocess.run([
                sys.executable,
                str(PROTOTYPE_ROOT / "capture_command.py"),
                "--root", str(root),
                "--output", str(retry_path),
                "--profile", "verification",
                "--implementation-event-id", "ATT-9",
                "--revision", effective_current,
                "--", sys.executable, "-c", "pass",
            ], check=False, capture_output=True, text=True, env={**os.environ, "CODEX_SESSION_ID": "SESSION-001"})
            self.assertEqual(retry_capture.returncode, 0, retry_capture.stderr)
            retry_verification = dict(verification)
            retry_verification.update({
                "evidence": [{"digest": project_adapter.digest(retry_path), "path": retry_path.resolve().as_posix()}],
                "id": "ATT-12",
                "identity": "verification-effective-current",
                "sequence": 2,
                "supersedes": verification["id"],
                "tool_version": workflowctl.load_json(retry_path)["environment"]["tool_version"],
                "workflow_sequence": 11,
            })
            retry_conformance = dict(conformance)
            retry_conformance.update({
                "id": "ATT-13",
                "identity": "conformance-effective-current",
                "sequence": 2,
                "supersedes": conformance["id"],
                "verification_event_id": retry_verification["id"],
                "workflow_sequence": 12,
            })
            advanced["events"].extend([retry_verification, retry_conformance])
            envelope_path.write_text(json.dumps(advanced, sort_keys=True) + "\n", encoding="utf-8")
            retry_report = project_adapter.session_evidence_status_v2(root, envelope_path)
            self.assertEqual(retry_report["implementation_completed_tasks_in_current_session"], ["TASK-001-02"])

    def test_checkpoint_verification_requires_checkpoint_revision(self) -> None:
        self.assertIn("checkpoint-verification", project_adapter.SESSION_EVIDENCE_V2_EVENT_TYPES)
        self.assertIn("checkpoint-conformance", project_adapter.SESSION_EVIDENCE_V2_EVENT_TYPES)
        self.assertIn("checkpoint_verification_event_id", project_adapter.SESSION_EVIDENCE_V2_EVENT_ALLOWED_KEYS)
        self.assertIn("observed_revision", project_adapter.SESSION_EVIDENCE_V2_EVENT_ALLOWED_KEYS)

    def test_session_v2_frozen_attempt_rejects_revision_blob_and_dirty_drift(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            root.mkdir()
            tracked = root / "implementation.txt"
            tracked.write_text("implementation\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "checkpoint"], cwd=root, check=True)
            checkpoint = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True).stdout.strip()
            tracked.write_text("implementation v2\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "implementation"], cwd=root, check=True)
            head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True).stdout.strip()
            event = {
                "base_revision": checkpoint,
                "head_revision": head,
                "current_revision": head,
                "changed_paths": ["implementation.txt"],
                "head_blob_digests": {"implementation.txt": project_adapter.digest(tracked)},
                "current_blob_digests": {"implementation.txt": project_adapter.digest(tracked)},
            }
            project_adapter._validate_session_v2_implementation(root, event, latest_for_task=True, head_required=True, expected_base=checkpoint)
            pair = ("TASK-001-01", {"id": "CHECKPOINT-VERIFY", "observed_revision": checkpoint}, {"id": "CHECKPOINT-CONFORMANCE", "subject_id": "TASK-001-01", "checkpoint_verification_event_id": "CHECKPOINT-VERIFY", "workflow_sequence": 0})
            project_adapter.validate_host_frozen_attempt(root, {}, checkpoint, [pair], {"workflow_sequence": 1}, {**event, "workflow_sequence": 2})
            missing_host_blobs = dict(event)
            missing_host_blobs.pop("head_blob_digests")
            missing_host_blobs.pop("current_blob_digests")
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter.validate_host_frozen_attempt(root, {}, checkpoint, [pair], {"workflow_sequence": 1}, {**missing_host_blobs, "workflow_sequence": 2})
            for mutation in ("base", "head", "blob"):
                broken = dict(event)
                if mutation == "base":
                    broken["base_revision"] = "0" * 40
                elif mutation == "head":
                    broken["head_revision"] = checkpoint
                    broken["current_revision"] = checkpoint
                else:
                    broken["head_blob_digests"] = {"implementation.txt": "sha256:" + "0" * 64}
                with self.subTest(mutation=mutation), self.assertRaises(project_adapter.SessionGateNotSatisfied):
                    project_adapter._validate_session_v2_implementation(root, broken, latest_for_task=True, head_required=True, expected_base=checkpoint)
            (root / "dirty.txt").write_text("dirty\n", encoding="utf-8")
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter._validate_session_v2_implementation(root, event, latest_for_task=True, head_required=True, expected_base=checkpoint)
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter.validate_host_frozen_attempt(root, {}, checkpoint, [pair], {"workflow_sequence": 1}, {**event, "workflow_sequence": 2})

    def test_host_ledger_accepts_checkpoint_events_and_separate_receipts(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        ledger_path, ledger = self.ledger_copy(root)
        events = ledger["events"]
        implementation = next(event for event in events if event["type"] == "implementation")
        implementation["head_blob_digests"] = {path: "sha256:" + "0" * 64 for path in implementation["changed_paths"]}
        implementation["current_blob_digests"] = dict(implementation["head_blob_digests"])
        approval = next(event for event in events if event["type"] == "human-approval")
        verification = {
            "assertion": "checkpoint observed",
            "assertion_digest": "",
            "approval_event_id": approval["id"],
            "evidence": [{
                "digest": project_adapter.digest(root / "evidence/runs/EV-VERIFY.json"),
                "path": "evidence/runs/EV-VERIFY.json",
            }],
            "id": "EV-CHECKPOINT-VERIFY",
            "identity": "checkpoint-verification-agent",
            "observed_revision": "head-001",
            "outcome": "pass",
            "sequence": 1,
            "source": "orchestrator-run-event",
            "subject_id": "TASK-002-03",
            "type": "checkpoint-verification",
            "workflow_sequence": 10,
            "tool_version": "go fixture",
        }
        verification["assertion_digest"] = "sha256:" + hashlib.sha256(verification["assertion"].encode()).hexdigest()
        conformance = {
            "assertion": "checkpoint conforms",
            "assertion_digest": "",
            "approval_event_id": approval["id"],
            "checkpoint_verification_event_id": verification["id"],
            "id": "EV-CHECKPOINT-CONFORMANCE",
            "identity": "checkpoint-conformance-agent",
            "outcome": "pass",
            "sequence": 1,
            "source": "orchestrator-run-event",
            "subject_id": "TASK-002-03",
            "type": "checkpoint-conformance",
            "workflow_sequence": 11,
        }
        conformance["assertion_digest"] = "sha256:" + hashlib.sha256(conformance["assertion"].encode()).hexdigest()
        ledger["events"].extend([verification, conformance])
        workflowctl.atomic_write_json(ledger_path, ledger)

        loaded = workflowctl.load_event_ledger(ledger_path)
        self.assertIn("checkpoint-verification", workflowctl.RECEIPT_TYPES)
        self.assertIn("checkpoint-conformance", workflowctl.RECEIPT_TYPES)
        verification_receipt = workflowctl.prepare_receipt(root, ledger_path, verification["id"])
        conformance_receipt = workflowctl.prepare_receipt(root, ledger_path, conformance["id"])
        self.assertTrue(verification_receipt.is_file())
        self.assertTrue(conformance_receipt.is_file())
        workflowctl.bind_receipt(root, ledger_path, verification["id"])
        workflowctl.bind_receipt(root, ledger_path, conformance["id"])
        self.assertTrue(workflowctl.seal_event_receipt(root, ledger_path, verification["id"]).is_file())
        self.assertTrue(workflowctl.seal_event_receipt(root, ledger_path, conformance["id"]).is_file())
        self.assertEqual(loaded[conformance["id"]]["checkpoint_verification_event_id"], verification["id"])

    def test_capture_checkpoint_profile_writes_exact_binding(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            root.mkdir()
            (root / "input.txt").write_text("input\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "baseline"], cwd=root, check=True)
            checkpoint = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True).stdout.strip()
            canonical = "sha256:" + "1" * 64
            handoff = "sha256:" + "2" * 64
            with tempfile.TemporaryDirectory() as output_directory:
                output = Path(output_directory) / "checkpoint.json"
                command = [
                    sys.executable,
                    str(PROTOTYPE_ROOT / "capture_command.py"),
                    "--root", str(root),
                    "--output", str(output),
                    "--profile", "checkpoint-verification",
                    "--subject-id", "TASK-001-01",
                    "--feature-id", "FEAT-001",
                    "--checkpoint-revision", checkpoint,
                    "--canonical-digest", canonical,
                    "--handoff-digest", handoff,
                    "--", sys.executable, "-c", "pass",
                ]
                result = subprocess.run(command, check=False, capture_output=True, text=True, env={**os.environ, "CODEX_SESSION_ID": "SESSION-001"})
                self.assertEqual(result.returncode, 0, result.stderr)
                value = workflowctl.load_json(output)
                self.assertEqual(value["binding"], {
                    "canonical_digest": canonical,
                    "checkpoint_revision": checkpoint,
                    "feature_id": "FEAT-001",
                    "handoff_digest": handoff,
                    "profile": "checkpoint-verification",
                    "subject_id": "TASK-001-01",
                })

    def test_discussion_view_is_registered_and_staleness_is_derived(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "documents"
            for relative in ("requirements/requirements.md", "planning/feature-map.md", "design/architecture.md", "features/FEAT-002/design.md", "features/FEAT-002/requirements.md"):
                path = documents / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"# {relative}\n", encoding="utf-8")
            html = documents / "discussion-views/FEAT-002/screen-design/index.html"
            html.parent.mkdir(parents=True)
            html.write_text(discussion_html(), encoding="utf-8")
            source = "documents/features/FEAT-002/design.md"

            manifest = project_adapter.register_discussion_view(root, "FEAT-002", "screen-design", [source])
            report = project_adapter.status(root)

            self.assertTrue(manifest.is_file())
            self.assertEqual(report["state"]["discussion_views"], [{
                "feature_id": "FEAT-002",
                "path": "documents/discussion-views/FEAT-002/screen-design",
                "state": "current",
                "topic_id": "screen-design",
            }])
            self.assertFalse(any(item["code"].startswith("WF-PROJECT-DISCUSSION-VIEW") for item in report["findings"]))
            self.assertFalse(any("discussion-views" in path for path in project_adapter.canonical_scope(root, "FEAT-002")))
            inventory = next(item for item in project_adapter.feature_inventory(root) if item["feature_id"] == "FEAT-002")
            self.assertFalse(any("discussion-views" in path for path in inventory["source_digests"]))
            documents_states, documents_findings = project_adapter.scan_discussion_views(documents, {"FEAT-002"})
            self.assertEqual(documents_states[0]["state"], "current")
            self.assertEqual(documents_findings, [])
            with self.assertRaises(workflowctl.PrototypeError):
                project_adapter.register_discussion_view(documents, "FEAT-002", "screen-design", ["features/FEAT-002/design.md"])

            (documents / "features/FEAT-002/design.md").write_text("# changed\n", encoding="utf-8")
            stale = project_adapter.status(root)
            self.assertEqual(stale["state"]["discussion_views"][0]["state"], "stale")
            self.assertIn("WF-PROJECT-DISCUSSION-VIEW-STALE", {item["code"] for item in stale["findings"]})

            project_adapter.register_discussion_view(root, "FEAT-002", "screen-design", [source])
            html.write_text(html.read_text(encoding="utf-8").replace("Screen", "Changed screen"), encoding="utf-8")
            html_stale = project_adapter.status(root)
            self.assertEqual(html_stale["state"]["discussion_views"][0]["state"], "stale")

    def test_discussion_view_detects_unregistered_and_external_resources(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "documents"
            for relative in ("requirements/requirements.md", "planning/feature-map.md", "design/architecture.md", "features/FEAT-002/design.md", "features/FEAT-002/requirements.md"):
                path = documents / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"# {relative}\n", encoding="utf-8")
            html = documents / "discussion-views/FEAT-002/screen-design/index.html"
            html.parent.mkdir(parents=True)
            html.write_text(discussion_html(), encoding="utf-8")

            unregistered = project_adapter.status(root)
            self.assertIn("WF-PROJECT-DISCUSSION-VIEW-UNREGISTERED", {item["code"] for item in unregistered["findings"]})
            self.assertEqual(project_adapter.main(["check-discussion-views", str(root)]), 1)

            forbidden_cases = (
                '<script src="https://example.invalid/app.js"></script>',
                '<img srcset="data:image/png;base64,AAAA 1x, https://example.invalid/image.png 2x">',
                '<svg><image href="https://example.invalid/image.svg"></image></svg>',
                '<script>navigator.sendBeacon("https://example.invalid", "data")</script>',
                '<script>const image = new Image(); image.src = "https://example.invalid/image.png";</script>',
                '<input type="image" src="https://example.invalid/button.png">',
                '<img src="https://example.invalid/a" src="data:image/png;base64,AAAA">',
                '<iframe srcdoc="&lt;img src=https://example.invalid/a&gt;"></iframe>',
                "<script>window['fet'+'ch']('https://example.invalid')</script>",
                '<script src="data:text/javascript,location.href=\'https://example.invalid\'"></script>',
                '<style>body { background: url(https://example.invalid/a); }</style>',
            )
            for forbidden in forbidden_cases:
                with self.subTest(forbidden=forbidden):
                    html.write_text(discussion_html(forbidden), encoding="utf-8")
                    self.assertTrue(project_adapter.validate_discussion_html(html))
                    with self.assertRaises(workflowctl.PrototypeError):
                        project_adapter.register_discussion_view(root, "FEAT-002", "screen-design", ["documents/features/FEAT-002/design.md"])

            html.write_text(discussion_html("<main><code>fetch()</code><p>CSS url(foo)</p></main>"), encoding="utf-8")
            self.assertEqual(project_adapter.validate_discussion_html(html), [])

            html.write_text('<!doctype html><html><head><title>View</title></head><body><main>Screen</main></body></html>\n', encoding="utf-8")
            self.assertIn("exactly one required static Content-Security-Policy meta is required", project_adapter.validate_discussion_html(html))

    def test_discussion_view_cli_register_and_check(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "documents"
            for relative in ("requirements/requirements.md", "planning/feature-map.md", "design/architecture.md", "features/FEAT-002/design.md", "features/FEAT-002/requirements.md"):
                path = documents / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"# {relative}\n", encoding="utf-8")
            html = documents / "discussion-views/FEAT-002/screen-design/index.html"
            html.parent.mkdir(parents=True)
            html.write_text(discussion_html(), encoding="utf-8")

            self.assertEqual(project_adapter.main([
                "register-discussion-view",
                str(root),
                "--feature-id",
                "FEAT-002",
                "--topic-id",
                "screen-design",
                "--source",
                "documents/features/FEAT-002/design.md",
            ]), 0)
            self.assertEqual(project_adapter.main(["check-discussion-views", str(root)]), 0)

    def test_discussion_view_rejects_noncanonical_source_and_unmanaged_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "documents"
            for relative in ("requirements/requirements.md", "planning/feature-map.md", "design/architecture.md", "features/FEAT-002/design.md", "features/FEAT-002/requirements.md"):
                path = documents / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"# {relative}\n", encoding="utf-8")
            html = documents / "discussion-views/FEAT-002/screen-design/index.html"
            html.parent.mkdir(parents=True)
            html.write_text(discussion_html(), encoding="utf-8")
            outside = documents / "notes.md"
            outside.write_text("not canonical\n", encoding="utf-8")
            feature_html = documents / "features/FEAT-002/not-canonical.html"
            feature_html.write_text("not canonical\n", encoding="utf-8")

            with self.assertRaises(workflowctl.PrototypeError):
                project_adapter.register_discussion_view(root, "FEAT-002", "screen-design", ["documents/notes.md"])
            with self.assertRaises(workflowctl.PrototypeError):
                project_adapter.register_discussion_view(root, "FEAT-002", "screen-design", ["documents/features/FEAT-002/not-canonical.html"])
            with self.assertRaises(workflowctl.PrototypeError):
                project_adapter.register_discussion_view(root, "FEAT-002", "screen-design", ["documents/design/architecture.md"])
            self.assertNotIn("documents/features/FEAT-002/not-canonical.html", project_adapter.canonical_scope(root, "FEAT-002"))

            project_adapter.register_discussion_view(root, "FEAT-002", "screen-design", ["documents/features/FEAT-002/design.md"])
            unmanaged = html.parent / "assets"
            unmanaged.mkdir()
            (unmanaged / "style.css").write_text("body {}\n", encoding="utf-8")
            report = project_adapter.status(root)
            self.assertIn("WF-PROJECT-DISCUSSION-VIEW-MALFORMED", {item["code"] for item in report["findings"]})

    def test_discussion_view_detects_orphan_and_malformed_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "documents"
            for relative in ("requirements/requirements.md", "planning/feature-map.md", "design/architecture.md", "features/FEAT-002/design.md", "features/FEAT-002/requirements.md"):
                path = documents / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"# {relative}\n", encoding="utf-8")
            orphan = documents / "discussion-views/FEAT-999/screen-design/index.html"
            orphan.parent.mkdir(parents=True)
            orphan.write_text(discussion_html(), encoding="utf-8")
            (documents / "features/FEAT-999").mkdir()
            with self.assertRaises(workflowctl.PrototypeError):
                project_adapter.register_discussion_view(root, "FEAT-999", "screen-design", ["documents/design/architecture.md"])
            malformed = documents / "discussion-views/FEAT-002/screen-design"
            malformed.mkdir(parents=True)
            (malformed / "index.html").write_text(discussion_html(), encoding="utf-8")
            (malformed / "manifest.json").write_text("{}\n", encoding="utf-8")

            report = project_adapter.status(root)
            codes = {item["code"] for item in report["findings"]}
            self.assertIn("WF-PROJECT-DISCUSSION-VIEW-ORPHAN", codes)
            self.assertIn("WF-PROJECT-DISCUSSION-VIEW-MALFORMED", codes)

    def test_discussion_view_scan_rejects_symlinked_root(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "documents"
            (documents / "features/FEAT-002").mkdir(parents=True)
            (documents / "features/FEAT-002/requirements.md").write_text("# Requirements\n", encoding="utf-8")
            (documents / "features/FEAT-002/design.md").write_text("# Design\n", encoding="utf-8")
            outside = root / "outside"
            (outside / "FEAT-002/screen-design").mkdir(parents=True)
            (documents / "discussion-views").symlink_to(outside, target_is_directory=True)

            states, findings = project_adapter.scan_discussion_views(root, {"FEAT-002"})

            self.assertEqual(states, [])
            self.assertEqual({item["code"] for item in findings}, {"WF-PROJECT-DISCUSSION-VIEW-MALFORMED"})
            with self.assertRaises(workflowctl.PrototypeError):
                project_adapter.open_discussion_directory(root, "FEAT-002", "screen-design")
            with self.assertRaises(workflowctl.PrototypeError):
                project_adapter.repository_file_snapshot(
                    root,
                    "documents/discussion-views/FEAT-002/screen-design/index.html",
                )

    def test_discussion_view_registration_rejects_symlinked_lock_ancestor(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "documents"
            feature = documents / "features/FEAT-002"
            feature.mkdir(parents=True)
            (feature / "requirements.md").write_text("# Requirements\n", encoding="utf-8")
            (feature / "design.md").write_text("# Design\n", encoding="utf-8")
            html = documents / "discussion-views/FEAT-002/screen-design/index.html"
            html.parent.mkdir(parents=True)
            html.write_text(discussion_html(), encoding="utf-8")
            outside = root / "outside-locks"
            outside.mkdir()
            lock_parent = documents / ".ai/workflow/locks/discussion-views"
            lock_parent.mkdir(parents=True)
            (lock_parent / "FEAT-002").symlink_to(outside, target_is_directory=True)

            with self.assertRaises(workflowctl.PrototypeError):
                project_adapter.register_discussion_view(
                    root,
                    "FEAT-002",
                    "screen-design",
                    ["documents/features/FEAT-002/design.md"],
                )

            self.assertEqual(list(outside.iterdir()), [])

    def test_discussion_view_cli_rejects_symlinked_manifest_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "documents"
            feature = documents / "features/FEAT-002"
            feature.mkdir(parents=True)
            (feature / "requirements.md").write_text("# Requirements\n", encoding="utf-8")
            (feature / "design.md").write_text("# Design\n", encoding="utf-8")
            view = documents / "discussion-views/FEAT-002/screen-design"
            view.mkdir(parents=True)
            (view / "index.html").write_text(discussion_html(), encoding="utf-8")
            outside = root / "outside-manifest.json"
            outside.write_text("outside\n", encoding="utf-8")
            (view / "manifest.json").symlink_to(outside)

            exit_code = project_adapter.main([
                "register-discussion-view",
                str(root),
                "--feature-id",
                "FEAT-002",
                "--topic-id",
                "screen-design",
                "--source",
                "documents/features/FEAT-002/design.md",
            ])

            self.assertEqual(exit_code, 2)
            self.assertEqual(outside.read_text(encoding="utf-8"), "outside\n")

    def test_project_receipt_lifecycle_can_reach_implementation_ready(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            documents = root / "documents"
            for relative in ("requirements/requirements.md", "planning/feature-map.md", "design/architecture.md", "features/FEAT-002/design.md", "features/FEAT-002/requirements.md"):
                path = documents / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"# {relative}\n", encoding="utf-8")
            tasks = documents / "features/FEAT-002/tasks.md"
            tasks.write_text("# Tasks\n\n## TASK-002-03 Build\n\n<!-- acceptance-owner: AC-TASK-002-03 -->\n\n**受け入れ基準:**\n\n- works\n", encoding="utf-8")
            workflowctl.atomic_write_json(documents / "features/FEAT-002/tasks.manifest.json", {
                "feature_id": "FEAT-002",
                "schema_version": 1,
                "tasks": [{
                    "acceptance_ids": ["AC-TASK-002-03"],
                    "dependencies": [],
                    "external_dependencies": [],
                    "id": "TASK-002-03",
                    "logical_area": "server",
                    "title": "Build",
                }],
            })
            project_adapter.generate_handoffs(root, check=False)
            ledger_path = root / "events.json"
            ledger = workflowctl.load_json(LEDGER)
            discovery_event = next(event for event in ledger["events"] if event["id"] == "EV-DISCOVERY")
            discovery_event["outcome"] = "not_required"
            discovery_event["assertion"] = "no unresolved technology claim"
            discovery_event["assertion_digest"] = "sha256:" + __import__("hashlib").sha256(discovery_event["assertion"].encode()).hexdigest()

            def write_stage(maximum_workflow_sequence: int) -> None:
                workflowctl.atomic_write_json(ledger_path, {
                    "events": [event for event in ledger["events"] if event["workflow_sequence"] <= maximum_workflow_sequence],
                    "schema_version": 2,
                })

            write_stage(5)
            for event_id in ("EV-DISCOVERY", "EV-PROVENANCE", "EV-IMPLEMENTABILITY", "EV-APPROVAL"):
                project_adapter.prepare_project_receipt(root, ledger_path, event_id)
                project_adapter.seal_project_receipt(root, ledger_path, event_id)
            report = project_adapter.status(root, ledger_path)
            self.assertEqual(report["state"]["implementation_ready_features"], ["FEAT-002"])
            self.assertEqual(report["finding_count"], 0)

            write_stage(6)
            project_adapter.prepare_project_receipt(root, ledger_path, "EV-PREFLIGHT")
            project_adapter.seal_project_receipt(root, ledger_path, "EV-PREFLIGHT")
            self.assertEqual(project_adapter.main(["check", str(root), "--event-ledger", str(ledger_path), "--gate", "implementation-start", "--subject-id", "TASK-002-03", "--output", str(root / "status.json")]), 0)

            implementation_path = root / "backend/usecase/create_generation.go"
            implementation_path.parent.mkdir(parents=True, exist_ok=True)
            implementation_path.write_text("package usecase\n", encoding="utf-8")
            evidence_path = root / "evidence/runs/EV-VERIFY.json"
            evidence_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(PROTOTYPE_ROOT / "fixtures/healthy/evidence/runs/EV-VERIFY.json", evidence_path)
            write_stage(9)
            for event_id in ("EV-VERIFY", "EV-CONFORMANCE"):
                project_adapter.prepare_project_receipt(root, ledger_path, event_id)
                project_adapter.seal_project_receipt(root, ledger_path, event_id)
            report = project_adapter.status(root, ledger_path)
            task = report["state"]["features"]["FEAT-002"]["tasks"]["TASK-002-03"]
            self.assertEqual(task["start_gate"], "ready")
            self.assertEqual(task["completion_gate"], "verified")
            self.assertEqual(report["state"]["implementation_completed_features"], ["FEAT-002"])
            self.assertEqual(project_adapter.main(["check", str(root), "--event-ledger", str(ledger_path), "--gate", "implementation-completion", "--subject-id", "TASK-002-03", "--output", str(root / "status.json")]), 0)

            ledger_map = {event["id"]: dict(event) for event in ledger["events"]}
            malicious_implementation = dict(ledger_map["EV-IMPLEMENT"])
            malicious_implementation["changed_paths"] = ["documents/discussion-views/FEAT-002/screen-design/index.html"]
            ledger_map["EV-IMPLEMENT"] = malicious_implementation
            with self.assertRaises(workflowctl.PrototypeError):
                project_adapter.project_scope(root, ledger_map, ledger_map["EV-VERIFY"])
            ledger_map = {event["id"]: dict(event) for event in ledger["events"]}
            malicious_verification = dict(ledger_map["EV-VERIFY"])
            malicious_verification["evidence"] = [{
                "digest": "sha256:" + "0" * 64,
                "path": "documents/discussion-views/FEAT-002/screen-design/index.html",
            }]
            ledger_map["EV-VERIFY"] = malicious_verification
            with self.assertRaises(workflowctl.PrototypeError):
                project_adapter.project_scope(root, ledger_map, malicious_verification)

            retry = dict(next(event for event in ledger["events"] if event["id"] == "EV-IMPLEMENT"))
            retry.update({"base_revision": "head-001", "current_revision": "head-002", "head_revision": "head-002", "id": "EV-IMPLEMENT-OLD-PREFLIGHT", "sequence": 2, "supersedes": "EV-IMPLEMENT", "workflow_sequence": 10})
            ledger["events"].append(retry)
            workflowctl.atomic_write_json(ledger_path, ledger)
            report = project_adapter.status(root, ledger_path)
            task = report["state"]["features"]["FEAT-002"]["tasks"]["TASK-002-03"]
            self.assertIn("WF-EVENT-LEDGER-MALFORMED", {item["code"] for item in report["findings"]})
            self.assertEqual(task["start_gate"], "blocked")
            self.assertEqual(task["completion_gate"], "blocked")

            design = next(event for event in ledger["events"] if event["id"] == "EV-DESIGN")
            design["outcome"] = "failed"
            design["assertion"] = "forged design result"
            design["assertion_digest"] = "sha256:" + __import__("hashlib").sha256(design["assertion"].encode()).hexdigest()
            workflowctl.atomic_write_json(ledger_path, ledger)
            report = project_adapter.status(root, ledger_path)
            self.assertEqual(report["state"]["implementation_ready_features"], [])
            self.assertNotEqual(report["state"]["features"]["FEAT-002"]["current_gate"], "implementation_completed")

    def test_production_receipt_lifecycle_artifacts_block_normal_completion(self) -> None:
        mutations = (
            "staging-json",
            "staging-lock",
            "unreferenced-final",
            "unknown-lock",
            "lock-nonempty",
            "lock-mode",
            "lock-symlink",
        )
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                temporary, root, ledger_path, _head, _checkpoint, _paths = self.production_dependent_attempt_fixture()
                event = next(
                    item
                    for item in workflowctl.load_json(ledger_path)["events"]
                    if item["id"] == "EV-VERIFY-B"
                )
                final = project_adapter.receipt_path(root, event)
                staging = project_adapter.receipt_path(root, event, staging=True)
                lock = final.with_suffix(final.suffix + ".lock")
                target = None
                try:
                    if mutation == "staging-json":
                        staging.parent.mkdir(parents=True, exist_ok=True)
                        staging.write_bytes(b"arbitrary staging bytes\n")
                    elif mutation == "staging-lock":
                        staging_lock = staging.with_suffix(staging.suffix + ".lock")
                        staging_lock.parent.mkdir(parents=True, exist_ok=True)
                        staging_lock.write_bytes(b"")
                    elif mutation == "unreferenced-final":
                        target = final.with_name("unreferenced.json")
                        target.write_bytes(final.read_bytes())
                    elif mutation == "unknown-lock":
                        target = final.with_name("unreferenced.json.lock")
                        target.write_bytes(b"")
                    elif mutation == "lock-nonempty":
                        lock.write_bytes(b"unexpected lock content\n")
                    elif mutation == "lock-mode":
                        lock.chmod(0o600)
                    else:
                        target = lock.with_name("final-lock-target")
                        target.write_bytes(b"")
                        lock.unlink()
                        lock.symlink_to(target)

                    report = project_adapter.status(root, ledger_path)
                    self.assertIn(
                        "WF-PROJECT-RECEIPT-LIFECYCLE-BLOCKED",
                        {item["code"] for item in report["findings"]},
                    )
                    self.assertEqual(
                        project_adapter.main([
                            "check",
                            str(root),
                            "--event-ledger",
                            str(ledger_path),
                            "--gate",
                            "implementation-completion",
                            "--subject-id",
                            "TASK-002-04",
                        ]),
                        1,
                    )
                finally:
                    if staging.exists() and staging.is_file():
                        staging.unlink()
                    staging_lock = staging.with_suffix(staging.suffix + ".lock")
                    if staging_lock.exists() or staging_lock.is_symlink():
                        staging_lock.unlink()
                    if lock.is_symlink():
                        lock.unlink()
                        lock.write_bytes(b"")
                    lock.chmod(0o644)
                    if target is not None and (target.exists() or target.is_symlink()):
                        target.unlink()
                    temporary.cleanup()

    def test_project_status_isolates_malformed_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / "events.json"
            ledger.write_text("{", encoding="utf-8")
            report = project_adapter.status(PROTOTYPE_ROOT.parents[2], ledger)
            self.assertIn("WF-EVENT-LEDGER-MALFORMED", {item["code"] for item in report["findings"]})
            self.assertEqual(report["state"]["implementation_ready_features"], [])
            approval = workflowctl.load_json(LEDGER)
            human_event = next(event for event in approval["events"] if event["type"] == "human-approval")
            del human_event["conversation_message_id"]
            workflowctl.atomic_write_json(ledger, approval)
            report = project_adapter.status(PROTOTYPE_ROOT.parents[2], ledger)
            self.assertIn("WF-EVENT-LEDGER-MALFORMED", {item["code"] for item in report["findings"]})
            self.assertEqual(report["state"]["implementation_ready_features"], [])
            typed = workflowctl.load_json(LEDGER)
            typed["events"][0]["subject_id"] = 123
            workflowctl.atomic_write_json(ledger, typed)
            report = project_adapter.status(PROTOTYPE_ROOT.parents[2], ledger)
            self.assertIn("WF-EVENT-LEDGER-MALFORMED", {item["code"] for item in report["findings"]})
            self.assertEqual(report["state"]["implementation_ready_features"], [])

    def test_project_task_manifest_rejects_cross_feature_local_dependency(self) -> None:
        base = {
            "acceptance_ids": ["AC-TASK-002-03"],
            "external_dependencies": [],
            "id": "TASK-002-03",
            "logical_area": "server",
            "title": "Build",
        }
        for dependency, expected in (
            ("TASK-001-01", "WF-PROJECT-TASK-DEPENDENCY-CROSS-FEATURE"),
            ("TASK-002-99", "WF-PROJECT-TASK-DEPENDENCY-MISSING"),
        ):
            findings = project_adapter.validate_task_graph("FEAT-002", [{**base, "dependencies": [dependency]}])
            self.assertIn(expected, {item["code"] for item in findings})
        findings = project_adapter.validate_task_graph("FEAT-002", [{**base, "acceptance_ids": ["AC-TASK-002-01"], "dependencies": []}])
        self.assertIn("WF-PROJECT-ACCEPTANCE-OWNER-MISMATCH", {item["code"] for item in findings})

    def test_healthy_full_pipeline_is_verified(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = workflowctl.run_fixture(PROTOTYPE_ROOT / "fixtures" / "healthy", Path(directory) / "run", seal=True, ledger_path=LEDGER)
            self.assertEqual(result["finding_count"], 0)
            task = result["state"]["tasks"]["TASK-002-03"]
            self.assertEqual(task, {"completion_gate": "verified", "conformance": "current", "implementation": "observed", "preflight": "current", "verification": "current"})

    def test_legacy_receipt_schema_cannot_authorize_a_gate(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        path = root / "receipts/feature-assurance-provenance/EV-PROVENANCE.json"
        receipt = workflowctl.load_json(path)
        receipt["schema_version"] = 2
        workflowctl.atomic_write_json(path, receipt)
        result = workflowctl.scan(root, LEDGER)
        self.assertEqual(result["state"]["feature_assurance"]["provenance"], "unknown")
        self.assertEqual(result["state"]["tasks"]["TASK-002-03"]["completion_gate"], "blocked")

    def test_upstream_event_content_change_invalidates_v3_downstream_receipts(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        ledger_path, ledger = self.ledger_copy(root)
        design = next(event for event in ledger["events"] if event["id"] == "EV-DESIGN")
        design["assertion"] = "changed design assertion"
        design["assertion_digest"] = "sha256:" + __import__("hashlib").sha256(design["assertion"].encode()).hexdigest()
        workflowctl.atomic_write_json(ledger_path, ledger)
        result = workflowctl.scan(root, ledger_path)
        self.assertEqual(result["state"]["feature_assurance"]["provenance"], "unknown")
        self.assertEqual(result["state"]["tasks"]["TASK-002-03"]["completion_gate"], "blocked")

        ledger = workflowctl.load_json(LEDGER)
        implementation = next(event for event in ledger["events"] if event["id"] == "EV-IMPLEMENT")
        implementation["head_revision"] = "head-forged"
        implementation["current_revision"] = "head-forged"
        workflowctl.atomic_write_json(ledger_path, ledger)
        result = workflowctl.scan(root, ledger_path)
        self.assertEqual(result["state"]["tasks"]["TASK-002-03"]["verification"], "unknown")
        self.assertEqual(result["state"]["tasks"]["TASK-002-03"]["completion_gate"], "blocked")

    def test_real_stage_order_reaches_preflight_before_implementation(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        shutil.rmtree(root / "receipts")
        full = workflowctl.load_json(LEDGER)
        ledger_path = root / "stage-ledger.json"
        receipt_events = {event["workflow_sequence"]: event for event in full["events"] if event["type"] in workflowctl.RECEIPT_TYPES}
        for sequence in range(1, 10):
            snapshot = {"schema_version": 2, "events": [event for event in full["events"] if event["workflow_sequence"] <= sequence]}
            workflowctl.atomic_write_json(ledger_path, snapshot)
            event = receipt_events.get(sequence)
            if event:
                self.assertFalse((root / workflowctl.receipt_relative(event)).exists())
                workflowctl.prepare_receipt(root, ledger_path, event["id"])
                workflowctl.seal_event_receipt(root, ledger_path, event["id"])
            result = workflowctl.scan(root, ledger_path)
            if sequence == 6:
                task = result["state"]["tasks"]["TASK-002-03"]
                self.assertEqual(task["implementation"], "absent")
                self.assertEqual(task["preflight"], "current")
                self.assertFalse(workflowctl.gate_failed(result, "implementation-start"))
            if sequence == 9:
                self.assertFalse(workflowctl.gate_failed(result, "implementation-completion"))

    def test_retry_keeps_old_receipts_and_selects_current_attempt(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        ledger_path, ledger = self.ledger_copy(root)
        preflight = dict(next(event for event in ledger["events"] if event["id"] == "EV-PREFLIGHT"))
        preflight.update({"id": "EV-PREFLIGHT-2", "sequence": 2, "supersedes": "EV-PREFLIGHT", "workflow_sequence": 10})
        implementation = dict(next(event for event in ledger["events"] if event["id"] == "EV-IMPLEMENT"))
        implementation.update({"base_revision": "head-001", "current_revision": "head-002", "head_revision": "head-002", "id": "EV-IMPLEMENT-2", "preflight_event_id": "EV-PREFLIGHT-2", "sequence": 2, "supersedes": "EV-IMPLEMENT", "workflow_sequence": 11})
        verification = dict(next(event for event in ledger["events"] if event["id"] == "EV-VERIFY"))
        verification.update({"evidence": [self.write_verification_evidence(root, "EV-VERIFY-2.json", "head-002", 0)], "id": "EV-VERIFY-2", "implementation_event_id": "EV-IMPLEMENT-2", "sequence": 2, "supersedes": "EV-VERIFY", "workflow_sequence": 12})
        conformance = dict(next(event for event in ledger["events"] if event["id"] == "EV-CONFORMANCE"))
        conformance.update({"id": "EV-CONFORMANCE-2", "implementation_event_id": "EV-IMPLEMENT-2", "sequence": 2, "supersedes": "EV-CONFORMANCE", "verification_event_id": "EV-VERIFY-2", "workflow_sequence": 13})
        ledger["events"].extend([preflight, implementation, verification, conformance])
        workflowctl.atomic_write_json(ledger_path, ledger)
        for event_id in ("EV-PREFLIGHT-2", "EV-VERIFY-2", "EV-CONFORMANCE-2"):
            workflowctl.prepare_receipt(root, ledger_path, event_id)
            workflowctl.seal_event_receipt(root, ledger_path, event_id)
        result = workflowctl.scan(root, ledger_path)
        self.assertEqual(result["state"]["tasks"]["TASK-002-03"]["completion_gate"], "verified")
        self.assertTrue((root / "receipts/verification/EV-VERIFY.json").exists())
        self.assertTrue((root / "receipts/verification/EV-VERIFY-2.json").exists())

    def test_rollback_attempt_blocks_old_verification(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        ledger_path, ledger = self.ledger_copy(root)
        preflight = dict(next(event for event in ledger["events"] if event["id"] == "EV-PREFLIGHT"))
        preflight.update({"id": "EV-PREFLIGHT-ROLLBACK", "sequence": 2, "supersedes": "EV-PREFLIGHT", "workflow_sequence": 10})
        implementation = dict(next(event for event in ledger["events"] if event["id"] == "EV-IMPLEMENT"))
        implementation.update({"base_revision": "head-001", "changed_paths": [], "current_revision": "base-001", "head_revision": "base-001", "id": "EV-ROLLBACK", "outcome": "rolled_back", "preflight_event_id": "EV-PREFLIGHT-ROLLBACK", "sequence": 2, "supersedes": "EV-IMPLEMENT", "workflow_sequence": 11})
        ledger["events"].extend([preflight, implementation])
        workflowctl.atomic_write_json(ledger_path, ledger)
        workflowctl.prepare_receipt(root, ledger_path, preflight["id"])
        workflowctl.seal_event_receipt(root, ledger_path, preflight["id"])
        result = workflowctl.scan(root, ledger_path)
        task = result["state"]["tasks"]["TASK-002-03"]
        self.assertEqual(task["implementation"], "rolled_back")
        self.assertEqual(task["completion_gate"], "blocked")

    def test_failed_verification_accepts_nonzero_command_and_routes_failure(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        ledger_path, ledger = self.ledger_copy(root)
        assertion = "recorded command failed"
        verification = dict(next(event for event in ledger["events"] if event["id"] == "EV-VERIFY"))
        verification.update({
            "assertion": assertion,
            "assertion_digest": "sha256:" + __import__("hashlib").sha256(assertion.encode()).hexdigest(),
            "evidence": [self.write_verification_evidence(root, "EV-VERIFY-FAILED.json", "head-001", 1)],
            "id": "EV-VERIFY-FAILED",
            "outcome": "failed",
            "sequence": 2,
            "supersedes": "EV-VERIFY",
            "workflow_sequence": 10,
        })
        ledger["events"].append(verification)
        workflowctl.atomic_write_json(ledger_path, ledger)
        workflowctl.prepare_receipt(root, ledger_path, verification["id"])
        workflowctl.seal_event_receipt(root, ledger_path, verification["id"])
        result = workflowctl.scan(root, ledger_path)
        self.assertEqual(result["state"]["tasks"]["TASK-002-03"]["verification"], "failed")

    def test_upstream_decision_change_invalidates_every_downstream_receipt(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        decision = root / "design" / "decisions" / "DEC-ARCH-001.md"
        decision.write_text(decision.read_text() + "\nChanged.\n", encoding="utf-8")
        result = workflowctl.scan(root, LEDGER)
        self.assertEqual(result["state"]["feature_assurance"]["implementability"], "stale")
        self.assertEqual(result["state"]["human_approval"], "stale")
        task = result["state"]["tasks"]["TASK-002-03"]
        self.assertEqual(task["preflight"], "stale")
        self.assertEqual(task["verification"], "stale")
        self.assertEqual(task["conformance"], "stale")

    def test_old_events_cannot_be_rebound_or_resealed_after_upstream_change(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        requirement = root / "requirements" / "specification.md"
        requirement.write_text(requirement.read_text() + "\nChanged after approval.\n", encoding="utf-8")
        ledger = workflowctl.load_event_ledger(LEDGER)
        for event in sorted((event for event in ledger.values() if event["type"] in workflowctl.RECEIPT_TYPES), key=lambda event: event["workflow_sequence"]):
            with self.assertRaises(workflowctl.PrototypeError):
                workflowctl.bind_receipt(root, LEDGER, event["id"])
            with self.assertRaises(workflowctl.PrototypeError):
                workflowctl.seal_event_receipt(root, LEDGER, event["id"])
        result = workflowctl.scan(root, LEDGER)
        self.assertEqual(result["state"]["feature_assurance"]["provenance"], "stale")
        self.assertEqual(result["state"]["human_approval"], "stale")
        self.assertEqual(result["state"]["tasks"]["TASK-002-03"]["completion_gate"], "blocked")

    def test_discovery_evidence_change_invalidates_discovery_and_design_chain(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        evidence = root / "technical-discovery" / "evidence.json"
        evidence.write_text(evidence.read_text() + "\n", encoding="utf-8")
        result = workflowctl.scan(root, LEDGER)
        self.assertEqual(result["state"]["technical_discovery"], "stale")
        self.assertEqual(result["state"]["feature_assurance"]["provenance"], "stale")

    def test_two_contracts_two_operations_have_no_cross_product_false_positive(self) -> None:
        result = workflowctl.scan(PROTOTYPE_ROOT / "fixtures" / "healthy", LEDGER)
        self.assertEqual(result["state"]["contract_coverage"], "verified")
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        path = root / "design" / "operations" / "deliver-generation.md"
        path.write_text(path.read_text().replace("[contract:TX-DELIVERY]\n", ""), encoding="utf-8")
        messages = [item["message"] for item in workflowctl.scan(root, LEDGER)["findings"] if item["code"] == "WF-CONTRACT-CONSUMER-MISSING"]
        self.assertEqual(messages, ["TX-DELIVERY: operation OP-DELIVER"])

    def test_untrusted_free_form_actor_cannot_authorize_receipt(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        with self.assertRaises(workflowctl.PrototypeError):
            workflowctl.prepare_receipt(root, LEDGER, "FORGED")

    def test_trusted_event_id_cannot_be_reused_to_turn_failure_into_pass(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        ledger_path = root / "failure-ledger.json"
        ledger = workflowctl.load_json(LEDGER)
        for event in ledger["events"]:
            if event["id"] == "EV-PROVENANCE":
                event["outcome"] = "changes_requested"
        workflowctl.atomic_write_json(ledger_path, ledger)
        (root / "receipts" / "feature-assurance-provenance" / "EV-PROVENANCE.json").unlink()
        workflowctl.prepare_receipt(root, ledger_path, "EV-PROVENANCE")
        staging = root / "receipts" / ".staging" / "EV-PROVENANCE.json"
        candidate = workflowctl.load_json(staging)
        candidate["result"] = "pass"
        workflowctl.atomic_write_json(staging, candidate)
        with self.assertRaises(workflowctl.PrototypeError):
            workflowctl.seal_event_receipt(root, ledger_path, "EV-PROVENANCE")

    def test_trusted_failure_is_routable_not_malformed(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        ledger_path = root / "failure-ledger.json"
        ledger = workflowctl.load_json(LEDGER)
        assertion = "requirements need changes"
        previous = next(event for event in ledger["events"] if event["id"] == "EV-PROVENANCE")
        retry = dict(previous)
        retry.update({
            "assertion": assertion,
            "assertion_digest": "sha256:" + __import__("hashlib").sha256(assertion.encode()).hexdigest(),
            "id": "EV-PROVENANCE-2",
            "outcome": "changes_requested",
            "sequence": 2,
            "supersedes": "EV-PROVENANCE",
            "workflow_sequence": 10,
        })
        ledger["events"].append(retry)
        workflowctl.atomic_write_json(ledger_path, ledger)
        workflowctl.prepare_receipt(root, ledger_path, "EV-PROVENANCE-2")
        workflowctl.seal_event_receipt(root, ledger_path, "EV-PROVENANCE-2")
        result = workflowctl.scan(root, ledger_path)
        self.assertEqual(result["state"]["feature_assurance"]["provenance"], "changes_requested")
        malformed_messages = [item["message"] for item in result["findings"] if item["code"] == "WF-RECEIPT-MALFORMED"]
        self.assertFalse(any("EV-PROVENANCE-2" in message for message in malformed_messages))
        self.assertTrue(workflowctl.gate_failed(result, "assurance"))

    def test_reviewer_identity_collision_is_blocking(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        ledger_path = root / "test-ledger.json"
        shutil.copyfile(LEDGER, ledger_path)
        ledger = workflowctl.load_json(ledger_path)
        previous = next(event for event in ledger["events"] if event["id"] == "EV-IMPLEMENTABILITY")
        retry = dict(previous)
        retry.update({"id": "EV-IMPLEMENTABILITY-2", "identity": "reviewer-provenance", "sequence": 2, "supersedes": "EV-IMPLEMENTABILITY", "workflow_sequence": 10})
        ledger["events"].append(retry)
        workflowctl.atomic_write_json(ledger_path, ledger)
        workflowctl.prepare_receipt(root, ledger_path, "EV-IMPLEMENTABILITY-2")
        workflowctl.seal_event_receipt(root, ledger_path, "EV-IMPLEMENTABILITY-2")
        result = workflowctl.scan(root, ledger_path)
        self.assertIn("WF-REVIEWER-NOT-INDEPENDENT", {item["code"] for item in result["findings"]})

    def test_feature_reviewer_must_differ_from_design_agent(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        ledger_path, ledger = self.ledger_copy(root)
        previous = next(event for event in ledger["events"] if event["id"] == "EV-PROVENANCE")
        retry = dict(previous)
        retry.update({"id": "EV-PROVENANCE-DESIGNER", "identity": "design-agent", "sequence": 2, "supersedes": "EV-PROVENANCE", "workflow_sequence": 10})
        ledger["events"].append(retry)
        workflowctl.atomic_write_json(ledger_path, ledger)
        workflowctl.prepare_receipt(root, ledger_path, retry["id"])
        workflowctl.seal_event_receipt(root, ledger_path, retry["id"])
        result = workflowctl.scan(root, ledger_path)
        self.assertIn("WF-REVIEWER-NOT-INDEPENDENT", {item["code"] for item in result["findings"]})

    def test_entity_contract_marker_is_local_to_one_entity_file(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        first = root / "design" / "entities" / "generation_request.md"
        second = root / "design" / "entities" / "delivery_record.md"
        first.write_text(first.read_text().replace("TX-T4-REQUEST-ONLY", "TX-DELIVERY"), encoding="utf-8")
        second.write_text(second.read_text().replace("TX-DELIVERY", "TX-T4-REQUEST-ONLY"), encoding="utf-8")
        messages = [item["message"] for item in workflowctl.scan(root, LEDGER)["findings"] if item["code"] == "WF-CONTRACT-CONSUMER-MISSING"]
        self.assertEqual(messages, ["TX-DELIVERY: entity delivery_record", "TX-T4-REQUEST-ONLY: entity generation_request"])

    def test_duplicate_contract_operation_entity_and_task_ids_are_rejected(self) -> None:
        mutations = {
            "contract": ("design/transactions.md", "\n[contract:TX-DELIVERY operations=OP-DELIVER]\n"),
            "operation": ("design/operations/duplicate.md", "[operation:OP-DELIVER]\n"),
            "entity": ("design/entities/duplicate.md", "[entity:delivery_record]\n"),
            "task": ("tasks/tasks.md", "\n[task:TASK-002-03]\n"),
        }
        for label, (relative, content) in mutations.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "healthy"
                shutil.copytree(PROTOTYPE_ROOT / "fixtures" / "healthy", root)
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text((path.read_text() if path.exists() else "") + content, encoding="utf-8")
                result = workflowctl.scan(root, LEDGER)
                self.assertTrue(result["state"]["contract_coverage"] == "unknown" or result["state"]["tasks"] == {})

    def test_missing_and_cyclic_task_dependencies_are_rejected(self) -> None:
        for content in (
            "[task:TASK-A dependencies=TASK-MISSING]\n",
            "[task:TASK-A dependencies=TASK-B]\n[task:TASK-B dependencies=TASK-A]\n",
        ):
            with self.subTest(content=content), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "healthy"
                shutil.copytree(PROTOTYPE_ROOT / "fixtures" / "healthy", root)
                (root / "tasks" / "tasks.md").write_text(content, encoding="utf-8")
                result = workflowctl.scan(root, LEDGER)
                self.assertEqual(result["state"]["tasks"], {})

    def test_malformed_entities_are_isolated(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        tasks = root / "tasks" / "tasks.md"
        ledger_path = root / "test-ledger.json"
        ledger = workflowctl.load_json(LEDGER)
        for event in ledger["events"]:
            if event["type"] == "implementation":
                event["changed_paths"] = ["../../escape"]
        workflowctl.atomic_write_json(ledger_path, ledger)
        result = workflowctl.scan(root, ledger_path)
        self.assertEqual(result["state"]["tasks"]["TASK-002-03"]["completion_gate"], "unknown")
        self.assertEqual(result["state"]["artifact_health"], "unknown")

    def test_malformed_generated_cache_does_not_stop_status(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        (root / "generated" / "contract-index.json").write_text('{"schema_version":', encoding="utf-8")
        result = workflowctl.scan(root, LEDGER)
        self.assertEqual(result["state"]["artifact_health"], "repairable")
        self.assertEqual(result["state"]["contract_coverage"], "verified")

    def test_doctor_rebuilds_repairable_caches_without_new_semantic_events(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        ledger_before = LEDGER.read_bytes()
        (root / "generated" / "contract-index.json").write_text('{"schema_version":', encoding="utf-8")
        (root / "tasks" / "implementation-handoff.json").write_text("{}", encoding="utf-8")
        report_path = root / "doctor-report.json"
        self.assertEqual(workflowctl.main(["doctor", str(root), "--event-ledger", str(LEDGER), "--output", str(report_path)]), 0)
        report = workflowctl.load_json(report_path)
        self.assertEqual(report["state"]["artifact_health"], "verified")
        self.assertEqual(report["finding_count"], 0)
        self.assertEqual(LEDGER.read_bytes(), ledger_before)

    def test_status_and_gate_exit_codes_are_separate(self) -> None:
        root = PROTOTYPE_ROOT / "fixtures" / "broken"
        with tempfile.TemporaryDirectory() as directory:
            ledger_args = ["--event-ledger", str(LEDGER)]
            self.assertEqual(workflowctl.main(["status", str(root), *ledger_args, "--output", str(Path(directory) / "status.json")]), 0)
            self.assertEqual(workflowctl.main(["check", str(root), *ledger_args, "--gate", "all", "--output", str(Path(directory) / "check.json")]), 1)

    def test_preflight_after_implementation_is_rejected(self) -> None:
        temporary, root = self.fixture_copy("healthy")
        self.addCleanup(temporary.cleanup)
        ledger_path, ledger = self.ledger_copy(root)
        preflight = next(event for event in ledger["events"] if event["id"] == "EV-PREFLIGHT")
        implementation = next(event for event in ledger["events"] if event["id"] == "EV-IMPLEMENT")
        preflight["workflow_sequence"], implementation["workflow_sequence"] = implementation["workflow_sequence"], preflight["workflow_sequence"]
        workflowctl.atomic_write_json(ledger_path, ledger)
        result = workflowctl.scan(root, ledger_path)
        codes = {item["code"] for item in result["findings"]}
        self.assertIn("WF-EVENT-LEDGER-MALFORMED", codes)
        self.assertTrue(workflowctl.gate_failed(result, "implementation-start"))

    def test_full_pipeline_is_byte_reproducible(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            first, second = Path(directory) / "first", Path(directory) / "second"
            workflowctl.run_fixture(PROTOTYPE_ROOT / "fixtures" / "healthy", first, seal=True, ledger_path=LEDGER)
            workflowctl.run_fixture(PROTOTYPE_ROOT / "fixtures" / "healthy", second, seal=True, ledger_path=LEDGER)
            self.assertEqual(workflowctl.tree_digest(first), workflowctl.tree_digest(second))

    def test_concurrent_writers_share_permanent_lock_inode(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            command = [sys.executable, str(PROTOTYPE_ROOT / "workflowctl.py"), "status", str(PROTOTYPE_ROOT / "fixtures" / "healthy"), "--event-ledger", str(LEDGER), "--output", str(output)]
            processes = [subprocess.Popen(command) for _ in range(6)]
            self.assertTrue(all(process.wait() == 0 for process in processes))
            json.loads(output.read_text(encoding="utf-8"))
            self.assertTrue(output.with_suffix(".json.lock").exists())

    def test_capture_command_is_exclusive_and_has_stable_projection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            first, second = Path(directory) / "one.json", Path(directory) / "two.json"
            base = [sys.executable, str(PROTOTYPE_ROOT / "capture_command.py"), "--root", str(PROTOTYPE_ROOT), "--input", str(PROTOTYPE_ROOT / "trusted/ledger.json")]
            command = ["--", sys.executable, "-c", "print('stable')"]
            self.assertEqual(subprocess.run([*base, "--output", str(first), *command], cwd=PROTOTYPE_ROOT).returncode, 0)
            self.assertEqual(subprocess.run([*base, "--output", str(second), *command], cwd=PROTOTYPE_ROOT).returncode, 0)
            first_value, second_value = json.loads(first.read_text()), json.loads(second.read_text())
            self.assertEqual(first_value["comparison_projection_sha256"], second_value["comparison_projection_sha256"])
            self.assertIn("ended_at", first_value)
            self.assertIn("execution_identity", first_value["environment"])
            self.assertIsInstance(first_value["environment"]["git_dirty"], bool)
            self.assertIsInstance(first_value["environment"]["git_untracked"], bool)
            self.assertTrue(first_value["environment"]["git_status_sha256"].startswith("sha256:"))
            self.assertTrue(first_value["environment"]["tool_version"].startswith("Python "))
            self.assertEqual(subprocess.run([*base, "--output", str(first), *command], cwd=PROTOTYPE_ROOT).returncode, 2)

    def test_raw_input_digest_binds_to_checkpoint_git_tree(self) -> None:
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as evidence_directory:
            root = Path(directory)
            tracked = root / "tracked.txt"
            tracked.write_text("checkpoint bytes\n", encoding="utf-8")
            git = lambda *args: subprocess.run(
                ["git", *args], cwd=root, check=True, capture_output=True, text=True,
            )
            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Raw Input Test")
            git("add", ".")
            git("commit", "-qm", "checkpoint")
            checkpoint = git("rev-parse", "HEAD").stdout.strip()
            raw_path = Path(evidence_directory) / "checkpoint.json"
            capture = subprocess.run(
                [
                    sys.executable,
                    str(PROTOTYPE_ROOT / "capture_command.py"),
                    "--root", str(root),
                    "--input", str(tracked),
                    "--output", str(raw_path),
                    "--profile", "verification",
                    "--", sys.executable, "-c", "pass",
                ],
                cwd=PROTOTYPE_ROOT,
                check=False,
                capture_output=True,
                text=True,
                env={**os.environ, "CODEX_SESSION_ID": "SESSION-RAW-TREE"},
            )
            self.assertEqual(capture.returncode, 0, capture.stderr)
            raw = workflowctl.load_json(raw_path)
            evidence = {
                "evidence": [{"path": raw_path.resolve().as_posix(), "digest": project_adapter.digest(raw_path)}],
                "outcome": "pass",
                "tool_version": raw["environment"]["tool_version"],
            }
            tracked.write_text("current bytes\n", encoding="utf-8")
            git("add", "tracked.txt")
            git("commit", "-qm", "advance current")
            current = git("rev-parse", "HEAD").stdout.strip()
            project_adapter._validate_session_v2_raw(
                root,
                "SESSION-RAW-TREE",
                None,
                evidence,
                expected_revision=checkpoint,
            )
            with self.assertRaises(project_adapter.SessionGateNotSatisfied):
                project_adapter._validate_session_v2_raw(
                    root,
                    "SESSION-RAW-TREE",
                    None,
                    evidence,
                    expected_revision=current,
                )

    def test_revision_tree_input_key_and_object_type_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regular = root / "regular.txt"
            regular.write_text("regular\n", encoding="utf-8")
            tree = root / "tree"
            tree.mkdir()
            (tree / "nested.txt").write_text("nested\n", encoding="utf-8")
            symlink = root / "symlink.txt"
            symlink.symlink_to(regular.name)
            git = lambda *args: subprocess.run(
                ["git", *args], cwd=root, check=True, capture_output=True, text=True,
            )
            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Revision Tree Test")
            git("add", ".")
            git("commit", "-qm", "tree fixture")
            first = git("rev-parse", "HEAD").stdout.strip()
            git("update-index", "--add", "--cacheinfo", f"160000,{first},submodule")
            git("commit", "-qm", "submodule entry")
            revision = git("rev-parse", "HEAD").stdout.strip()
            digest = workflowctl.git_blob_digest(root, revision, "regular.txt")
            self.assertEqual(
                workflowctl.validate_raw_input_digests(
                    root, {"input_digests": {"regular.txt": digest}}, revision,
                ),
                {"regular.txt": digest},
            )
            invalid_keys = [
                "/absolute.txt",
                "../escape.txt",
                "nul\x00.txt",
                "./regular.txt",
                "tree//nested.txt",
            ]
            for relative in invalid_keys:
                with self.subTest(key=repr(relative)), self.assertRaises(workflowctl.PrototypeError):
                    workflowctl.validate_raw_input_digests(
                        root, {"input_digests": {relative: digest}}, revision,
                    )
            for relative in ("symlink.txt", "submodule", "tree", "missing.txt"):
                with self.subTest(tree_type=relative), self.assertRaises(workflowctl.PrototypeError):
                    workflowctl.git_blob_digest(root, revision, relative)
            duplicate = root / "duplicate.json"
            duplicate.write_text(
                '{"input_digests":{"regular.txt":"' + digest + '","regular.txt":"' + digest + '"}}\n',
                encoding="utf-8",
            )
            with self.assertRaises(workflowctl.PrototypeError):
                workflowctl.load_json(duplicate)

    def test_capture_input_rejection_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as evidence_directory:
            root = Path(directory)
            tracked = root / "tracked.txt"
            tracked.write_text("tracked\n", encoding="utf-8")
            git = lambda *args: subprocess.run(
                ["git", *args], cwd=root, check=True, capture_output=True, text=True,
            )
            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Capture Matrix Test")
            git("add", ".")
            git("commit", "-qm", "capture fixture")
            outside = Path(evidence_directory) / "outside.txt"
            outside.write_text("outside\n", encoding="utf-8")
            linked = root / "linked.txt"
            linked.symlink_to(tracked.name)
            cases = {
                "duplicate": ["--input", str(tracked), "--input", "tracked.txt"],
                "outside": ["--input", str(outside)],
                "symlink": ["--input", str(linked)],
            }
            for name, input_args in cases.items():
                with self.subTest(name=name):
                    capture = subprocess.run(
                        [
                            sys.executable, str(PROTOTYPE_ROOT / "capture_command.py"),
                            "--root", str(root), *input_args,
                            "--output", str(Path(evidence_directory) / f"{name}.json"),
                            "--", sys.executable, "-c", "pass",
                        ],
                        cwd=PROTOTYPE_ROOT,
                        check=False,
                        capture_output=True,
                        text=True,
                        env={**os.environ, "CODEX_SESSION_ID": "SESSION-CAPTURE-MATRIX"},
                    )
                    self.assertEqual(capture.returncode, 2, capture.stderr)
            tracked.write_text("dirty\n", encoding="utf-8")
            dirty = subprocess.run(
                [
                    sys.executable, str(PROTOTYPE_ROOT / "capture_command.py"),
                    "--root", str(root), "--input", str(tracked),
                    "--output", str(Path(evidence_directory) / "dirty.json"),
                    "--", sys.executable, "-c", "pass",
                ],
                cwd=PROTOTYPE_ROOT,
                check=False,
                capture_output=True,
                text=True,
                env={**os.environ, "CODEX_SESSION_ID": "SESSION-CAPTURE-MATRIX"},
            )
            self.assertEqual(dirty.returncode, 2, dirty.stderr)

    def test_current_and_post_head_raw_revision_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as evidence_directory:
            root = Path(directory)
            tracked = root / "product.txt"
            tracked.write_text("checkpoint\n", encoding="utf-8")
            git = lambda *args: subprocess.run(
                ["git", *args], cwd=root, check=True, capture_output=True, text=True,
            )
            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Current Raw Test")
            git("add", ".")
            git("commit", "-qm", "checkpoint")
            checkpoint = git("rev-parse", "HEAD").stdout.strip()

            def capture(name: str, *, event_id: str | None = None) -> tuple[Path, dict[str, object]]:
                path = Path(evidence_directory) / f"{name}.json"
                binding = [] if event_id is None else [
                    "--implementation-event-id", event_id,
                    "--revision", git("rev-parse", "HEAD").stdout.strip(),
                ]
                completed = subprocess.run(
                    [
                        sys.executable, str(PROTOTYPE_ROOT / "capture_command.py"),
                        "--root", str(root), "--input", str(tracked),
                        "--output", str(path), *binding,
                        "--", sys.executable, "-c", "pass",
                    ],
                    cwd=PROTOTYPE_ROOT,
                    check=False,
                    capture_output=True,
                    text=True,
                    env={**os.environ, "CODEX_SESSION_ID": "SESSION-CURRENT-RAW"},
                )
                self.assertEqual(completed.returncode, 0, completed.stderr)
                return path, workflowctl.load_json(path)

            checkpoint_path, checkpoint_raw = capture("checkpoint")
            tracked.write_text("product head\n", encoding="utf-8")
            git("add", "product.txt")
            git("commit", "-qm", "product head")
            product_head = git("rev-parse", "HEAD").stdout.strip()
            head_path, head_raw = capture("product-head")
            workflow = root / "documents/tools/workflowctl/README.md"
            workflow.parent.mkdir(parents=True)
            workflow.write_text("workflow\n", encoding="utf-8")
            git("add", "documents/tools/workflowctl/README.md")
            git("commit", "-qm", "workflow follow-up")
            current = git("rev-parse", "HEAD").stdout.strip()
            current_path, current_raw = capture("current", event_id="IMPLEMENT-CURRENT")

            def event(path: Path, raw: dict[str, object]) -> dict[str, object]:
                environment = raw["environment"]
                assert isinstance(environment, dict)
                return {
                    "evidence": [{"path": path.resolve().as_posix(), "digest": project_adapter.digest(path)}],
                    "outcome": "pass",
                    "tool_version": environment["tool_version"],
                }

            expected_binding = {
                "implementation_event_id": "IMPLEMENT-CURRENT",
                "profile": "verification",
                "revision": current,
            }
            project_adapter._validate_session_v2_raw(
                root, "SESSION-CURRENT-RAW", None, event(current_path, current_raw),
                expected_revision=current, expected_binding=expected_binding,
            )
            for name, path, raw in (
                ("checkpoint", checkpoint_path, checkpoint_raw),
                ("product-head", head_path, head_raw),
            ):
                with self.subTest(stale=name), self.assertRaises(project_adapter.SessionGateNotSatisfied):
                    project_adapter._validate_session_v2_raw(
                        root, "SESSION-CURRENT-RAW", None, event(path, raw),
                        expected_revision=current, expected_binding=expected_binding,
                    )
            self.assertNotEqual(checkpoint, product_head)
            self.assertNotEqual(product_head, current)

    def test_receipt_revision_policy_separates_checkpoint_and_current_retry(self) -> None:
        temporary, root, ledger_path, _head, checkpoint, _changed_paths = self.production_dependent_attempt_fixture()
        self.addCleanup(temporary.cleanup)
        ledger = workflowctl.load_event_ledger(ledger_path)
        checkpoint_event = ledger["EV-CHECKPOINT-VERIFY"]
        checkpoint_receipt = workflowctl.load_json(project_adapter.receipt_path(root, checkpoint_event))

        workflow_path = root / "documents/tools/workflowctl/README.md"
        workflow_path.parent.mkdir(parents=True, exist_ok=True)
        workflow_path.write_text("workflow-only follow-up\n", encoding="utf-8")
        subprocess.run(["git", "add", str(workflow_path.relative_to(root))], cwd=root, check=True)
        subprocess.run(
            ["git", "commit", "--only", "-qm", "workflow-only follow-up", "--", str(workflow_path.relative_to(root))],
            cwd=root,
            check=True,
        )
        current = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True,
        ).stdout.strip()

        # A checkpoint receipt remains bound to its observed checkpoint even
        # after the repository advances with an allowed workflow-only commit.
        workflowctl._validate_receipt_shape(root, checkpoint_receipt, ledger, "checkpoint-verification")

        implementation = ledger["EV-IMPLEMENT-B"]
        implementation["current_revision"] = current
        verification = ledger["EV-VERIFY-B"]
        raw_directory = tempfile.TemporaryDirectory()
        self.addCleanup(raw_directory.cleanup)
        raw_path = Path(raw_directory.name) / "verification-retry.json"
        capture = subprocess.run(
            [
                sys.executable,
                str(PROTOTYPE_ROOT / "capture_command.py"),
                "--root", str(root),
                "--output", str(raw_path),
                "--profile", "verification",
                "--implementation-event-id", implementation["id"],
                "--revision", current,
                "--", sys.executable, "-c", "pass",
            ],
            cwd=PROTOTYPE_ROOT,
            check=False,
            capture_output=True,
            text=True,
            env={**os.environ, "CODEX_SESSION_ID": "SESSION-001"},
        )
        self.assertEqual(capture.returncode, 0, capture.stderr)
        raw = workflowctl.load_json(raw_path)
        retry = dict(verification)
        retry.update({
            "assertion": "current retry verification passed",
            "assertion_digest": "",
            "evidence": [{"digest": project_adapter.digest(raw_path), "path": raw_path.resolve().as_posix()}],
            "id": "EV-VERIFY-B-CURRENT",
            "identity": "verification-agent-b-current",
            "sequence": 2,
            "supersedes": verification["id"],
            "tool_version": raw["environment"]["tool_version"],
            "workflow_sequence": 14,
        })
        retry["assertion_digest"] = "sha256:" + hashlib.sha256(retry["assertion"].encode()).hexdigest()
        ledger[retry["id"]] = retry
        receipt = dict(workflowctl.load_json(project_adapter.receipt_path(root, verification)))
        receipt.update({
            "assertion": retry["assertion"],
            "event_digest": workflowctl.event_digest(retry),
            "event_id": retry["id"],
            "evidence": retry["evidence"],
            "upstream_events": workflowctl.upstream_event_digests(retry, ledger),
        })
        # The verification retry is evaluated against effective current HEAD,
        # while the checkpoint above continues to use its fixed revision.
        workflowctl._validate_receipt_shape(root, receipt, ledger, "verification")

    def test_session_raw_semantic_stale_is_revision_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as evidence_directory:
            root = Path(directory)
            tracked = root / "product.txt"
            tracked.write_text("checkpoint\n", encoding="utf-8")

            def git(*args: str) -> str:
                return subprocess.run(
                    ["git", *args], cwd=root, check=True, capture_output=True, text=True,
                ).stdout.strip()

            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Semantic Stale Test")
            git("add", ".")
            git("commit", "-qm", "checkpoint")
            base = git("rev-parse", "HEAD")
            tracked.write_text("implementation\n", encoding="utf-8")
            git("add", "product.txt")
            git("commit", "-qm", "implementation")
            head = git("rev-parse", "HEAD")
            raw_path = Path(evidence_directory) / "recorded.json"
            captured = subprocess.run(
                [
                    sys.executable, str(PROTOTYPE_ROOT / "capture_command.py"),
                    "--root", str(root), "--output", str(raw_path),
                    "--profile", "verification", "--implementation-event-id", "IMPLEMENT",
                    "--revision", head, "--", sys.executable, "-c", "pass",
                ],
                cwd=PROTOTYPE_ROOT,
                check=False,
                capture_output=True,
                text=True,
                env={**os.environ, "CODEX_SESSION_ID": "SESSION-STALE"},
            )
            self.assertEqual(captured.returncode, 0, captured.stderr)
            workflow = root / "documents/tools/workflowctl/README.md"
            workflow.parent.mkdir(parents=True)
            workflow.write_text("workflow\n", encoding="utf-8")
            git("add", "documents/tools/workflowctl/README.md")
            git("commit", "-qm", "workflow follow-up")
            current = git("rev-parse", "HEAD")
            implementation = {
                "id": "IMPLEMENT",
                "base_revision": base,
                "head_revision": head,
                "current_revision": head,
            }
            base_event = {
                "evidence": [{"path": raw_path.resolve().as_posix(), "digest": project_adapter.digest(raw_path)}],
                "outcome": "pass",
                "tool_version": workflowctl.load_json(raw_path)["environment"]["tool_version"],
            }
            with self.assertRaises(project_adapter.SessionVerificationStale):
                project_adapter._validate_session_v2_raw(
                    root,
                    "SESSION-STALE",
                    implementation,
                    base_event,
                    expected_revision=current,
                    expected_binding={
                        "implementation_event_id": "IMPLEMENT",
                        "profile": "verification",
                        "revision": current,
                    },
                )
            expected_binding = {
                "implementation_event_id": "IMPLEMENT",
                "profile": "verification",
                "revision": current,
            }
            mutations = {
                "repository": lambda value: (
                    value.update({"repository": "/outside"}),
                    value["environment"].update({"repository": "/outside"}),
                ),
                "session": lambda value: (
                    value.update({"session_id": "OTHER-SESSION"}),
                    value["environment"].update({"session_id": "OTHER-SESSION"}),
                ),
                "cwd": lambda value: (
                    value.update({"cwd": "/outside"}),
                    value["environment"].update({"cwd": "/outside"}),
                ),
                "profile": lambda value: value["binding"].update({"profile": "checkpoint-verification"}),
                "event": lambda value: value["binding"].update({"implementation_event_id": "OTHER"}),
            }
            original_raw = workflowctl.load_json(raw_path)
            for name, mutate in mutations.items():
                with self.subTest(name=name):
                    variant_path = Path(evidence_directory) / f"{name}.json"
                    variant = json.loads(json.dumps(original_raw))
                    mutate(variant)
                    workflowctl.atomic_write_json(variant_path, variant)
                    event = {
                        "evidence": [{
                            "path": variant_path.resolve().as_posix(),
                            "digest": project_adapter.digest(variant_path),
                        }],
                        "outcome": "pass",
                        "tool_version": variant["environment"]["tool_version"],
                    }
                    with self.assertRaises(project_adapter.SessionGateNotSatisfied) as raised:
                        project_adapter._validate_session_v2_raw(
                            root,
                            "SESSION-STALE",
                            implementation,
                            event,
                            expected_revision=current,
                            expected_binding=expected_binding,
                        )
                    self.assertNotIsInstance(raised.exception, project_adapter.SessionVerificationStale)

            digest_event = dict(base_event)
            digest_event["evidence"] = [{
                "path": raw_path.resolve().as_posix(),
                "digest": "sha256:" + "0" * 64,
            }]
            with self.assertRaises(project_adapter.SessionGateNotSatisfied) as raised:
                project_adapter._validate_session_v2_raw(
                    root,
                    "SESSION-STALE",
                    implementation,
                    digest_event,
                    expected_revision=current,
                    expected_binding=expected_binding,
                )
            self.assertNotIsInstance(raised.exception, project_adapter.SessionVerificationStale)

    def test_checkpoint_revision_tree_oracle_is_shared_by_session_and_host_receipt(self) -> None:
        temporary, root, _ledger_path, returned_event, raw_path, checkpoint, _canonical, _handoff = self.production_checkpoint_fixture()
        self.addCleanup(temporary.cleanup)
        ledger_path = Path(temporary.name) / "host-events.json"
        ledger = workflowctl.load_event_ledger(ledger_path)
        checkpoint_event = ledger[returned_event["id"]]
        receipt = workflowctl.load_json(project_adapter.receipt_path(root, checkpoint_event))
        relative = "documents/requirements/requirements.md"
        checkpoint_digest = workflowctl.git_blob_digest(root, checkpoint, relative)
        target = root / relative
        target.write_text("# current worktree differs from checkpoint\n", encoding="utf-8")
        subprocess.run(
            ["git", "commit", "-qm", "advance product bytes", "--only", relative],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
        current_digest = project_adapter.digest(target)
        self.assertNotEqual(checkpoint_digest, current_digest)
        original_raw = workflowctl.load_json(raw_path)

        def projected(raw: dict[str, object]) -> None:
            projection = {
                key: value for key, value in raw.items()
                if key not in {"duration_ms", "ended_at", "started_at", "comparison_excludes", "comparison_projection_sha256"}
            }
            environment = projection["environment"]
            assert isinstance(environment, dict)
            projection["environment"] = {key: value for key, value in environment.items() if key != "cwd"}
            raw["comparison_projection_sha256"] = "sha256:" + hashlib.sha256(
                json.dumps(projection, ensure_ascii=False, sort_keys=True).encode()
            ).hexdigest()

        expected_binding = original_raw["binding"]
        assert isinstance(expected_binding, dict)

        def references(path: Path, raw: dict[str, object], *, outer_valid: bool = True) -> tuple[dict[str, object], dict[str, object], dict[str, dict[str, object]]]:
            event = json.loads(json.dumps(checkpoint_event))
            entry_digest = project_adapter.digest(path) if outer_valid else "sha256:" + "0" * 64
            event["evidence"] = [{"path": path.resolve().as_posix(), "digest": entry_digest}]
            receipt_value = json.loads(json.dumps(receipt))
            receipt_value["evidence"] = event["evidence"]
            variant_ledger = dict(ledger)
            variant_ledger[event["id"]] = event
            receipt_value["event_digest"] = workflowctl.event_digest(event)
            receipt_value["upstream_events"] = workflowctl.upstream_event_digests(event, variant_ledger)
            session_event = {
                "evidence": event["evidence"],
                "outcome": "pass",
                "tool_version": raw["environment"]["tool_version"],
            }
            return session_event, receipt_value, variant_ledger

        valid_raw = json.loads(json.dumps(original_raw))
        valid_raw["input_digests"] = {relative: checkpoint_digest}
        projected(valid_raw)
        valid_path = raw_path.with_name("checkpoint-tree-valid.json")
        valid_path.write_text(json.dumps(valid_raw, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        valid_path.chmod(0o600)
        session_event, receipt_value, variant_ledger = references(valid_path, valid_raw)
        project_adapter._validate_session_v2_raw(
            root,
            "SESSION-001",
            None,
            session_event,
            expected_revision=checkpoint,
            expected_binding=expected_binding,
            allow_receipt_files=True,
        )
        workflowctl._validate_receipt_shape(root, receipt_value, variant_ledger, "checkpoint-verification")

        variants = {
            "tree": ({}, True),
            "tree-plus-projection": ({"comparison_projection_sha256": "sha256:" + "0" * 64}, True),
            "tree-plus-binding": ({"binding": {**expected_binding, "subject_id": "TASK-OTHER"}}, True),
            "tree-plus-outer": ({}, False),
        }
        for name, (updates, outer_valid) in variants.items():
            with self.subTest(name=name):
                raw = json.loads(json.dumps(original_raw))
                raw["input_digests"] = {relative: current_digest}
                raw.update(updates)
                if "comparison_projection_sha256" not in updates:
                    projected(raw)
                path = raw_path.with_name(f"checkpoint-tree-{name}.json")
                path.write_text(json.dumps(raw, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
                path.chmod(0o600)
                session_event, receipt_value, variant_ledger = references(path, raw, outer_valid=outer_valid)
                with self.assertRaises((project_adapter.SessionGateNotSatisfied, workflowctl.PrototypeError)):
                    project_adapter._validate_session_v2_raw(
                        root,
                        "SESSION-001",
                        None,
                        session_event,
                        expected_revision=checkpoint,
                        expected_binding=expected_binding,
                        allow_receipt_files=True,
                    )
                with self.assertRaises(workflowctl.PrototypeError):
                    workflowctl._validate_receipt_shape(
                        root, receipt_value, variant_ledger, "checkpoint-verification",
                    )

    def test_duplicate_json_key_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            path.write_text('{"schema_version": 1, "schema_version": 2}', encoding="utf-8")
            with self.assertRaises(workflowctl.PrototypeError):
                workflowctl.load_json(path)


if __name__ == "__main__":
    unittest.main()
