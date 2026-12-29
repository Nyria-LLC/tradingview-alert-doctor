import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from alert_doctor.cli import main

ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"


def run(*argv: str, stdin: bytes = b""):
    out, err = io.StringIO(), io.StringIO()
    fake = io.TextIOWrapper(io.BytesIO(stdin))
    with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.stdin", fake):
        try:
            code = main(list(argv))
        except SystemExit as exit_:
            code = exit_.code
    return code, out.getvalue(), err.getvalue()


class CliTest(unittest.TestCase):
    def test_check_text_file_and_stdin(self) -> None:
        code, out, _ = run("check", "buy 1 AAPL")
        self.assertEqual(code, 0)
        self.assertIn("AAPL", out)
        code, out, _ = run("check", str(FIXTURES / "trailing_comma.txt"))
        self.assertEqual(code, 1)
        self.assertIn("trailing comma", out)
        code, _, _ = run("check", "-", stdin=b'{"symbol":"AAPL","action":"buy","qty":1}')
        self.assertEqual(code, 0)

    def test_check_long_text_is_not_treated_as_a_path(self) -> None:
        code, out, _ = run("check", "buy 1 AAPL " + "x" * 5000)
        self.assertEqual(code, 0, out)

    def test_check_file_that_looks_missing(self) -> None:
        code, _, err = run("check", "alert.json")
        self.assertEqual(code, 2)
        self.assertIn("no such file", err)

    def test_check_directory(self) -> None:
        code, _, err = run("check", str(FIXTURES))
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)

    def test_explain(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "a.jsonl"
            log.write_text("junk\n", encoding="utf-8")
            code, out, err = run("explain", str(log))
            self.assertEqual(code, 1)
            self.assertIn("Nothing arrived", out)
            self.assertIn("skipped 1", err)
            code, _, err = run("explain", str(log), "--since", "yesterday")
            self.assertEqual(code, 2)
            code, _, _ = run("explain", str(log), "--since", "2026-12-29T14:00:00Z", "--window", "5")
            self.assertEqual(code, 1)
            code, _, err = run("explain", str(Path(folder) / "none.jsonl"))
            self.assertEqual(code, 2)
            self.assertIn("cannot read", err)

    def test_listen_errors(self) -> None:
        code, _, err = run("listen", "--forward", "ftp://x")
        self.assertEqual(code, 2)
        self.assertIn("--forward", err)
        code, _, err = run("listen", "--port", "70000")
        self.assertEqual(code, 2)
        with mock.patch("alert_doctor.cli.make_server", side_effect=OSError("in use")):
            code, _, err = run("listen")
        self.assertEqual(code, 2)
        self.assertIn("cannot listen", err)

    def test_listen_stops_on_ctrl_c(self) -> None:
        server = mock.MagicMock()
        server.serve_forever.side_effect = KeyboardInterrupt
        server.server_address = ("0.0.0.0", 8787)
        with mock.patch("alert_doctor.cli.make_server", return_value=server):
            code, out, _ = run("listen", "--log", "x.jsonl", "--forward", "http://127.0.0.1:1/abc123")
        self.assertEqual(code, 0)
        self.assertIn("8787", out)
        self.assertNotIn("abc123", out)
        server.server_close.assert_called_once()

    def test_module_runs(self) -> None:
        done = subprocess.run([sys.executable, "-m", "alert_doctor", "check", "buy 1 AAPL"],
                              cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
