#!/usr/bin/python3
"""
Tests for the remote build agent script (build-agent.py).

The script has a hyphen in its name so it is loaded with importlib.
"""

import importlib.util
import logging
import sys
import unittest
from pathlib import Path
from types import ModuleType

AGENT_PATH = (
    Path(__file__).resolve().parents[1] / "src" / "redland_forge" / "build-agent.py"
)


def load_agent() -> ModuleType:
    """Load build-agent.py as a module."""
    spec = importlib.util.spec_from_file_location("build_agent", AGENT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


agent = load_agent()


class TestTailLines(unittest.TestCase):
    """Test cases for tail_lines."""

    def test_returns_last_non_blank_lines(self):
        """Blank lines are skipped and only the last N lines are kept."""
        text = "one\n\ntwo  \nthree\n   \nfour\n"
        self.assertEqual(agent.tail_lines(text, 2), ["three", "four"])
        self.assertEqual(agent.tail_lines(text, 10), ["one", "two", "three", "four"])

    def test_zero_count_returns_nothing(self):
        """A count of 0 disables the tail."""
        self.assertEqual(agent.tail_lines("error\n", 0), [])

    def test_empty_text(self):
        """Empty output gives an empty list."""
        self.assertEqual(agent.tail_lines("", 5), [])


class TestRunMakeStepFailureOutput(unittest.TestCase):
    """Test cases for what a failed step reports to the caller."""

    def setUp(self):
        """Capture root logger output."""
        self.records: list[str] = []
        self.handler = logging.Handler()
        self.handler.emit = lambda record: self.records.append(record.getMessage())  # type: ignore[method-assign]
        self.logger = logging.getLogger()
        self.logger.addHandler(self.handler)
        self.old_level = self.logger.level
        self.logger.setLevel(logging.INFO)

    def tearDown(self):
        """Restore the root logger."""
        self.logger.removeHandler(self.handler)
        self.logger.setLevel(self.old_level)

    def _run_failing_step(self, tmp_dir: Path, failure_lines: int) -> bool:
        script = (
            "import sys\n"
            "print('checking for gcc... gcc')\n"
            "print('configure: error: libxml2 is required')\n"
            "print('stderr line one', file=sys.stderr)\n"
            "print('', file=sys.stderr)\n"
            "print('stderr line two', file=sys.stderr)\n"
            "sys.exit(1)\n"
        )
        succeeded: bool = agent.run_make_step(
            "configure",
            [sys.executable, "-c", script],
            str(tmp_dir),
            str(tmp_dir / "logs" / "configure.log"),
            failure_lines=failure_lines,
        )
        return succeeded

    def test_failure_logs_tail_of_stdout_and_stderr(self):
        """The failed step's stdout and stderr tails are logged."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            self.assertFalse(self._run_failing_step(tmp_dir, failure_lines=5))
            log_file = tmp_dir / "logs" / "configure.log"
            self.assertTrue(log_file.exists())

            failed_index = next(
                i
                for i, m in enumerate(self.records)
                if m.startswith("configure failed")
            )
            tail = self.records[failed_index + 1 :]
            self.assertEqual(
                tail,
                [
                    "  checking for gcc... gcc",
                    "  configure: error: libxml2 is required",
                    "  stderr line one",
                    "  stderr line two",
                    f"Full configure log: {log_file}",
                ],
            )

    def test_failure_tail_respects_limit(self):
        """Only the requested number of trailing lines is logged."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            self._run_failing_step(Path(tmp), failure_lines=2)
            self.assertIn("  stderr line one", self.records)
            self.assertIn("  stderr line two", self.records)
            self.assertNotIn("  checking for gcc... gcc", self.records)
            self.assertNotIn("  configure: error: libxml2 is required", self.records)

    def test_zero_failure_lines_keeps_pattern_matching(self):
        """With 0 lines only the known error patterns are reported."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            self._run_failing_step(Path(tmp), failure_lines=0)
            self.assertIn("  configure: error: libxml2 is required", self.records)
            self.assertNotIn("  checking for gcc... gcc", self.records)
            self.assertNotIn("  stderr line two", self.records)
            self.assertFalse(
                any(m.startswith("Full configure log") for m in self.records)
            )

    def test_success_logs_no_tail(self):
        """A successful step does not log any output tail."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ok = agent.run_make_step(
                "make",
                [sys.executable, "-c", "print('all good')"],
                str(tmp_dir),
                str(tmp_dir / "logs" / "make.log"),
                failure_lines=5,
            )
            self.assertTrue(ok)
            self.assertFalse(any(m.startswith("Full make log") for m in self.records))
            self.assertNotIn("  all good", self.records)


if __name__ == "__main__":
    unittest.main()
