import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from agent_history_doctor.cli import main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class CLITests(unittest.TestCase):
    def invoke(self, args, stdin=None):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            redirect_stdout(stdout),
            redirect_stderr(stderr),
            patch("sys.stdin", io.StringIO(stdin or "")),
        ):
            status = main(args)
        return status, stdout.getvalue(), stderr.getvalue()

    def test_valid_file_exit_zero(self):
        code, out, err = self.invoke(["check", str(EXAMPLES / "valid.json")])
        self.assertEqual(code, 0)
        self.assertIn("PASS", out)
        self.assertEqual(err, "")

    def test_broken_file_exit_one(self):
        code, out, err = self.invoke(["check", str(EXAMPLES / "broken.json")])
        self.assertEqual(code, 1)
        self.assertIn("MISSING_TOOL_RESPONSE", out)
        self.assertIn("ORPHAN_TOOL_RESPONSE", out)
        self.assertEqual(err, "")

    def test_json_report(self):
        code, out, err = self.invoke(
            ["check", str(EXAMPLES / "broken.json"), "--format", "json"]
        )
        self.assertEqual(code, 1)
        report = json.loads(out)
        self.assertFalse(report["ok"])
        self.assertEqual(report["error_count"], 2)
        self.assertEqual(err, "")

    def test_json_valid_report(self):
        code, out, _ = self.invoke(["check", str(EXAMPLES / "valid.json"), "--format", "json"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["ok"])

    def test_allow_pending_flag(self):
        code, out, _ = self.invoke(
            ["check", str(EXAMPLES / "pending.json"), "--allow-pending", "--format", "json"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["pending_call_count"], 1)

    def test_stdin(self):
        code, out, _ = self.invoke(["check", "-"], stdin='[{"role":"user"}]')
        self.assertEqual(code, 0)
        self.assertIn("PASS", out)

    def test_malformed_json(self):
        code, out, err = self.invoke(["check", "-"], stdin='{"messages": [')
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("Invalid JSON", err)

    def test_malformed_json_machine_readable(self):
        code, out, err = self.invoke(["check", "-", "--format", "json"], stdin="{not-json")
        self.assertEqual(code, 2)
        self.assertIn("input_error", json.loads(out))
        self.assertEqual(err, "")

    def test_nonstandard_json_rejected(self):
        code, _, err = self.invoke(["check", "-"], stdin="[NaN]")
        self.assertEqual(code, 2)
        self.assertIn("Invalid", err)

    def test_wrong_shape(self):
        code, _, err = self.invoke(["check", "-"], stdin='{"input": []}')
        self.assertEqual(code, 2)
        self.assertIn("messages", err)

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.json"
            code, _, err = self.invoke(["check", str(path)])
        self.assertEqual(code, 2)
        self.assertIn("Cannot read", err)

    def test_bad_utf8(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            path.write_bytes(b"\xff")
            code, _, err = self.invoke(["check", str(path)])
        self.assertEqual(code, 2)
        self.assertIn("Cannot read", err)

    def test_terminal_escape_in_identifier(self):
        history = [{"role": "tool", "tool_call_id": "x\x1b[31m", "content": "secret"}]
        code, out, _ = self.invoke(["check", "-"], stdin=json.dumps(history))
        self.assertEqual(code, 1)
        self.assertNotIn("\x1b", out)
        self.assertIn(r"\u001b", out)
        self.assertNotIn("secret", out)

    def test_argument_errors(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            main(["check"])
        self.assertEqual(exc.exception.code, 2)

    def test_module_entrypoint(self):
        result = subprocess.run(
            [sys.executable, "-m", "agent_history_doctor", "check", str(EXAMPLES / "valid.json")],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS", result.stdout)

    def test_version(self):
        with redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as exc:
            main(["--version"])
        self.assertEqual(exc.exception.code, 0)
        self.assertEqual(out.getvalue().strip(), "0.1.0")


if __name__ == "__main__":
    unittest.main()
