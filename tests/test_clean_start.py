"""Check destructive-command boundaries with a fake Docker CLI; no daemon is used."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class CleanStartTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "scripts").mkdir()
        self.script = self.root / "scripts/docker-clean-start.sh"
        shutil.copyfile(Path(__file__).resolve().parents[1] / "scripts/docker-clean-start.sh", self.script)
        self.log = self.root / "calls.jsonl"
        fake = self.root / "docker"
        fake.write_text('''#!/usr/bin/env python3
import json, os, sys
with open(os.environ["CALL_LOG"], "a") as output:
    output.write(json.dumps(sys.argv[1:]) + "\\n")
if os.environ.get("FAIL_COMMAND") in sys.argv[1:]:
    sys.exit(7)
''')
        fake.chmod(0o755)
        self.env = {**os.environ, "PATH": str(self.root) + os.pathsep + os.environ["PATH"],
                    "CALL_LOG": str(self.log), "COMPOSE_PROJECT_NAME": "isolated-test"}

    def run_script(self, *args, fail=""):
        result = subprocess.run(["bash", str(self.script), *args], env={**self.env, "FAIL_COMMAND": fail},
                                text=True, capture_output=True)
        calls = [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []
        return result, calls

    def test_purge_must_be_explicit(self):
        result, calls = self.run_script()
        self.assertEqual(2, result.returncode)
        self.assertEqual([], calls)

    def test_invalid_project_cannot_reach_docker(self):
        result, calls = self.run_script("--purge", "-p", "*")
        self.assertEqual(2, result.returncode)
        self.assertEqual([], calls)

    def test_invalid_config_cannot_delete_data(self):
        result, calls = self.run_script("--purge", fail="config")
        self.assertNotEqual(0, result.returncode)
        self.assertEqual(2, len(calls))
        self.assertEqual(["config", "--quiet"], calls[-1][-2:])

    def test_failed_cleanup_cannot_build_or_start(self):
        result, calls = self.run_script("--purge", fail="down")
        self.assertNotEqual(0, result.returncode)
        self.assertEqual(["down", "--remove-orphans", "--volumes"], calls[-1][-3:])
        self.assertEqual(3, len(calls))

    def test_failed_build_cannot_start(self):
        result, calls = self.run_script("--purge", fail="build")
        self.assertNotEqual(0, result.returncode)
        self.assertEqual(["build", "--pull", "--no-cache", "web"], calls[-1][-4:])
        self.assertFalse(any("up" in call for call in calls))

    def test_all_steps_use_same_project_and_overlay(self):
        result, calls = self.run_script("--purge", "-p", "chosen-project", "-f", "compose.yaml", "-f", "overlay with spaces.yaml")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(["info", "--format", "{{.ServerVersion}}"], calls[0])
        prefix = ["compose", "--project-directory", str(self.root), "--project-name", "chosen-project",
                  "-f", "compose.yaml", "-f", "overlay with spaces.yaml"]
        commands = [call[len(prefix):] for call in calls[1:]]
        self.assertTrue(all(call[:len(prefix)] == prefix for call in calls[1:]))
        self.assertEqual([
            ["config", "--quiet"], ["down", "--remove-orphans", "--volumes"], ["pull", "redis"],
            ["build", "--pull", "--no-cache", "web"],
            ["up", "-d", "--no-build", "--force-recreate", "--renew-anon-volumes", "--wait", "--wait-timeout", "180"],
            ["ps"],
        ], commands)


if __name__ == "__main__":
    unittest.main()
