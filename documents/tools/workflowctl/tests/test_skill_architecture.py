from __future__ import annotations

import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path


CHECKER_PATH = Path(__file__).resolve().parents[2] / "check_skill_architecture.py"
SPEC = importlib.util.spec_from_file_location("check_skill_architecture", CHECKER_PATH)
assert SPEC is not None and SPEC.loader is not None
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)


def write_eval(
    workspace: Path,
    iteration: str,
    eval_number: int,
    total: int = 1,
    eval_name: str = "sample",
    run_id: str = "run-1",
) -> None:
    eval_dir = workspace / iteration / f"eval-{eval_number}-{eval_name}"
    run = eval_dir / "with_skill" / run_id
    run.joinpath("outputs").mkdir(parents=True)
    (run / "outputs/response.md").write_text("response\n", encoding="utf-8")
    (eval_dir / "eval_metadata.json").write_text(
        json.dumps(
            {
                "eval_id": eval_number,
                "eval_name": eval_name,
                "assertions": [f"assertion-{index}" for index in range(total)],
                "expected_runs": [run_id],
            }
        ),
        encoding="utf-8",
    )
    grading = {
        "expectations": [
            {"text": f"assertion-{index}", "passed": True}
            for index in range(total)
        ],
        "summary": {
            "passed": total,
            "failed": 0,
            "total": total,
            "pass_rate": 1.0,
        },
    }
    (run / "grading.json").write_text(json.dumps(grading), encoding="utf-8")


def write_summary(workspace: Path, iterations: list[tuple[str, int]]) -> None:
    for iteration_name, _ in iterations:
        iteration_dir = workspace / iteration_name
        if not iteration_dir.is_dir():
            continue
        evaluations = []
        for eval_dir in sorted(iteration_dir.glob("eval-*")):
            match = checker.EVAL_PATTERN.fullmatch(eval_dir.name)
            if match is not None:
                evaluations.append(
                    {"eval_id": int(match.group(1)), "eval_name": match.group(2)}
                )
        (iteration_dir / "eval_inventory.json").write_text(
            json.dumps({"schema_version": 1, "evaluations": evaluations}),
            encoding="utf-8",
        )
    (workspace / "summary.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "iterations": [
                    {
                        "iteration": name,
                        "configurations": {
                            "with_skill": {
                                "mean_pass_rate": 1.0,
                                "run_count": run_count,
                            }
                        },
                        "comparison": None,
                    }
                    for name, run_count in iterations
                ],
            }
        ),
        encoding="utf-8",
    )


class ExecutedEvalCheckTest(unittest.TestCase):
    def test_selects_numeric_latest_iteration_and_checks_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-2", 1)
            write_eval(workspace, "iteration-10", 1, total=2)
            write_summary(workspace, [("iteration-2", 1), ("iteration-10", 1)])

            self.assertEqual(checker.check_executed_eval(workspace), [])

    def test_latest_invalid_eval_does_not_fall_back_to_old_iteration(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-2", 1)
            write_eval(workspace, "iteration-3", 1)
            (workspace / "iteration-3/eval-1-sample/with_skill/run-1/outputs/response.md").unlink()
            write_summary(workspace, [("iteration-2", 1), ("iteration-3", 1)])

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("iteration-3" in finding for finding in findings))

    def test_missing_latest_eval_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            (workspace / "iteration-4").mkdir()

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("no eval directory" in finding for finding in findings))

    def test_invalid_latest_iteration_does_not_fall_back_to_old_iteration(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-2", 1)
            (workspace / "iteration-3").write_text("not a directory", encoding="utf-8")

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("iteration-3" in finding for finding in findings))

    def test_leading_zero_eval_id_is_rejected_even_with_complete_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            eval_dir = workspace / "iteration-4/eval-1-sample"
            eval_dir.rename(workspace / "iteration-4/eval-01-sample")
            write_summary(workspace, [("iteration-4", 1)])

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("eval ID must be canonical" in finding for finding in findings))

    def test_leading_zero_iteration_id_is_rejected_alongside_valid_iteration(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-3", 1)
            shutil.copytree(workspace / "iteration-3", workspace / "iteration-03")

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("iteration ID must be canonical" in finding for finding in findings))

    def test_canonical_iteration_ten_is_selected_after_iteration_nine(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-9", 1)
            write_eval(workspace, "iteration-10", 1)
            write_summary(workspace, [("iteration-9", 1), ("iteration-10", 1)])

            self.assertEqual(checker.check_executed_eval(workspace), [])

    def test_malformed_latest_grading_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            (workspace / "iteration-4/eval-1-sample/with_skill/run-1/grading.json").write_text("{}", encoding="utf-8")
            write_summary(workspace, [("iteration-4", 1)])

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("malformed executed eval evidence" in finding for finding in findings))

    def test_grading_summary_is_recomputed_from_expectation_results(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            grading_path = workspace / "iteration-4/eval-1-sample/with_skill/run-1/grading.json"
            grading = json.loads(grading_path.read_text(encoding="utf-8"))
            grading["summary"] = {"passed": 0, "failed": 1, "total": 1, "pass_rate": 0.0}
            grading_path.write_text(json.dumps(grading), encoding="utf-8")
            write_summary(workspace, [("iteration-4", 1)])
            summary_path = workspace / "summary.json"
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            summary["iterations"][0]["configurations"]["with_skill"]["mean_pass_rate"] = 0.0
            summary_path.write_text(json.dumps(summary), encoding="utf-8")

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("derived expectation results" in finding for finding in findings))

    def test_false_expectation_cannot_be_reported_as_pass(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            grading_path = workspace / "iteration-4/eval-1-sample/with_skill/run-1/grading.json"
            grading = json.loads(grading_path.read_text(encoding="utf-8"))
            grading["expectations"][0]["passed"] = False
            grading_path.write_text(json.dumps(grading), encoding="utf-8")
            write_summary(workspace, [("iteration-4", 1)])

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("not fully passing" in finding for finding in findings))

    def test_non_boolean_expectation_result_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            grading_path = workspace / "iteration-4/eval-1-sample/with_skill/run-1/grading.json"
            grading = json.loads(grading_path.read_text(encoding="utf-8"))
            grading["expectations"][0]["passed"] = "true"
            grading_path.write_text(json.dumps(grading), encoding="utf-8")
            write_summary(workspace, [("iteration-4", 1)])

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("malformed executed eval evidence" in finding for finding in findings))

    def test_zero_expectations_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            grading_path = workspace / "iteration-4/eval-1-sample/with_skill/run-1/grading.json"
            grading = json.loads(grading_path.read_text(encoding="utf-8"))
            grading["expectations"] = []
            grading_path.write_text(json.dumps(grading), encoding="utf-8")
            write_summary(workspace, [("iteration-4", 1)])

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("malformed executed eval evidence" in finding for finding in findings))

    def test_grading_is_required_for_every_listed_run(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            (workspace / "iteration-4/eval-1-sample/with_skill/run-1/grading.json").unlink()
            write_summary(workspace, [("iteration-4", 1)])

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("grading.json" in finding for finding in findings))

    def test_eval_metadata_is_required_for_every_listed_eval(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            (workspace / "iteration-4/eval-1-sample/eval_metadata.json").unlink()
            write_summary(workspace, [("iteration-4", 1)])

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("eval metadata" in finding for finding in findings))

    def test_metadata_assertion_drop_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1, total=2)
            metadata_path = workspace / "iteration-4/eval-1-sample/eval_metadata.json"
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            metadata["assertions"][1] = "different assertion"
            metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
            write_summary(workspace, [("iteration-4", 1)])

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("exactly match" in finding for finding in findings))

    def test_duplicate_run_artifacts_cannot_inflate_run_count(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            run = workspace / "iteration-4/eval-1-sample/with_skill/run-1"
            shutil.copytree(run, run.parent / "run-2")
            write_summary(workspace, [("iteration-4", 2)])

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("duplicate grading" in finding for finding in findings))
            self.assertTrue(any("duplicate output" in finding for finding in findings))

    def test_extra_run_is_rejected_after_copied_artifacts_are_modified(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            run = workspace / "iteration-4/eval-1-sample/with_skill/run-1"
            extra_run = run.parent / "run-2"
            shutil.copytree(run, extra_run)
            (extra_run / "outputs/response.md").write_text("changed response\n", encoding="utf-8")
            grading = json.loads((extra_run / "grading.json").read_text(encoding="utf-8"))
            grading["trace"] = "changed non-grading field"
            (extra_run / "grading.json").write_text(json.dumps(grading), encoding="utf-8")
            write_summary(workspace, [("iteration-4", 2)])

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("declared expected_runs" in finding for finding in findings))

    def test_declared_run_is_rejected_when_missing_from_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            metadata_path = workspace / "iteration-4/eval-1-sample/eval_metadata.json"
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            metadata["expected_runs"] = ["run-1", "run-2"]
            metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
            write_summary(workspace, [("iteration-4", 1)])

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("declared expected_runs" in finding for finding in findings))

    def test_invalid_declared_run_id_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            metadata_path = workspace / "iteration-4/eval-1-sample/eval_metadata.json"
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            metadata["expected_runs"] = ["run-01"]
            metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("eval metadata" in finding for finding in findings))

    def test_eval_inventory_rejects_deleted_eval_even_when_summary_is_decremented(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            write_eval(workspace, "iteration-4", 2)
            write_summary(workspace, [("iteration-4", 2)])
            shutil.rmtree(workspace / "iteration-4/eval-2-sample")
            summary_path = workspace / "summary.json"
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            summary["iterations"][0]["configurations"]["with_skill"]["run_count"] = 1
            summary_path.write_text(json.dumps(summary), encoding="utf-8")

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("declared evaluations" in finding for finding in findings))

    def test_eval_inventory_rejects_extra_eval(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            write_summary(workspace, [("iteration-4", 1)])
            write_eval(workspace, "iteration-4", 2)

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("declared evaluations" in finding for finding in findings))

    def test_duplicate_eval_inventory_entry_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            write_summary(workspace, [("iteration-4", 1)])
            inventory_path = workspace / "iteration-4/eval_inventory.json"
            inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
            inventory["evaluations"].append(inventory["evaluations"][0])
            inventory_path.write_text(json.dumps(inventory), encoding="utf-8")

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("eval inventory" in finding for finding in findings))

    def test_rate_outside_unit_interval_is_rejected_without_tolerance(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            grading_path = workspace / "iteration-4/eval-1-sample/with_skill/run-1/grading.json"
            grading = json.loads(grading_path.read_text(encoding="utf-8"))
            grading["summary"]["pass_rate"] = 1.0000000005
            grading_path.write_text(json.dumps(grading), encoding="utf-8")
            write_summary(workspace, [("iteration-4", 1)])
            summary_path = workspace / "summary.json"
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            summary["iterations"][0]["configurations"]["with_skill"]["mean_pass_rate"] = 1.0000000005
            summary_path.write_text(json.dumps(summary), encoding="utf-8")

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("derived expectation results" in finding for finding in findings))

    def test_huge_json_rate_is_rejected_without_overflow_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            grading_path = workspace / "iteration-4/eval-1-sample/with_skill/run-1/grading.json"
            grading = json.loads(grading_path.read_text(encoding="utf-8"))
            grading["summary"]["pass_rate"] = 10**400
            grading_path.write_text(json.dumps(grading), encoding="utf-8")
            write_summary(workspace, [("iteration-4", 1)])
            summary_path = workspace / "summary.json"
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            summary["iterations"][0]["configurations"]["with_skill"]["mean_pass_rate"] = 10**400
            summary_path.write_text(json.dumps(summary), encoding="utf-8")

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("derived expectation results" in finding for finding in findings))
            self.assertIsNone(checker.canonical_rate(10**400))

    def test_non_integer_rate_has_deterministic_canonical_representation(self) -> None:
        self.assertEqual(checker.canonical_rate(1 / 3), "0.3333333333333333")
        self.assertEqual(checker.canonical_rate(0.3333333333333333), "0.3333333333333333")

    def test_latest_summary_run_count_must_match_grading_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            write_eval(workspace, "iteration-4", 1)
            write_summary(workspace, [("iteration-4", 2)])

            findings = checker.check_executed_eval(workspace)
            self.assertTrue(any("run_count" in finding for finding in findings))


if __name__ == "__main__":
    unittest.main()
