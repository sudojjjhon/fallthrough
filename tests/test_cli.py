import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from support import UpstreamCase

from fallthrough.cli import main


class CliTest(UpstreamCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        os.environ["FALLTHROUGH_DB"] = str(self.folder / "data" / "usage.db")
        os.environ["FALLTHROUGH_CATALOG"] = str(self.folder / "catalog.json")
        (self.folder / "catalog.json").write_text(json.dumps(self.data))

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            main(args)
        return out.getvalue()

    def test_ask_then_stats(self):
        self.assertEqual(self.run_cli("ask", "hello", "--route", "smart"), "hi from gemini-boron\n")
        self.assertIn("gemini-boron", self.run_cli("stats"))
        self.assertIn("smart", self.run_cli("stats", "--by", "route"))

    def test_ask_reports_failure(self):
        self.upstream.statuses = {"gemini-helium": 400}
        with self.assertRaisesRegex(SystemExit, "HTTP 400"):
            self.run_cli("ask", "hello", "--route", "gemini-helium")

    def test_plan_calls_nothing(self):
        lines = self.run_cli("plan", "--needs", "audio", "--input", "1500000").splitlines()
        self.assertEqual([line.split()[1] for line in lines[1:]], ["gemini-sulfur", "gemini-boron"])
        self.assertEqual(self.upstream.calls, [])

    def test_lists(self):
        self.assertIn("claude-opus-5-6", self.run_cli("models"))
        self.assertIn("shuffle", self.run_cli("routes"))
        self.assertIn("no requests", self.run_cli("stats"))

    def test_check(self):
        self.upstream.listed = list(self.catalog.models)
        self.assertIn("google: 6 of 6 models available", self.run_cli("check"))
        self.upstream.listed.remove("gemini-helium")
        with self.assertRaises(SystemExit):
            self.run_cli("check")

    def test_catalog_error(self):
        (self.folder / "catalog.json").write_text("{")
        with self.assertRaisesRegex(SystemExit, "not valid JSON"):
            self.run_cli("models")


if __name__ == "__main__":
    unittest.main()
