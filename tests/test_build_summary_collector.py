#!/usr/bin/python3
"""
Tests for BuildSummaryCollector class.
"""

import time
import unittest
from unittest.mock import patch

from redland_forge.build_summary_collector import (
    BuildSummaryCollector,
    is_failure_line,
    select_failure_lines,
)
from redland_forge.color_manager import ColorManager
from redland_forge.text_formatter import TextFormatter


class TestBuildSummaryCollector(unittest.TestCase):
    """Test cases for BuildSummaryCollector."""

    def setUp(self):
        """Set up test fixtures."""
        self.collector = BuildSummaryCollector()

    def test_initialization(self):
        """Test BuildSummaryCollector initialization."""
        self.assertEqual(len(self.collector.host_results), 0)
        self.assertEqual(len(self.collector.host_start_times), 0)
        self.assertGreater(self.collector.build_start_time, 0)

    def test_start_build_tracking(self):
        """Test starting build tracking for a host."""
        self.collector.start_build_tracking("test-host")
        self.assertIn("test-host", self.collector.host_start_times)
        self.assertGreater(self.collector.host_start_times["test-host"], 0)

    def test_stop_build_tracking(self):
        """Test stopping build tracking for a host."""
        self.collector.start_build_tracking("test-host")
        self.assertIn("test-host", self.collector.host_start_times)

        self.collector.stop_build_tracking("test-host")
        self.assertNotIn("test-host", self.collector.host_start_times)

        # Test stopping non-existent host (should not crash)
        self.collector.stop_build_tracking("non-existent-host")

    def test_record_build_result_success(self):
        """Test recording a successful build result."""
        self.collector.start_build_tracking("test-host")
        time.sleep(0.1)  # Small delay to ensure different timestamps

        self.collector.record_build_result(
            host_name="test-host", success=True, configure_time=10.5, make_time=45.2
        )

        result = self.collector.get_build_result("test-host")
        assert result is not None
        self.assertTrue(result.success)
        self.assertEqual(result.configure_time, 10.5)
        self.assertEqual(result.make_time, 45.2)
        assert result.total_time is not None
        self.assertGreater(result.total_time, 0)

    def test_record_build_result_failure(self):
        """Test recording a failed build result."""
        self.collector.start_build_tracking("test-host")

        self.collector.record_build_result(
            host_name="test-host",
            success=False,
            error_message="Build failed during make step",
        )

        result = self.collector.get_build_result("test-host")
        assert result is not None
        self.assertFalse(result.success)
        self.assertEqual(result.error_message, "Build failed during make step")

    def test_get_all_results(self):
        """Test getting all build results."""
        self.collector.start_build_tracking("host1")
        self.collector.record_build_result("host1", True)

        self.collector.start_build_tracking("host2")
        self.collector.record_build_result("host2", False)

        all_results = self.collector.get_all_results()
        self.assertEqual(len(all_results), 2)
        self.assertIn("host1", all_results)
        self.assertIn("host2", all_results)

    def test_get_successful_builds(self):
        """Test getting only successful builds."""
        self.collector.start_build_tracking("host1")
        self.collector.record_build_result("host1", True)

        self.collector.start_build_tracking("host2")
        self.collector.record_build_result("host2", False)

        successful = self.collector.get_successful_builds()
        self.assertEqual(len(successful), 1)
        self.assertEqual(successful[0].host_name, "host1")

    def test_get_failed_builds(self):
        """Test getting only failed builds."""
        self.collector.start_build_tracking("host1")
        self.collector.record_build_result("host1", True)

        self.collector.start_build_tracking("host2")
        self.collector.record_build_result("host2", False)

        failed = self.collector.get_failed_builds()
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0].host_name, "host2")

    def test_get_total_build_time(self):
        """Test getting total build time."""
        initial_time = self.collector.get_total_build_time()
        self.assertGreaterEqual(initial_time, 0)

        time.sleep(0.1)
        later_time = self.collector.get_total_build_time()
        self.assertGreater(later_time, initial_time)

    def test_format_duration(self):
        """Test duration formatting."""
        # Test None case
        self.assertEqual(self.collector._format_duration(None), "unknown")

        # Test seconds (now using whole seconds)
        self.assertEqual(self.collector._format_duration(30.6), "31s")

        # Test minutes (now without spaces)
        self.assertEqual(self.collector._format_duration(90), "1m30s")
        self.assertEqual(self.collector._format_duration(120), "2m")

        # Test hours (now without spaces)
        self.assertEqual(self.collector._format_duration(3661), "1h1m")
        self.assertEqual(self.collector._format_duration(7200), "2h")

    def test_generate_summary_no_builds(self):
        """Test summary generation with no builds."""
        summary = self.collector.generate_summary()
        self.assertIn("BUILD SUMMARY", summary)
        self.assertIn("No builds completed", summary)

    def test_generate_summary_with_builds(self):
        """Test summary generation with builds."""
        self.collector.start_build_tracking("host1")
        self.collector.record_build_result("host1", True)

        self.collector.start_build_tracking("host2")
        self.collector.record_build_result("host2", False, error_message="Test error")

        summary = self.collector.generate_summary()
        self.assertIn("BUILD SUMMARY", summary)
        self.assertIn("host1", summary)
        self.assertIn("host2", summary)
        self.assertIn("SUCCESS", summary)
        self.assertIn("FAILED", summary)
        self.assertIn("Overall: 1/2 builds successful", summary)

    def test_get_statistics_summary(self):
        """Test getting statistics summary."""
        self.collector.start_build_tracking("host1")
        self.collector.record_build_result("host1", True)

        self.collector.start_build_tracking("host2")
        self.collector.record_build_result("host2", False)

        stats = self.collector.get_statistics_summary()
        self.assertEqual(stats["total_builds"], 2)
        self.assertEqual(stats["successful_builds"], 1)
        self.assertEqual(stats["failed_builds"], 1)
        self.assertEqual(stats["success_rate"], 50.0)
        self.assertIn("host1", stats["hosts"])
        self.assertIn("host2", stats["hosts"])

    def test_print_summary(self):
        """Test printing summary to stdout."""
        self.collector.start_build_tracking("test-host")
        self.collector.record_build_result("test-host", True)

        # Mock print to capture output
        with patch("builtins.print") as mock_print:
            self.collector.print_summary()
            mock_print.assert_called_once()
            # Verify the summary content
            summary_arg = mock_print.call_args[0][0]
            self.assertIn("BUILD SUMMARY", summary_arg)
            self.assertIn("test-host", summary_arg)
            self.assertIn("SUCCESS", summary_arg)


class TestSelectFailureLines(unittest.TestCase):
    """Test cases for choosing which trailing log lines to show."""

    def test_is_failure_line(self):
        """Lines with failure keywords are recognised, others are not."""
        self.assertTrue(is_failure_line("configure: error: missing libxml2"))
        self.assertTrue(is_failure_line("make: *** [all] Error 2"))
        self.assertTrue(is_failure_line("FAIL: test_parser"))
        self.assertTrue(is_failure_line("foo.c:1: undefined reference to 'bar'"))
        self.assertTrue(is_failure_line("ld: cannot find -lraptor"))
        self.assertTrue(is_failure_line("sh: foo: No such file or directory"))
        self.assertTrue(is_failure_line("✗ Build failed with exit code 1"))
        self.assertFalse(is_failure_line("checking for gcc... gcc"))
        self.assertFalse(is_failure_line("  CC       raptor_parse.lo"))

    def test_plain_tail_when_no_keywords(self):
        """Without keyword matches the last N non-blank lines are used."""
        lines = ["one", "two", "", "three", "four", "   "]
        self.assertEqual(select_failure_lines(lines, 3), ["two", "three", "four"])

    def test_blank_lines_are_dropped(self):
        """Blank and whitespace-only lines never count towards N."""
        lines = ["", "a", "", "", "b", "\n"]
        self.assertEqual(select_failure_lines(lines, 10), ["a", "b"])

    def test_prefers_keyword_lines_in_original_order(self):
        """Keyword lines are chosen over later plain lines, order preserved."""
        lines = [
            "checking for gcc... gcc",
            "configure: error: libxml2 is required",
            "See config.log for details",
            "info line one",
            "info line two",
            "info line three",
            "✗ Build failed with exit code 1",
        ]
        selected = select_failure_lines(lines, 2)
        self.assertEqual(
            selected,
            [
                "configure: error: libxml2 is required",
                "✗ Build failed with exit code 1",
            ],
        )

    def test_fills_with_recent_context_when_few_keyword_lines(self):
        """When fewer than N lines match, recent plain lines fill the rest."""
        lines = ["a", "b", "c", "configure: error: boom", "d"]
        self.assertEqual(
            select_failure_lines(lines, 3), ["c", "configure: error: boom", "d"]
        )

    def test_zero_count_returns_nothing(self):
        """A count of 0 disables the excerpt."""
        self.assertEqual(select_failure_lines(["error here"], 0), [])

    def test_trailing_whitespace_is_stripped(self):
        """Selected lines lose trailing whitespace and newlines."""
        self.assertEqual(select_failure_lines(["error 1 \n"], 5), ["error 1"])

    def test_stderr_tag_and_colour_codes_are_removed(self):
        """The live view's coloured [STDERR] tag is not shown in the summary."""
        tagged = "\033[93m[STDERR]\033[0m configure: error: no libxml2"
        self.assertEqual(
            select_failure_lines([tagged, "[STDERR] plain", "[STDERR]"], 5),
            ["configure: error: no libxml2", "plain"],
        )


class TestFailureExcerpt(unittest.TestCase):
    """Test cases for the failure excerpt in the build summary."""

    OUTPUT = [
        "Running configure",
        "checking for gcc... gcc",
        "",
        "configure: error: libxml2 is required",
        "✗ Build failed with exit code 1",
    ]

    def setUp(self):
        """Disable colour so assertions see plain text."""
        ColorManager.set_color_mode("never")
        self.collector = BuildSummaryCollector(failure_lines=10)

    def tearDown(self):
        """Restore automatic colour detection."""
        ColorManager.set_color_mode("auto")

    def test_default_failure_lines_from_config(self):
        """The default number of lines comes from Config."""
        from redland_forge.config import Config

        self.assertEqual(BuildSummaryCollector().failure_lines, 10)
        self.assertEqual(
            BuildSummaryCollector().failure_lines, Config.FAILURE_SUMMARY_LINES
        )

    def test_record_failed_result_keeps_step_and_lines(self):
        """A failed result stores the step name and the selected lines."""
        self.collector.record_build_result(
            "user@host", False, failed_step="configure", output_lines=self.OUTPUT
        )
        result = self.collector.get_build_result("user@host")
        assert result is not None
        self.assertEqual(result.failed_step, "configure")
        self.assertEqual(
            result.failure_lines,
            [
                "Running configure",
                "checking for gcc... gcc",
                "configure: error: libxml2 is required",
                "✗ Build failed with exit code 1",
            ],
        )

    def test_record_successful_result_ignores_output(self):
        """Successful builds never carry a failure excerpt."""
        self.collector.record_build_result(
            "user@host", True, failed_step="install", output_lines=self.OUTPUT
        )
        result = self.collector.get_build_result("user@host")
        assert result is not None
        self.assertIsNone(result.failed_step)
        self.assertEqual(result.failure_lines, [])

    def test_summary_shows_step_and_lines_under_table(self):
        """The summary names the step and lists the lines after the table."""
        self.collector.record_build_result(
            "user@host", False, failed_step="configure", output_lines=self.OUTPUT
        )
        self.collector.record_build_result("user@other", True)
        summary = self.collector.generate_summary(width=80)

        self.assertIn("✗ Last 4 lines of 'configure' output for user@host:", summary)
        self.assertIn("  │ configure: error: libxml2 is required", summary)
        self.assertIn("  │ ✗ Build failed with exit code 1", summary)
        self.assertNotIn("output for user@other", summary)

        table_end = summary.index("└")
        excerpt = summary.index("Last 4 lines")
        overall = summary.index("Overall:")
        self.assertLess(table_end, excerpt)
        self.assertLess(excerpt, overall)

    def test_summary_without_step_name(self):
        """A failure before any step is detected is still shown."""
        self.collector.record_build_result(
            "user@host", False, output_lines=["✗ SSH connection failed"]
        )
        summary = self.collector.generate_summary(width=80)
        self.assertIn("✗ Last 1 line of output for user@host:", summary)
        self.assertIn("  │ ✗ SSH connection failed", summary)

    def test_summary_respects_line_limit(self):
        """Only the configured number of lines appears."""
        collector = BuildSummaryCollector(failure_lines=2)
        collector.record_build_result(
            "user@host", False, failed_step="make", output_lines=self.OUTPUT
        )
        summary = collector.generate_summary(width=80)
        self.assertIn("Last 2 lines of 'make' output", summary)
        self.assertIn("configure: error: libxml2 is required", summary)
        self.assertNotIn("checking for gcc", summary)

    def test_zero_lines_disables_excerpt(self):
        """failure_lines=0 leaves the summary as the table alone."""
        collector = BuildSummaryCollector(failure_lines=0)
        collector.record_build_result(
            "user@host", False, failed_step="make", output_lines=self.OUTPUT
        )
        summary = collector.generate_summary(width=80)
        self.assertNotIn("Last ", summary)
        self.assertNotIn("│ configure: error", summary)
        self.assertIn("FAILED", summary)

    def test_long_lines_wrap_with_hanging_indent(self):
        """Lines longer than the width wrap and continuation lines indent."""
        long_line = "error: " + " ".join(["word"] * 30)
        self.collector.record_build_result(
            "user@host", False, failed_step="make", output_lines=[long_line]
        )
        summary = self.collector.generate_summary(width=40)
        excerpt_lines = [
            line for line in summary.splitlines() if line.startswith("  │")
        ]
        self.assertGreater(len(excerpt_lines), 1)
        self.assertTrue(excerpt_lines[0].startswith("  │ error: word"))
        for line in excerpt_lines[1:]:
            self.assertTrue(line.startswith("  │   word"))
        for line in excerpt_lines:
            self.assertLessEqual(len(line), 40)
        rejoined = " ".join(line[len("  │ ") :].strip() for line in excerpt_lines)
        self.assertEqual(rejoined, long_line)

    def test_unbroken_long_token_is_split(self):
        """A very long token such as a path is split to fit the width."""
        self.collector.record_build_result(
            "user@host", False, failed_step="make", output_lines=["x" * 100]
        )
        summary = self.collector.generate_summary(width=40)
        for line in summary.splitlines():
            if line.startswith("  │"):
                self.assertLessEqual(len(line), 40)

    def test_colour_highlights_failure_lines(self):
        """With colour forced on, failure lines and the header are coloured."""
        ColorManager.set_color_mode("always")
        self.collector.record_build_result(
            "user@host", False, failed_step="configure", output_lines=self.OUTPUT
        )
        summary = self.collector.generate_summary(width=80)
        red = ColorManager.get_ansi_color("BRIGHT_RED")
        yellow = ColorManager.get_ansi_color("BRIGHT_YELLOW")
        reset = ColorManager.get_ansi_color("RESET")

        self.assertIn(f"{yellow}'configure'{reset}", summary)
        self.assertIn(f"{red}configure: error: libxml2 is required{reset}", summary)
        self.assertNotIn(f"{red}checking for gcc... gcc{reset}", summary)
        self.assertIn(f"{red}FAILED  {reset}", summary)

        plain = TextFormatter.strip_ansi_codes(summary)
        self.assertIn("│ user@host │ FAILED  │", plain)

    def test_table_layout_unchanged_by_colour(self):
        """Colour codes do not change the table's visible column widths."""
        ColorManager.set_color_mode("always")
        self.collector.record_build_result("user@host", False)
        self.collector.record_build_result("user@other", True)
        coloured = TextFormatter.strip_ansi_codes(
            self.collector.generate_summary(width=80)
        )
        ColorManager.set_color_mode("never")
        plain = self.collector.generate_summary(width=80)
        self.assertEqual(coloured, plain)


if __name__ == "__main__":
    unittest.main()
