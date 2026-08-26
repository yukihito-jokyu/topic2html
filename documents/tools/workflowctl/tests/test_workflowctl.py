from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PROTOTYPE_ROOT = Path(__file__).resolve().parents[1]
LEDGER = PROTOTYPE_ROOT / "trusted" / "ledger.json"
SPEC = importlib.util.spec_from_file_location("workflowctl", PROTOTYPE_ROOT / "workflowctl.py")
assert SPEC is not None and SPEC.loader is not None
workflowctl = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(workflowctl)
sys.modules["workflowctl"] = workflowctl
PROJECT_SPEC = importlib.util.spec_from_file_location("project_adapter", PROTOTYPE_ROOT / "project_adapter.py")
assert PROJECT_SPEC is not None and PROJECT_SPEC.loader is not None
project_adapter = importlib.util.module_from_spec(PROJECT_SPEC)
PROJECT_SPEC.loader.exec_module(project_adapter)


class WorkflowPrototypeTest(unittest.TestCase):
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
        self.assertEqual(set(result["state"]["features"]), {"FEAT-001"})
        self.assertEqual(result["state"]["implementation_ready_features"], [])
        self.assertTrue(all(feature["current_gate"] == "blocked_missing_current_receipts" for feature in result["state"]["features"].values()))
        self.assertEqual(project_adapter.generate_handoffs(repository_root, check=True), 0)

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
            base = [sys.executable, str(PROTOTYPE_ROOT / "capture_command.py"), "--root", str(PROTOTYPE_ROOT), "--input", str(PROTOTYPE_ROOT / "workflowctl.py")]
            command = ["--", sys.executable, "-c", "print('stable')"]
            self.assertEqual(subprocess.run([*base, "--output", str(first), *command], cwd=PROTOTYPE_ROOT).returncode, 0)
            self.assertEqual(subprocess.run([*base, "--output", str(second), *command], cwd=PROTOTYPE_ROOT).returncode, 0)
            first_value, second_value = json.loads(first.read_text()), json.loads(second.read_text())
            self.assertEqual(first_value["comparison_projection_sha256"], second_value["comparison_projection_sha256"])
            self.assertEqual(subprocess.run([*base, "--output", str(first), *command], cwd=PROTOTYPE_ROOT).returncode, 2)

    def test_duplicate_json_key_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            path.write_text('{"schema_version": 1, "schema_version": 2}', encoding="utf-8")
            with self.assertRaises(workflowctl.PrototypeError):
                workflowctl.load_json(path)


if __name__ == "__main__":
    unittest.main()
