#!/usr/bin/python3
"""
Build Summary Collector Module

Collects build results and generates formatted summaries for stdout output.
"""

import logging
import re
import shutil
import textwrap
import time
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field

from .color_manager import ColorManager
from .config import Config
from .text_formatter import TextFormatter, format_duration

# Substrings that mark a line as likely to explain a failure. Lines containing
# any of these are preferred when picking which trailing lines to show.
FAILURE_KEYWORDS = (
    "error",
    "Error",
    "failed",
    "FAIL",
    "No such file",
    "cannot",
    "undefined reference",
    "✗",
)

# Marker the SSH manager puts in front of remote stderr lines for the live view
STDERR_TAG_PATTERN = re.compile(r"^\[STDERR\] ?")

# Width used for wrapping when the terminal size cannot be determined
DEFAULT_SUMMARY_WIDTH = 80

# Smallest width the failure excerpt will be wrapped to
MIN_SUMMARY_WIDTH = 20

# Prefix for each excerpt line and for wrapped continuation lines
EXCERPT_PREFIX = "  │ "
EXCERPT_CONTINUATION_PREFIX = "  │   "


def clean_output_line(line: str) -> str:
    """
    Strip live-view decoration from a captured output line.

    The SSH manager tags remote stderr lines with a coloured ``[STDERR]``
    marker for the live display; the summary shows the bare text.

    Args:
        line: Raw line from the build output buffer

    Returns:
        The line without ANSI codes, the stderr tag or trailing whitespace
    """
    cleaned = TextFormatter.strip_ansi_codes(line)
    cleaned = STDERR_TAG_PATTERN.sub("", cleaned)
    return cleaned.rstrip()


def is_failure_line(line: str) -> bool:
    """
    Check whether a line of build output looks like a failure message.

    Args:
        line: Output line to check

    Returns:
        True if the line contains one of the failure keywords
    """
    return any(keyword in line for keyword in FAILURE_KEYWORDS)


def select_failure_lines(output_lines: List[str], count: int) -> List[str]:
    """
    Pick the trailing lines of a failed step's output worth showing.

    Blank lines are dropped. Lines containing failure keywords are preferred:
    the most recent matching lines are taken first and, if fewer than
    ``count`` match, the most recent remaining lines fill the rest so the
    error keeps some context. When no line matches, the plain tail is used.
    The selected lines are returned in their original order.

    Args:
        output_lines: Output lines of the failed step, in order
        count: Maximum number of lines to return; 0 or less returns nothing

    Returns:
        List of selected lines with trailing whitespace removed
    """
    if count <= 0:
        return []

    candidates = []
    for index, line in enumerate(output_lines):
        cleaned = clean_output_line(line)
        if cleaned.strip():
            candidates.append((index, cleaned))
    if not candidates:
        return []

    failure_indices = [index for index, line in candidates if is_failure_line(line)]
    selected = set(failure_indices[-count:])

    if len(selected) < count:
        for index, _ in reversed(candidates):
            if index not in selected:
                selected.add(index)
                if len(selected) >= count:
                    break

    return [line for index, line in candidates if index in selected]


@dataclass
class BuildResult:
    """Represents the result of a build for a specific host."""

    host_name: str
    success: bool
    error_message: Optional[str] = None
    configure_time: Optional[float] = None
    make_time: Optional[float] = None
    total_time: Optional[float] = None
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    failed_step: Optional[str] = None
    failure_lines: List[str] = field(default_factory=list)


class BuildSummaryCollector:
    """Collects build results and timing data."""

    def __init__(self, failure_lines: int = Config.FAILURE_SUMMARY_LINES) -> None:
        """
        Initialize the build summary collector.

        Args:
            failure_lines: Number of trailing log lines from the failed step
                to keep for each failed build; 0 disables the excerpt
        """
        self.build_start_time = time.time()
        self.host_results: Dict[str, BuildResult] = {}
        self.host_start_times: Dict[str, float] = {}
        self.failure_lines = max(0, failure_lines)

        logging.debug(
            f"BuildSummaryCollector initialized (failure_lines={self.failure_lines})"
        )

    def start_build_tracking(self, host_name: str) -> None:
        """
        Start tracking build time for a specific host.

        Args:
            host_name: Name of the host to track
        """
        self.host_start_times[host_name] = time.time()
        logging.debug(f"Started tracking build for {host_name}")

    def stop_build_tracking(self, host_name: str) -> None:
        """
        Stop tracking build time for a specific host.

        Args:
            host_name: Name of the host to stop tracking
        """
        if host_name in self.host_start_times:
            del self.host_start_times[host_name]
            logging.debug(f"Stopped tracking build for {host_name}")

    def record_build_result(
        self,
        host_name: str,
        success: bool,
        error_message: Optional[str] = None,
        configure_time: Optional[float] = None,
        make_time: Optional[float] = None,
        total_time: Optional[float] = None,
        failed_step: Optional[str] = None,
        output_lines: Optional[List[str]] = None,
    ) -> None:
        """
        Record the result of a build for a specific host.

        Args:
            host_name: Name of the host
            success: Whether the build was successful
            error_message: Error message if build failed
            configure_time: Time taken for configure step in seconds
            make_time: Time taken for make step in seconds
            total_time: Total build time in seconds
            failed_step: Name of the build step running when the build failed
            output_lines: Output of the failed step, used to pick the trailing
                lines shown in the summary for a failed build
        """
        start_time = self.host_start_times.get(host_name)
        end_time = time.time()

        # Calculate total time if not provided
        if total_time is None and start_time is not None:
            total_time = end_time - start_time

        failure_lines: List[str] = []
        if not success and output_lines:
            failure_lines = select_failure_lines(output_lines, self.failure_lines)

        # Create build result
        result = BuildResult(
            host_name=host_name,
            success=success,
            error_message=error_message,
            configure_time=configure_time,
            make_time=make_time,
            total_time=total_time,
            start_time=start_time,
            end_time=end_time,
            failed_step=failed_step if not success else None,
            failure_lines=failure_lines,
        )

        self.host_results[host_name] = result

        if total_time is not None:
            logging.debug(
                f"Recorded build result for {host_name}: success={success}, "
                f"total_time={total_time:.2f}s"
            )
        else:
            logging.debug(
                f"Recorded build result for {host_name}: success={success}, "
                f"total_time=None"
            )

    def get_build_result(self, host_name: str) -> Optional[BuildResult]:
        """
        Get the build result for a specific host.

        Args:
            host_name: Name of the host

        Returns:
            BuildResult if available, None otherwise
        """
        return self.host_results.get(host_name)

    def get_all_results(self) -> Dict[str, BuildResult]:
        """
        Get all build results.

        Returns:
            Dictionary of all build results by host name
        """
        return self.host_results.copy()

    def get_successful_builds(self) -> List[BuildResult]:
        """
        Get all successful builds.

        Returns:
            List of successful build results
        """
        return [result for result in self.host_results.values() if result.success]

    def get_failed_builds(self) -> List[BuildResult]:
        """
        Get all failed builds.

        Returns:
            List of failed build results
        """
        return [result for result in self.host_results.values() if not result.success]

    def get_total_build_time(self) -> float:
        """
        Get the total time from first build start to now.

        Returns:
            Total time in seconds
        """
        return time.time() - self.build_start_time

    def _format_duration(self, seconds: Optional[float]) -> str:
        """
        Format duration in seconds to human-readable string.

        Args:
            seconds: Duration in seconds (can be None)

        Returns:
            Formatted duration string
        """
        if seconds is None:
            return "unknown"

        return format_duration(seconds)

    @staticmethod
    def _terminal_width() -> int:
        """
        Get the width available for the summary.

        Returns:
            Terminal width in columns, or a default when it is unknown
        """
        return shutil.get_terminal_size((DEFAULT_SUMMARY_WIDTH, 24)).columns

    def _format_failure_excerpt(self, result: BuildResult, width: int) -> List[str]:
        """
        Format the trailing log lines of a failed build for the summary.

        Produces a header naming the host and the failed step, followed by
        the selected lines. Long lines are wrapped to the given width with a
        hanging indent and lines that look like failure messages are
        highlighted when colour output is enabled.

        Args:
            result: Failed build result with failure lines to show
            width: Terminal width in columns to wrap to

        Returns:
            Formatted lines, empty if there is nothing to show
        """
        if result.success or not result.failure_lines:
            return []

        wrap_width = max(width, MIN_SUMMARY_WIDTH)
        count = len(result.failure_lines)
        plural = "line" if count == 1 else "lines"
        host = ColorManager.colorize(result.host_name, "BOLD")
        marker = ColorManager.colorize("✗", "BRIGHT_RED")

        if result.failed_step:
            step = ColorManager.colorize(f"'{result.failed_step}'", "BRIGHT_YELLOW")
            header = f"{marker} Last {count} {plural} of {step} output for {host}:"
        else:
            header = f"{marker} Last {count} {plural} of output for {host}:"

        lines = [header]
        prefix = ColorManager.colorize(EXCERPT_PREFIX, "DIM")
        continuation = ColorManager.colorize(EXCERPT_CONTINUATION_PREFIX, "DIM")
        body_width = max(wrap_width - len(EXCERPT_CONTINUATION_PREFIX), 1)

        for line in result.failure_lines:
            pieces = textwrap.wrap(
                line,
                width=body_width,
                break_long_words=True,
                break_on_hyphens=False,
            ) or [""]
            highlight = is_failure_line(line)
            for position, piece in enumerate(pieces):
                text = (
                    ColorManager.colorize(piece, "BRIGHT_RED") if highlight else piece
                )
                lines.append((prefix if position == 0 else continuation) + text)

        return lines

    def generate_summary(self, width: Optional[int] = None) -> str:
        """
        Generate formatted summary for stdout output.

        Args:
            width: Terminal width in columns used to wrap the failure
                excerpts; detected from the terminal when not given

        Returns:
            Formatted summary string
        """
        total_time = self.get_total_build_time()
        all_results = list(self.host_results.values())

        if not all_results:
            summary = []
            summary.append(ColorManager.colorize("BUILD SUMMARY", "BOLD"))
            summary.append(f"Total time: {self._format_duration(total_time)}")
            summary.append("")
            summary.append("No builds completed.")
            return "\n".join(summary)

        if width is None:
            width = self._terminal_width()

        # Determine column widths
        host_col_width = max([len(r.host_name) for r in all_results] + [len("Host")])
        status_col_width = max([len("SUCCESS"), len("FAILED")])
        time_col_width = max(
            [len(self._format_duration(r.total_time)) for r in all_results]
            + [len("Time Taken")]
        )

        # Add padding
        host_col_width += 2
        status_col_width += 2
        time_col_width += 2

        total_width = host_col_width + status_col_width + time_col_width + 3

        summary = []

        # Header
        summary.append(
            ColorManager.colorize("BUILD SUMMARY".center(total_width).rstrip(), "BOLD")
        )
        summary.append(
            f"Total time: {self._format_duration(total_time)}".center(
                total_width
            ).rstrip()
        )
        summary.append("")

        # Table Header
        header = (
            f"│{'Host'.center(host_col_width)}│"
            f"{'Status'.center(status_col_width)}│"
            f"{'Time Taken'.center(time_col_width)}│"
        )
        summary.append(
            "┌"
            + "─" * host_col_width
            + "┬"
            + "─" * status_col_width
            + "┬"
            + "─" * time_col_width
            + "┐"
        )
        summary.append(header)
        summary.append(
            "├"
            + "─" * host_col_width
            + "┼"
            + "─" * status_col_width
            + "┼"
            + "─" * time_col_width
            + "┤"
        )

        # Table Rows
        sorted_results = sorted(all_results, key=lambda r: r.host_name)
        for result in sorted_results:
            status = "SUCCESS" if result.success else "FAILED"
            time_str = self._format_duration(result.total_time)
            status_cell = ColorManager.colorize(
                status.ljust(status_col_width - 1),
                ColorManager.get_status_color(status),
            )

            row = (
                f"│ {result.host_name.ljust(host_col_width - 1)}│"
                f" {status_cell}│"
                f" {time_str.rjust(time_col_width - 1)}│"
            )
            summary.append(row)

        # Footer
        summary.append(
            "└"
            + "─" * host_col_width
            + "┴"
            + "─" * status_col_width
            + "┴"
            + "─" * time_col_width
            + "┘"
        )
        summary.append("")

        # Failure excerpts: the tail of the failed step's log per FAILED host
        for result in sorted_results:
            excerpt = self._format_failure_excerpt(result, width)
            if excerpt:
                summary.extend(excerpt)
                summary.append("")

        # Overall stats
        successful = self.get_successful_builds()
        total_builds = len(all_results)
        success_rate = len(successful) / total_builds * 100 if total_builds > 0 else 0
        overall = (
            f"Overall: {len(successful)}/{total_builds} builds successful "
            f"({success_rate:.1f}%)"
        )
        overall_color = (
            "BRIGHT_GREEN" if len(successful) == total_builds else "BRIGHT_RED"
        )
        summary.append(ColorManager.colorize(overall, overall_color))

        return "\n".join(summary)

    def print_summary(self) -> None:
        """Print the build summary to stdout."""
        summary = self.generate_summary()
        print(summary, flush=True)  # Force immediate flush
        logging.info("Build summary printed to stdout")

    def get_statistics_summary(self) -> Dict[str, Any]:
        """
        Get a statistics summary for internal use.

        Returns:
            Dictionary containing summary statistics
        """
        successful = self.get_successful_builds()
        failed = self.get_failed_builds()
        total_builds = len(self.host_results)

        return {
            "total_builds": total_builds,
            "successful_builds": len(successful),
            "failed_builds": len(failed),
            "success_rate": (
                len(successful) / total_builds * 100 if total_builds > 0 else 0
            ),
            "total_time": self.get_total_build_time(),
            "hosts": list(self.host_results.keys()),
        }
