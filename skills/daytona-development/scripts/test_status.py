"""Exercise handoff checks using isolated fixtures, never the user's game files."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from status import digest, inspect


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.lab = Path(self.temporary.name)
        (self.lab / "assets/courses").mkdir(parents=True)
        self.handoff_path = self.lab / "assets/courses/development-handoff.json"
        self.handoff = {"format": "daytona-development-handoff-v1", "updated": "fixture", "priority": ["belem"],
                        "tasks": [{"id": "geometry", "status": "ready"}],
                        "artifacts": {"city_plan": "plan.json", "belem_osm": "map.osm",
                                      "belem_route": "route.json", "keyboard_evidence": "keyboard.json"}}
        (self.lab / "plan.json").write_text("{}")
        (self.lab / "map.osm").write_text("<osm />")
        self.route = {"source_sha256": digest(self.lab / "map.osm"),
                      "plan_sha256": digest(self.lab / "plan.json"), "status": "draft", "length_metres": 100}
        (self.lab / "route.json").write_text(json.dumps(self.route))
        (self.lab / "keyboard.json").write_text(json.dumps({"passed": False, "left_with_gas_samples": 0}))
        self.save_handoff()

    def save_handoff(self):
        self.handoff_path.write_text(json.dumps(self.handoff))

    def test_valid_snapshot_preserves_failure_and_does_not_write(self):
        before = {path: path.read_bytes() for path in self.lab.rglob("*") if path.is_file()}
        result = inspect(self.lab)
        self.assertEqual(result["warnings"], [])
        self.assertEqual(result["next_task"]["id"], "geometry")
        self.assertFalse(result["stored_keyboard_result"]["passed"])
        after = {path: path.read_bytes() for path in self.lab.rglob("*") if path.is_file()}
        self.assertEqual(before, after)

    def test_stale_plan_is_reported(self):
        (self.lab / "plan.json").write_text('{"changed":true}')
        result = inspect(self.lab)
        self.assertFalse(result["belem_draft"]["source_bindings_match"]["plan_sha256"])
        self.assertTrue(result["warnings"])

    def test_missing_source_is_reported(self):
        (self.lab / "map.osm").unlink()
        result = inspect(self.lab)
        self.assertFalse(result["artifacts"]["belem_osm"]["exists"])
        self.assertFalse(result["belem_draft"]["source_bindings_match"]["source_sha256"])

    def test_path_escape_is_rejected(self):
        self.handoff["artifacts"]["belem_osm"] = "../outside.osm"
        self.save_handoff()
        with self.assertRaisesRegex(ValueError, "escapes"):
            inspect(self.lab)

    def test_ready_task_with_unknown_dependency_is_not_selected(self):
        self.handoff["tasks"][0]["depends_on"] = ["missing"]
        self.save_handoff()
        result = inspect(self.lab)
        self.assertIsNone(result["next_task"])
        self.assertTrue(result["warnings"])

    def test_done_dependency_allows_task(self):
        self.handoff["tasks"].append({"id": "source", "status": "done"})
        self.handoff["tasks"][0]["depends_on"] = ["source"]
        self.save_handoff()
        self.assertEqual(inspect(self.lab)["next_task"]["id"], "geometry")

    def test_utf8_bom_and_non_ascii_artifacts(self):
        self.handoff["priority"] = ["Belém — revisão"]
        self.handoff["artifacts"]["city_plan"] = "Belém plan.json"
        (self.lab / "Belém plan.json").write_text("{}", encoding="utf-8")
        self.handoff_path.write_text(json.dumps(self.handoff, ensure_ascii=False), encoding="utf-8-sig")
        self.assertEqual(inspect(self.lab)["priority"], ["Belém — revisão"])

    def test_foreign_absolute_and_parent_paths_are_rejected(self):
        for relative in ("C:/private/map.osm", "C:map.osm", r"C:\private\map.osm",
                         r"\\server\share\map.osm", r"..\outside.osm", "/outside.osm"):
            with self.subTest(relative=relative):
                self.handoff["artifacts"]["belem_osm"] = relative
                self.save_handoff()
                with self.assertRaisesRegex(ValueError, "relative|escapes"):
                    inspect(self.lab)

    def test_cli_supports_ascii_console_and_explicit_root_from_another_cwd(self):
        self.handoff["priority"] = ["Belém — revisão"]
        self.save_handoff()
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("status.py")), "--lab", str(self.lab)],
            cwd=self.lab.parent, env={**os.environ, "PYTHONIOENCODING": "ascii"}, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode("ascii", errors="replace"))
        self.assertEqual(json.loads(result.stdout)["priority"], ["Belém — revisão"])

    def test_cli_error_in_unicode_path_preserves_documented_exit_code(self):
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("status.py")), "--lab", str(self.lab / "Belém missing")],
            env={**os.environ, "PYTHONIOENCODING": "ascii"}, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"Cannot inspect handoff:", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
