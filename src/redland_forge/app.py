#!/usr/bin/python3
"""
Redland Forge - Main Application

Main application logic for the parallel build monitoring TUI.
"""

import argparse
import contextlib
import getpass
import logging
import os
import re
import time
import traceback
from collections.abc import Callable
from typing import Any

from blessed import Terminal

from .auto_exit_manager import AutoExitManager
from .build_step_detector import detect_failed_step
from .build_summary_collector import BuildSummaryCollector
from .color_manager import set_color_mode
from .config import Config
from .exception_handler import ExceptionHandler, ExceptionSeverity
from .host_visibility_manager import HostVisibilityManager
from .input_handler import InputHandler, NavigationMode
from .layout_manager import LayoutManager
from .parallel_ssh_manager import ParallelSSHManager
from .progress_display_manager import ProgressDisplayManager
from .renderer import Renderer
from .statistics_manager import StatisticsManager
from .version import get_version


def get_build_agent_script_path() -> str | None:
    """Get the path to the build-agent.py script.

    Returns the path to build-agent.py whether in development or installed package.
    """
    import os

    # Try to find build-agent.py in the same directory as this module
    package_dir = os.path.dirname(os.path.abspath(__file__))
    agent_path = os.path.join(package_dir, "build-agent.py")

    if os.path.exists(agent_path):
        return agent_path

    # Fallback: development environment (source tree)
    script_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dev_path = os.path.join(script_dir, "build-agent.py")
    if os.path.exists(dev_path):
        return dev_path

    return None


class BuildTUI:
    """Main TUI application for parallel build monitoring."""

    def __init__(
        self,
        hosts: list[str],
        tarball: str,
        max_concurrent: int | None = None,
        auto_exit_delay: int | None = None,
        auto_exit_enabled: bool | None = None,
        cache_file: str | None = None,
        cache_retention: int | None = None,
        cache_keep_builds: int | None = None,
        cache_enabled: bool | None = None,
        progress_enabled: bool | None = None,
        bindings_languages: list[str] | None = None,
        failure_lines: int | None = None,
    ):
        try:
            logging.debug("Initializing BuildTUI")
            self.hosts = hosts
            self.tarball = tarball

            # Get current user for cache key construction
            self.current_user = getpass.getuser()
            logging.debug(f"Current user: {self.current_user}")

            # Initialize full-screen state
            self.full_screen_mode = False
            self.full_screen_host: str | None = None
            logging.debug("Full-screen state initialized")

            # Initialize menu state
            self.menu_mode = False
            self.menu_selection = 0
            self.menu_options: list[dict[str, Any]] = []
            logging.debug("Menu state initialized")

            # Initialize log scrolling state
            self.scroll_offset = 0  # Lines scrolled up from bottom
            self.max_scroll_offset = 0  # Maximum possible scroll offset
            self.scroll_mode = False  # Whether currently in scroll mode
            logging.debug("Log scrolling state initialized")

            # Validate tarball file exists before proceeding
            if not os.path.exists(tarball):
                raise FileNotFoundError(
                    f"Tarball file not found: {tarball}\n"
                    "Please check the file path and ensure the file exists."
                )
            logging.debug(f"Tarball file validated: {tarball}")

            logging.debug("Initializing blessed terminal")
            self.term = Terminal()
            logging.debug("Blessed terminal initialized successfully")

            # Test terminal properties
            logging.debug(
                f"Terminal width: {self.term.width}, height: {self.term.height}"
            )
            logging.debug(f"Terminal type: {self.term.type}")
            logging.debug(f"Terminal kind: {self.term.kind}")

            failure_lines = (
                failure_lines
                if failure_lines is not None
                else Config.FAILURE_SUMMARY_LINES
            )

            self.ssh_manager = ParallelSSHManager(
                max_concurrent or min(4, len(hosts)),
                bindings_languages=bindings_languages,
                failure_lines=failure_lines,
            )

            # Set build script path using the helper function
            script_path = get_build_agent_script_path()
            if script_path is None:
                raise FileNotFoundError(
                    "Build script not found. Could not locate build-agent.py in"
                    " package."
                )
            logging.debug(f"Resolved build script path: {script_path}")

            # Validate build script exists early; it's required for operation
            if not os.path.isfile(script_path):
                raise FileNotFoundError(
                    f"Build script not found: {script_path}\n"
                    "Expected 'build-agent.py' to exist in the package."
                )
            self.ssh_manager.set_build_script_path(script_path)

            # Initialize managers
            self.statistics_manager = StatisticsManager(hosts)

            # Create step change callback for progress tracking (will be updated
            # after progress_display_manager is initialized)
            self.step_change_callback = None

            self.layout_manager = LayoutManager(
                self.term, hosts, None
            )  # Will be set after progress_display_manager is initialized
            self.input_handler = InputHandler(self.term)
            self.host_visibility_manager = HostVisibilityManager(
                self.term, self.layout_manager, hosts
            )

            # Initialize build summary collector
            self.build_summary_collector = BuildSummaryCollector(
                failure_lines=failure_lines
            )

            # Use command-line parameters if provided, otherwise use config defaults
            auto_exit_delay = (
                auto_exit_delay
                if auto_exit_delay is not None
                else Config.AUTO_EXIT_DELAY_SECONDS
            )
            auto_exit_enabled = (
                auto_exit_enabled
                if auto_exit_enabled is not None
                else Config.AUTO_EXIT_ENABLED
            )

            self.auto_exit_manager = AutoExitManager(
                exit_delay_seconds=auto_exit_delay, enabled=auto_exit_enabled
            )

            # Set up auto-exit callback
            self.auto_exit_manager.set_exit_callback(self._trigger_exit)

            # Set up build start callback for timing tracking
            self.ssh_manager.set_build_start_callback(self._on_build_start)

            # Initialize timing cache if enabled
            self.timing_cache = None
            if cache_enabled is None or cache_enabled:
                cache_file_path = (
                    cache_file if cache_file is not None else Config.TIMING_CACHE_FILE
                )
                cache_retention_days = (
                    cache_retention
                    if cache_retention is not None
                    else Config.TIMING_CACHE_RETENTION_DAYS
                )
                cache_keep_builds_count = (
                    cache_keep_builds
                    if cache_keep_builds is not None
                    else Config.TIMING_CACHE_KEEP_BUILDS
                )

                try:
                    from .build_timing_cache import BuildTimingCache

                    self.timing_cache = BuildTimingCache(
                        cache_file_path=cache_file_path,
                        retention_days=cache_retention_days,
                        keep_builds=cache_keep_builds_count,
                    )
                    logging.debug(
                        f"Timing cache initialized: {cache_file_path}, retention:"
                        f" {cache_retention_days} days, keep builds:"
                        f" {cache_keep_builds_count}"
                    )
                except ImportError as e:
                    logging.warning(f"Failed to import BuildTimingCache: {e}")
                    self.timing_cache = None
            else:
                logging.debug("Timing cache disabled")

            # Initialize progress display manager if timing cache is available
            self.progress_display_manager = None
            if self.timing_cache and (progress_enabled is None or progress_enabled):
                try:
                    self.progress_display_manager = ProgressDisplayManager(
                        self.timing_cache, self._get_cache_key
                    )
                    logging.debug("Progress display manager initialized")
                except Exception as e:
                    logging.warning(f"Failed to initialize ProgressDisplayManager: {e}")
                    self.progress_display_manager = None
            else:
                logging.debug("Progress display manager disabled")

            # Now that progress_display_manager is initialized, set up the step
            # change callback
            self.step_change_callback = self._create_step_change_callback()
            logging.debug(
                f"Created step change callback: {self.step_change_callback is not None}"
            )

            # Update the layout manager with the step change callback
            self.layout_manager.step_change_callback = self.step_change_callback
            logging.debug(
                "Updated layout manager step change callback:"
                f" {self.layout_manager.step_change_callback is not None}"
            )

            # Update the host visibility manager with the step change callback
            self.host_visibility_manager.step_change_callback = (
                self.step_change_callback
            )
            logging.debug(
                "Updated host visibility manager step change callback:"
                f" {self.host_visibility_manager.step_change_callback is not None}"
            )

            # Update existing host sections to use the step change callback
            for host_section in self.layout_manager.host_sections.values():
                host_section.step_change_callback = self.step_change_callback
                logging.debug(
                    f"Updated host section {host_section.hostname} step change"
                    f" callback: {host_section.step_change_callback is not None}"
                )

            # Initialize progress info for all host sections after they're created
            if self.progress_display_manager and hasattr(self, "layout_manager"):
                for host_name in hosts:
                    if host_name in self.layout_manager.host_sections:
                        host_section = self.layout_manager.host_sections[host_name]
                        if hasattr(host_section, "progress_info"):
                            host_section.progress_info = (
                                self.progress_display_manager.get_host_progress_info(
                                    host_name
                                )
                            )
                            logging.debug(
                                f"Initialized progress info for {host_name}:"
                                f" {host_section.progress_info}"
                            )

            # Initialize renderer with auto-exit manager
            self.renderer = Renderer(
                self.term, self.statistics_manager, self.auto_exit_manager
            )

            self.host_sections: dict[str, Any] = {}
            self.running = True
            self.focused_host = 0

            logging.debug("Setting up layout")
            self.setup_layout()
            logging.debug("BuildTUI initialization completed successfully")
        except FileNotFoundError:
            # Re-raise FileNotFoundError without logging traceback
            raise
        except Exception as e:
            logging.error(f"Error in BuildTUI.__init__: {e}")
            logging.error("Full traceback:")
            logging.error(traceback.format_exc())
            print(f"Error in BuildTUI.__init__: {e}")
            print("Full traceback:")
            traceback.print_exc()
            raise

    def _create_step_change_callback(self) -> Callable[[str, str], None]:
        """Create the step change callback function."""
        logging.debug("Creating step change callback function")

        def step_change_callback(host_name: str, step: str) -> None:
            """Callback for when build steps change on a host."""
            logging.debug(f"Step change callback called for {host_name}: {step}")

            if self.progress_display_manager:
                self.progress_display_manager.update_build_step(host_name, step)
                logging.debug(f"Updated build step for {host_name}: {step}")
            else:
                logging.debug(f"No progress display manager available for {host_name}")

            # Also update the host section's progress info
            if (
                hasattr(self, "host_visibility_manager")
                and self.host_visibility_manager
            ):
                if host_name in self.host_visibility_manager.host_sections:
                    host_section = self.host_visibility_manager.host_sections[host_name]
                    if hasattr(host_section, "progress_info"):
                        host_section.progress_info = (
                            self.progress_display_manager.get_host_progress_info(
                                host_name
                            )
                            if self.progress_display_manager
                            else {}
                        )
                        logging.debug(
                            f"Updated progress info for {host_name}:"
                            f" {host_section.progress_info}"
                        )
                else:
                    logging.debug(
                        f"Host {host_name} not found in host visibility manager host"
                        " sections"
                    )
            else:
                logging.debug("No host visibility manager available")

        logging.debug(
            f"Step change callback function created: {step_change_callback is not None}"
        )
        return step_change_callback

    def _get_cache_key(self, host_name: str) -> str:
        """
        Get the proper cache key for a host in user@hostname format.

        Args:
            host_name: Host name as provided (may or may not include username)

        Returns:
            Cache key in user@hostname format
        """
        # If host_name already contains @, return as-is
        if "@" in host_name:
            return host_name
        # Otherwise, prepend current user
        return f"{self.current_user}@{host_name}"

    def _trigger_exit(self) -> None:
        """Trigger application exit (called by auto-exit manager)."""
        logging.info("Auto-exit triggered, setting running to False")
        # Small delay to ensure cleanup happens properly
        time.sleep(0.1)
        self.running = False

    def _on_build_start(self, host_name: str) -> None:
        """Called when a build starts on a specific host."""
        logging.debug(f"Build started for {host_name}, starting timing tracking")
        self.build_summary_collector.start_build_tracking(host_name)

        # Start progress tracking if enabled
        if self.progress_display_manager:
            self.progress_display_manager.start_build_tracking(host_name)
            logging.debug(f"Started progress tracking for {host_name}")

            # Update the host section's progress info
            if (
                hasattr(self, "layout_manager")
                and self.layout_manager
                and host_name in self.layout_manager.host_sections
            ):
                host_section = self.layout_manager.host_sections[host_name]
                if hasattr(host_section, "progress_info"):
                    host_section.progress_info = (
                        self.progress_display_manager.get_host_progress_info(host_name)
                    )
                    logging.debug(
                        f"Updated initial progress info for {host_name}:"
                        f" {host_section.progress_info}"
                    )

    def _extract_build_timing(self, output_lines: list[str]) -> dict[str, float]:
        """
        Extract build timing data from output lines.

        Args:
            output_lines: List of output lines from the build

        Returns:
            Dictionary with timing data:
            {"configure": float, "make": float, "make_check": float}
        """
        timing_data = {}

        for line in output_lines:
            line = line.strip()
            # Look for timing patterns like "configure succeeded (8.0 secs)"
            if "configure succeeded" in line and "secs" in line:
                try:
                    # Extract time from "(8.0 secs)" format
                    time_match = re.search(r"\(([\d.]+)\s*secs?\)", line)
                    if time_match:
                        timing_data["configure"] = float(time_match.group(1))
                except (ValueError, AttributeError):
                    pass
            elif "make succeeded" in line and "secs" in line and "check" not in line:
                try:
                    time_match = re.search(r"\(([\d.]+)\s*secs?\)", line)
                    if time_match:
                        timing_data["make"] = float(time_match.group(1))
                except (ValueError, AttributeError):
                    pass
            elif "make check succeeded" in line and "secs" in line:
                try:
                    time_match = re.search(r"\(([\d.]+)\s*secs?\)", line)
                    if time_match:
                        timing_data["make_check"] = float(time_match.group(1))
                except (ValueError, AttributeError):
                    pass

        return timing_data

    def setup_layout(self) -> None:
        """Calculate and create host sections using LayoutManager."""
        try:
            logging.debug(
                f"Setting up layout for {len(self.hosts)} hosts on terminal"
                f" {self.term.width}x{self.term.height}"
            )

            # Use LayoutManager to setup layout
            self.host_sections = self.layout_manager.setup_layout()

            logging.debug(
                f"Layout setup completed: {len(self.host_sections)} host sections"
                " created"
            )
        except Exception as e:
            logging.error(f"Error in setup_layout: {e}")
            logging.error("Full traceback:")
            logging.error(traceback.format_exc())
            print(f"Error in setup_layout: {e}")
            print("Full traceback:")
            traceback.print_exc()
            raise

    def render(self) -> None:
        """Render the entire UI."""
        try:
            # Check for updates
            has_updates = False

            # Check for updates
            for host, section in self.host_sections.items():
                if host in self.ssh_manager.results:
                    result = self.ssh_manager.results[host]
                    old_status = section.status

                    section.update_status(result["status"])

                    # Add new output lines using processed_lines counter
                    new_lines = result["output"][section.processed_lines :]
                    if new_lines:
                        logging.debug(
                            f"Processing {len(new_lines)} new lines for {host}"
                        )
                        for line in new_lines:
                            logging.debug(f"Adding line to {host}: '{line.strip()}'")
                            section.add_output(line)
                            section.processed_lines += 1
                            has_updates = True

                            # Update current step based on new output lines
                    for line in new_lines:
                        # Debug: log the line being processed for step detection
                        logging.debug(f"Step detection for {host}: '{line.strip()}'")

                        # Use the new step detection method
                        section.detect_step_from_output(line)

                        # Log state after step detection for debugging
                        if (
                            "make check" in line
                            or "make succeeded" in line
                            or "configure" in line
                        ):
                            logging.info(
                                f"After step detection for {host}:"
                                f" current_step='{section.current_step}' from line:"
                                f" '{line.strip()}'"
                            )

                    # Check if status changed
                    if old_status != section.status:
                        has_updates = True

                    # Check if host visibility should change due to timeout
                    if result["status"] in ["SUCCESS", "FAILED"]:
                        time_since_update = time.time() - section.last_update
                        # If host is about to be hidden (or just was hidden),
                        # trigger update
                        timeout_window = Config.HOST_VISIBILITY_TIMEOUT_WINDOW_SECONDS
                        timeout_threshold = Config.HOST_VISIBILITY_TIMEOUT_SECONDS
                        if (
                            (timeout_threshold - timeout_window)
                            <= time_since_update
                            <= (timeout_threshold + timeout_window)
                        ):
                            has_updates = True
                            logging.debug(
                                f"Host {host} timeout visibility change detected,"
                                " triggering render"
                            )
                else:
                    # Check if this host just started
                    if section.status == "IDLE":
                        has_updates = True

            # Debug logging for render state
            logging.debug(
                f"Render state: full_screen_mode={self.full_screen_mode},"
                f" full_screen_host={self.full_screen_host}, menu_mode={self.menu_mode}"
            )

            # Update scroll limits if in full-screen mode
            if self.full_screen_mode and self.full_screen_host:
                if self.full_screen_host in self.ssh_manager.results:
                    result = self.ssh_manager.results[self.full_screen_host]
                    if "output" in result:
                        self._update_scroll_limits(result["output"])
                        logging.debug(
                            f"Updated scroll limits for {self.full_screen_host}:"
                            f" output_lines={len(result['output'])}"
                        )
                    else:
                        logging.debug(f"No output found for {self.full_screen_host}")
                else:
                    logging.debug(f"No results found for {self.full_screen_host}")

            # Use the renderer to handle all UI rendering
            self.renderer.render_full_ui(
                self.tarball,
                self.host_sections,
                self.ssh_manager.results,
                self.ssh_manager.connection_queue,
                self.ssh_manager.active_connections,
                has_updates,
                full_screen_mode=self.full_screen_mode,
                full_screen_host=self.full_screen_host,
                menu_mode=self.menu_mode,
                menu_options=self.menu_options,
                menu_selection=self.menu_selection,
                focused_host=(
                    self.hosts[self.focused_host]
                    if self.focused_host < len(self.hosts)
                    else None
                ),
                scroll_offset=self.scroll_offset,
                scroll_mode=self.scroll_mode,
                max_scroll_offset=self.max_scroll_offset,
            )

        except Exception as e:
            # Fallback to simple output if blessed fails
            print(f"TUI Error: {e}")
            print("Full traceback:")
            traceback.print_exc()
            print("Falling back to simple output mode...")
            self._simple_output_mode()

    def _simple_output_mode(self) -> None:
        """Fallback simple output mode when blessed fails."""
        print("\n" + "=" * 80)
        print(f"{Config.APP_NAME} - Simple Output Mode")
        print("=" * 80)

        for host in self.hosts:
            status = "IDLE"
            if host in self.ssh_manager.results:
                status = self.ssh_manager.results[host]["status"]

            print(f"{host}: {status}")

            if host in self.ssh_manager.results:
                result = self.ssh_manager.results[host]
                for line in result["output"][-5:]:  # Show last 5 lines
                    print(f"  {line}")
            print()

    def _on_quit(self) -> None:
        """Handle quit request."""
        self.running = False

    def _on_navigate_up(self) -> None:
        """Handle up navigation."""
        logging.debug(
            f"UP navigation called, current focused_host: {self.focused_host}"
        )
        self.focused_host = max(0, self.focused_host - 1)
        logging.debug(f"UP navigation completed, new focused_host: {self.focused_host}")

    def _on_navigate_down(self) -> None:
        """Handle down navigation."""
        logging.debug(
            f"DOWN navigation called, current focused_host: {self.focused_host}"
        )
        self.focused_host = min(len(self.host_sections) - 1, self.focused_host + 1)
        logging.debug(
            f"DOWN navigation completed, new focused_host: {self.focused_host}"
        )

    def _on_show_help(self) -> None:
        """Handle help request."""
        self.show_help()

    def _on_navigate_left(self) -> None:
        """Handle left navigation between all hosts."""
        # Navigate to previous host (including completed ones)
        self.focused_host = (self.focused_host - 1) % len(self.hosts)

    def _on_navigate_right(self) -> None:
        """Handle right navigation between all hosts."""
        # Navigate to next host (including completed ones)
        self.focused_host = (self.focused_host + 1) % len(self.hosts)

    def _on_menu_navigate_up(self) -> None:
        """Handle up navigation in menu mode."""
        if self.menu_mode and self.menu_options:
            self.menu_selection = (self.menu_selection - 1) % len(self.menu_options)
            logging.debug(f"Menu selection moved up to {self.menu_selection}")

    def _on_menu_navigate_down(self) -> None:
        """Handle down navigation in menu mode."""
        if self.menu_mode and self.menu_options:
            self.menu_selection = (self.menu_selection + 1) % len(self.menu_options)
            logging.debug(f"Menu selection moved down to {self.menu_selection}")

    def _on_menu_select(self) -> None:
        """Handle menu selection (ENTER key in menu mode)."""
        if not self.menu_mode or not self.menu_options:
            return

        selected_option = self.menu_options[self.menu_selection]
        logging.debug(f"Menu option selected: {selected_option}")

        if selected_option["type"] == "host":
            # Select the host and exit menu
            self.focused_host = selected_option["index"]
            self.menu_mode = False
            self.menu_selection = 0
            self.input_handler.set_navigation_mode(NavigationMode.HOST_NAVIGATION)
            logging.debug(f"Selected host: {selected_option['host']}")

        elif selected_option["type"] == "action":
            if selected_option["action"] == "show_help":
                self.show_help()
            elif selected_option["action"] == "quit":
                self._on_quit()

    def _on_toggle_fullscreen(self) -> None:
        """Handle full-screen toggle for current host."""
        if self.full_screen_mode:
            # Exit full-screen mode
            self.full_screen_mode = False
            self.full_screen_host = None
            self.scroll_offset = 0  # Reset scroll when exiting full-screen
            self.scroll_mode = False  # Exit scroll mode
            logging.debug(f"Exited full-screen mode for host {self.focused_host}")
        else:
            # Enter full-screen mode
            self.full_screen_mode = True
            self.full_screen_host = self.hosts[
                self.focused_host
            ]  # Get actual host name, not index
            self.scroll_offset = 0  # Start at bottom (latest output)
            self.scroll_mode = False  # Start in auto-scroll mode
            logging.debug(
                f"Entered full-screen mode for host {self.full_screen_host},"
                f" scroll_offset={self.scroll_offset}, scroll_mode={self.scroll_mode}"
            )

        # Update input handler navigation mode
        if self.full_screen_mode:
            self.input_handler.set_navigation_mode(NavigationMode.FULL_SCREEN)
        elif self.menu_mode:
            self.input_handler.set_navigation_mode(NavigationMode.MENU)
        else:
            self.input_handler.set_navigation_mode(NavigationMode.HOST_NAVIGATION)

    def _on_escape(self) -> None:
        """Handle escape key press."""
        if self.full_screen_mode:
            # Exit full-screen mode
            self.full_screen_mode = False
            self.full_screen_host = None
            self.scroll_offset = 0  # Reset scroll when exiting full-screen
            self.scroll_mode = False  # Exit scroll mode
            self.input_handler.set_navigation_mode(NavigationMode.HOST_NAVIGATION)
            logging.debug("Exited full-screen mode via escape key")
        elif self.menu_mode:
            # Exit menu mode
            self.menu_mode = False
            self.menu_selection = 0
            self.input_handler.set_navigation_mode(NavigationMode.HOST_NAVIGATION)
            logging.debug("Exited menu mode via escape key")
        else:
            logging.debug("Escape key pressed (no action in current mode)")

    def _on_toggle_menu(self) -> None:
        """Handle menu toggle."""
        if self.menu_mode:
            # Exit menu mode
            self.menu_mode = False
            self.menu_selection = 0
            self.input_handler.set_navigation_mode(NavigationMode.HOST_NAVIGATION)
            logging.debug("Exited menu mode")
        else:
            # Enter menu mode
            self.menu_mode = True
            self.menu_selection = 0
            self._build_menu_options()
            self.input_handler.set_navigation_mode(NavigationMode.MENU)
            logging.debug("Entered menu mode")

    def _on_page_up(self) -> None:
        """Handle page up for log scrolling."""
        if self.full_screen_mode and self.full_screen_host:
            # Calculate page size (terminal height minus header/footer)
            page_size = (
                self.term.height - 8
            )  # Leave room for header/footer (same as renderer)
            self.scroll_offset = min(
                self.scroll_offset + page_size, self.max_scroll_offset
            )
            self.scroll_mode = True  # Enter manual scroll mode
            logging.debug(
                f"Page up: scroll_offset={self.scroll_offset},"
                f" max={self.max_scroll_offset}"
            )
        else:
            logging.debug("Page up requested but not in full-screen mode")

    def _on_page_down(self) -> None:
        """Handle page down for log scrolling."""
        if self.full_screen_mode and self.full_screen_host:
            # Calculate page size (terminal height minus header/footer)
            page_size = (
                self.term.height - 8
            )  # Leave room for header/footer (same as renderer)
            self.scroll_offset = max(self.scroll_offset - page_size, 0)
            if self.scroll_offset == 0:
                self.scroll_mode = False  # Back to auto-scroll mode
            logging.debug(
                f"Page down: scroll_offset={self.scroll_offset},"
                f" scroll_mode={self.scroll_mode}"
            )
        else:
            logging.debug("Page down requested but not in full-screen mode")

    def _on_line_up(self) -> None:
        """Handle line up for log scrolling."""
        if self.full_screen_mode and self.full_screen_host:
            # Scroll up by one line
            self.scroll_offset = min(self.scroll_offset + 1, self.max_scroll_offset)
            self.scroll_mode = True  # Enter manual scroll mode
            logging.debug(
                f"Line up: scroll_offset={self.scroll_offset},"
                f" max={self.max_scroll_offset}"
            )
        else:
            logging.debug("Line up requested but not in full-screen mode")

    def _on_line_down(self) -> None:
        """Handle line down for log scrolling."""
        if self.full_screen_mode and self.full_screen_host:
            # Scroll down by one line
            self.scroll_offset = max(self.scroll_offset - 1, 0)
            if self.scroll_offset == 0:
                self.scroll_mode = False  # Back to auto-scroll mode
            logging.debug(
                f"Line down: scroll_offset={self.scroll_offset},"
                f" scroll_mode={self.scroll_mode}"
            )
        else:
            logging.debug("Line down requested but not in full-screen mode")

    def _on_home(self) -> None:
        """Handle home key for log navigation."""
        if self.full_screen_mode and self.full_screen_host:
            self.scroll_offset = self.max_scroll_offset  # Jump to beginning of log
            self.scroll_mode = True  # Enter manual scroll mode
            logging.debug(
                f"Home: scroll_offset={self.scroll_offset} (beginning of log)"
            )
        else:
            logging.debug("Home key pressed but not in full-screen mode")

    def _on_end(self) -> None:
        """Handle end key for log navigation."""
        if self.full_screen_mode and self.full_screen_host:
            self.scroll_offset = 0  # Jump to end (latest output)
            self.scroll_mode = False  # Back to auto-scroll mode
            logging.debug("End: scroll_offset=0 (latest output)")
        else:
            logging.debug("End key pressed but not in full-screen mode")

    def _update_scroll_limits(self, log_lines: list[str]) -> None:
        """Update scroll limits based on available log content."""
        if log_lines:
            # Use same height calculation as renderer (8 lines for header, info, footer)
            available_height = self.term.height - 8
            self.max_scroll_offset = max(0, len(log_lines) - available_height)
            # Ensure current scroll offset is within bounds
            self.scroll_offset = min(self.scroll_offset, self.max_scroll_offset)
            logging.debug(
                f"Updated scroll limits: log_lines={len(log_lines)},"
                f" term_height={self.term.height}, available_height={available_height},"
                f" max_offset={self.max_scroll_offset}, current={self.scroll_offset}"
            )
        else:
            self.max_scroll_offset = 0
            self.scroll_offset = 0
            logging.debug("Updated scroll limits: no log lines available")

    def show_help(self) -> None:
        """Show help screen as an overlay."""
        # Exit menu mode to show help
        self.menu_mode = False
        self.menu_selection = 0
        self.input_handler.set_navigation_mode(NavigationMode.HOST_NAVIGATION)

        try:
            # Calculate help box dimensions
            help_width = 70
            help_height = 20

            # Ensure we don't go off-screen
            if help_width > self.term.width:
                help_width = self.term.width - 4
            if help_height > self.term.height:
                help_height = self.term.height - 4

            # Center the help box
            start_x = max(2, (self.term.width - help_width) // 2)
            start_y = max(2, (self.term.height - help_height) // 2)

            logging.debug(
                f"Drawing help overlay at ({start_x}, {start_y}) with size"
                f" {help_width}x{help_height}"
            )

            # Clear the area first, then draw help overlay
            self._clear_help_area(start_x, start_y, help_width, help_height)
            self._draw_positioned_help_overlay(
                start_x, start_y, help_width, help_height
            )

            # Wait for key press
            with self.term.cbreak():
                key = self.term.inkey()
                logging.debug(f"Help screen closed with key: {key}")

        except (EOFError, KeyboardInterrupt):
            logging.debug("Help screen interrupted")
        except Exception as e:
            logging.error(f"Error in help screen: {e}")
            # Fallback to simple help
            print("\n" + "=" * 60)
            print(Config.HELP_TITLE)
            print("=" * 60)
            print("Navigation: UP/DOWN, LEFT/RIGHT, TAB, ENTER, ESC")
            print("Help: h, Quit: q")
            print("Press any key to continue...")
            print("=" * 60)
            with contextlib.suppress(EOFError, KeyboardInterrupt):
                input()
        finally:
            # The overlay drew over the frame, so repaint everything next render
            logging.debug("Help screen closed, restoring display")
            if hasattr(self, "renderer"):
                self.renderer.invalidate()

    def _draw_positioned_help_overlay(
        self, start_x: int, start_y: int, width: int, height: int
    ) -> None:
        """Draw a help overlay using blessed positioning without causing scrolling."""
        try:
            # Help content lines
            help_lines = [
                "Navigation:",
                "  UP/DOWN    - Navigate between hosts",
                "  LEFT/RIGHT - Navigate between all hosts",
                "  TAB        - Open/close menu",
                "  ENTER      - Toggle full-screen mode",
                "  ESC        - Exit full-screen or menu",
                "",
                "Menu Options:",
                "  - Host selection",
                "  - Show help",
                "  - Quit application",
                "",
                "Other Controls:",
                "  h          - Show this help",
                "  q          - Quit application",
                "",
                "Press any key to continue...",
            ]

            # Draw top border
            with self.term.location(start_x, start_y):
                print(
                    self.term.bright_blue
                    + "┌"
                    + "─" * (width - 2)
                    + "┐"
                    + self.term.normal
                )

            # Draw title line
            title = f" {Config.HELP_TITLE} "
            title_padding = max(0, (width - len(title)) // 2)
            title_line = (
                "│"
                + " " * title_padding
                + title
                + " " * max(0, width - len(title) - title_padding - 2)
                + "│"
            )
            with self.term.location(start_x, start_y + 1):
                print(self.term.bright_blue + title_line + self.term.normal)

            # Draw separator line
            separator = "├" + "─" * (width - 2) + "┤"
            with self.term.location(start_x, start_y + 2):
                print(self.term.bright_blue + separator + self.term.normal)

            # Draw help content
            for i, line in enumerate(help_lines):
                if i + 3 < height - 1:  # Leave room for bottom border
                    # Pad line to fit width
                    padded_line = line.ljust(width - 4)
                    content_line = "│ " + padded_line + " │"
                    with self.term.location(start_x, start_y + 3 + i):
                        print(self.term.bright_blue + content_line + self.term.normal)

            # Draw bottom border
            bottom_border = "└" + "─" * (width - 2) + "┘"
            with self.term.location(start_x, start_y + height - 1):
                print(self.term.bright_blue + bottom_border + self.term.normal)

        except Exception as e:
            logging.error(f"Error drawing positioned help overlay: {e}")
            # Fallback to simple help if overlay fails
            print("\n" + "=" * 60)
            print(Config.HELP_TITLE)
            print("=" * 60)
            print("Navigation: UP/DOWN, LEFT/RIGHT, TAB, ENTER, ESC")
            print("Help: h, Quit: q")
            print("Press any key to continue...")
            print("=" * 60)

    def _draw_simple_help_overlay(
        self, left_padding: int, top_padding: int, width: int, height: int
    ) -> None:
        """Draw a simple help overlay using print statements with padding."""
        try:
            # Top padding
            for _ in range(top_padding):
                print()

            # Top border
            top_border = " " * left_padding + "┌" + "─" * (width - 2) + "┐"
            print(self.term.bright_blue + top_border + self.term.normal)

            # Title line
            title = f" {Config.HELP_TITLE} "
            title_padding = max(0, (width - len(title)) // 2)
            title_line = (
                " " * left_padding
                + "│"
                + " " * title_padding
                + title
                + " " * max(0, width - len(title) - title_padding - 2)
                + "│"
            )
            print(self.term.bright_blue + title_line + self.term.normal)

            # Separator line
            separator = " " * left_padding + "├" + "─" * (width - 2) + "┤"
            print(self.term.bright_blue + separator + self.term.normal)

            # Help content lines
            help_lines = [
                "Navigation:",
                "  UP/DOWN    - Navigate between hosts",
                "  LEFT/RIGHT - Navigate between all hosts",
                "  TAB        - Open/close menu",
                "  ENTER      - Toggle full-screen mode",
                "  ESC        - Exit full-screen or menu",
                "",
                "Menu Options:",
                "  - Host selection",
                "  - Show help",
                "  - Quit application",
                "",
                "Other Controls:",
                "  h          - Show this help",
                "  q          - Quit application",
                "",
                "Press any key to continue...",
            ]

            # Draw help content
            for i, line in enumerate(help_lines):
                if i + 3 < height - 1:  # Leave room for bottom border
                    # Pad line to fit width
                    padded_line = line.ljust(width - 2)
                    content_line = " " * left_padding + "│ " + padded_line + " │"
                    print(self.term.bright_blue + content_line + self.term.normal)

            # Bottom border
            bottom_border = " " * left_padding + "└" + "─" * (width - 2) + "┘"
            print(self.term.bright_blue + bottom_border + self.term.normal)

            # Bottom padding
            for _ in range(top_padding):
                print()

        except Exception as e:
            logging.error(f"Error drawing simple help overlay: {e}")
            # Fallback to simple help if overlay fails
            print("\n" + "=" * 60)
            print(Config.HELP_TITLE)
            print("=" * 60)
            print("Navigation: UP/DOWN, LEFT/RIGHT, TAB, ENTER, ESC")
            print("Help: h, Quit: q")
            print("Press any key to continue...")
            print("=" * 60)

    def _clear_help_area(
        self, start_x: int, start_y: int, width: int, height: int
    ) -> None:
        """Clear the area where the help overlay will be drawn."""
        try:
            for y in range(start_y, start_y + height):
                # Clear each line in the help area by printing spaces
                with self.term.location(start_x, y):
                    print(" " * width)
        except Exception as e:
            logging.error(f"Error clearing help area: {e}")

    def _draw_help_overlay(
        self, start_x: int, start_y: int, width: int, height: int
    ) -> None:
        """Draw a bordered help overlay box."""
        try:
            # Ensure we're within terminal bounds
            if (
                start_x < 0
                or start_y < 0
                or start_x + width > self.term.width
                or start_y + height > self.term.height
            ):
                logging.warning(
                    f"Help overlay would be off-screen: ({start_x}, {start_y})"
                    f" {width}x{height}"
                )
                return

            # Draw top border
            top_border = "┌" + "─" * (width - 2) + "┐"
            with self.term.location(start_x, start_y):
                print(self.term.bright_blue + top_border + self.term.normal)

            # Draw title line
            title = f" {Config.HELP_TITLE} "
            title_padding = max(0, (width - len(title)) // 2)
            title_line = (
                "│"
                + " " * title_padding
                + title
                + " " * max(0, width - len(title) - title_padding - 2)
                + "│"
            )
            with self.term.location(start_x, start_y + 1):
                print(self.term.bright_blue + title_line + self.term.normal)

            # Draw separator line
            separator = "├" + "─" * (width - 2) + "┤"
            with self.term.location(start_x, start_y + 2):
                print(self.term.bright_blue + separator + self.term.normal)

            # Help content lines
            help_lines = [
                "Navigation:",
                "  UP/DOWN    - Navigate between hosts",
                "  LEFT/RIGHT - Navigate between all hosts",
                "  TAB        - Open/close menu",
                "  ENTER      - Toggle full-screen mode",
                "  ESC        - Exit full-screen or menu",
                "",
                "Menu Options:",
                "  - Host selection",
                "  - Show help",
                "  - Quit application",
                "",
                "Other Controls:",
                "  h          - Show this help",
                "  q          - Quit application",
                "",
                "Press any key to continue...",
            ]

            # Draw help content
            for i, line in enumerate(help_lines):
                if i + 3 < height - 1:  # Leave room for bottom border
                    # Pad line to fit width
                    padded_line = line.ljust(width - 2)
                    content_line = "│ " + padded_line + " │"
                    with self.term.location(start_x, start_y + 3 + i):
                        print(self.term.bright_blue + content_line + self.term.normal)

            # Draw bottom border
            bottom_border = "└" + "─" * (width - 2) + "┘"
            with self.term.location(start_x, start_y + height - 1):
                print(self.term.bright_blue + bottom_border + self.term.normal)

        except Exception as e:
            logging.error(f"Error drawing help overlay: {e}")
            # Fallback to simple help if overlay fails
            print("\n" + "=" * 60)
            print(Config.HELP_TITLE)
            print("=" * 60)
            print("Navigation: UP/DOWN, LEFT/RIGHT, TAB, ENTER, ESC")
            print("Help: h, Quit: q")
            print("Press any key to continue...")
            print("=" * 60)

    def _build_menu_options(self) -> None:
        """Build the list of menu options based on current state."""
        self.menu_options = []

        # Add host-related options
        for i, host in enumerate(self.hosts):
            status = "IDLE"
            if host in self.ssh_manager.results:
                status = self.ssh_manager.results[host]["status"]

            # Add host selection option
            self.menu_options.append(
                {
                    "type": "host",
                    "host": host,
                    "index": i,
                    "text": f"Host: {host} ({status})",
                    "action": "select_host",
                }
            )

        # Add separator
        self.menu_options.append({"type": "separator", "text": "─" * 40})

        # Add action options
        self.menu_options.append(
            {"type": "action", "text": "Show Help", "action": "show_help"}
        )

        self.menu_options.append(
            {"type": "action", "text": "Quit Application", "action": "quit"}
        )

        logging.debug(f"Built menu with {len(self.menu_options)} options")

    def _handle_input_key(self, key: Any) -> None:
        """Handle a single key press using the InputHandler."""
        logging.debug(
            f"Handling key: {key} (menu_mode={self.menu_mode},"
            f" full_screen_mode={self.full_screen_mode})"
        )

        # Choose the appropriate navigation callbacks based on current mode
        if self.menu_mode:
            # In menu mode, use menu navigation callbacks
            on_navigate_up = self._on_menu_navigate_up
            on_navigate_down = self._on_menu_navigate_down
            logging.debug("Using menu navigation callbacks")
        elif self.full_screen_mode:
            # In full-screen mode, use line scroll callbacks
            on_navigate_up = self._on_line_up
            on_navigate_down = self._on_line_down
            logging.debug("Using line scroll callbacks")
        else:
            # In normal mode, use host navigation callbacks
            on_navigate_up = self._on_navigate_up
            on_navigate_down = self._on_navigate_down
            logging.debug("Using host navigation callbacks")

        self.input_handler._handle_key(
            key,
            on_quit=self._on_quit,
            on_navigate_up=on_navigate_up,
            on_navigate_down=on_navigate_down,
            on_show_help=self._on_show_help,
            on_navigate_left=self._on_navigate_left,
            on_navigate_right=self._on_navigate_right,
            on_toggle_fullscreen=self._on_toggle_fullscreen,
            on_escape=self._on_escape,
            on_toggle_menu=self._on_toggle_menu,
            on_menu_select=self._on_menu_select,
            on_page_up=self._on_page_up,
            on_page_down=self._on_page_down,
            on_home=self._on_home,
            on_end=self._on_end,
        )

        # Key presses change what is shown, so render on the next loop pass
        self.renderer.request_render()

    def run(self) -> None:
        """Main UI loop."""
        try:
            with self.term.fullscreen(), self.term.hidden_cursor():
                # Add ALL hosts to the queue (not just visible ones)
                logging.debug(f"Adding all {len(self.hosts)} hosts to build queue")
                for host in self.hosts:
                    self.ssh_manager.add_host(host, self.tarball)

                # Start initial builds up to concurrency limit
                self.ssh_manager.start_builds()

                # Set terminal to cbreak mode once at the start
                with self.term.cbreak():
                    # Main loop
                    while self.running:
                        try:
                            # Handle input with non-blocking check
                            key = self.term.inkey(timeout=0.05)
                            if key:
                                self._handle_input_key(key)

                            # Start new builds if slots are available
                            self.ssh_manager.start_builds()

                            # Update host visibility - hide completed hosts and
                            # show new ones
                            self._update_host_visibility()

                            # Continuously update progress info for all active builds
                            self._update_progress_info()

                            # Check for build completion and trigger auto-exit if
                            # needed
                            self._check_build_completion()

                            # Render UI
                            self.render()

                            # Small delay to limit CPU usage and reduce flickering
                            time.sleep(0.05)  # Reduced delay for more responsive input
                        except Exception as e:
                            exception_results = ExceptionHandler.handle_exception(
                                e, "Main application loop error", show_user=True
                            )
                            summary = ExceptionHandler.format_exception_summary(
                                exception_results
                            )
                            print(f"\n{summary}")
                            if (
                                exception_results["severity"]
                                == ExceptionSeverity.CRITICAL
                            ):
                                print("Full traceback:")
                                traceback.print_exc()
                                # Don't break - let the loop exit naturally so
                                # cleanup happens properly
                                self.running = False

        except KeyboardInterrupt:
            print("\nBuild interrupted by user")
        except Exception as e:
            exception_results = ExceptionHandler.handle_exception(
                e, "Application run method error", show_user=True
            )
            print(f"\n{ExceptionHandler.format_exception_summary(exception_results)}")
            print("Full traceback:")
            traceback.print_exc()
        finally:
            # Clean up
            try:
                # Clean up managers first
                if hasattr(self, "auto_exit_manager"):
                    self.auto_exit_manager.cleanup()

                if (
                    hasattr(self, "progress_display_manager")
                    and self.progress_display_manager
                ):
                    self.progress_display_manager.cleanup()

                # Exit fullscreen mode FIRST to return to normal terminal
                print(self.term.normal_cursor(), flush=True)
                print(self.term.exit_fullscreen(), flush=True)

                # Small delay to ensure terminal mode switch is complete
                time.sleep(0.1)

                # NOW print build summary in normal terminal mode
                if hasattr(self, "build_summary_collector"):
                    print()  # Extra newline for separation
                    self.build_summary_collector.print_summary()
                    # Force flush to ensure summary is displayed before app exits
                    import sys

                    sys.stdout.flush()
            except Exception as e:
                logging.error(f"Error during cleanup: {e}")
                print(f"Error during cleanup: {e}")

    def _update_host_visibility(self) -> None:
        """Update which hosts are visible using HostVisibilityManager."""
        # Update host visibility using the manager
        self.host_visibility_manager.update_host_visibility(
            self.ssh_manager.results,
            self.ssh_manager.connection_queue,
            self.ssh_manager.active_connections,
        )

        # Update our host_sections reference to match the manager's state
        self.host_sections = self.host_visibility_manager.get_host_sections()

    def _check_build_completion(self) -> None:
        """Check for build completion and trigger auto-exit if needed."""
        # Check if any new builds have completed
        current_results = self.ssh_manager.get_results()

        for host_name, result in current_results.items():
            # Check if this is a newly completed build
            if result["status"] in ["SUCCESS", "FAILED"]:
                # Check if we already have a result for this host
                existing_result = self.build_summary_collector.get_build_result(
                    host_name
                )
                if existing_result is None:
                    # This is a new completion, record it
                    success = result["status"] == "SUCCESS"
                    error_message = None
                    failed_step: str | None = None
                    failed_step_output: list[str] = []

                    # Try to extract error message from output
                    if not success and result.get("output"):
                        # Look for error messages in the output
                        output_lines = result["output"]
                        for line in reversed(output_lines):  # Start from end
                            if (
                                line.startswith("✗")
                                or "error" in line.lower()
                                or "failed" in line.lower()
                            ):
                                error_message = line.strip()
                                break

                        # Attribute the failure to the build step that was
                        # running, and keep only that step's output for the
                        # summary excerpt
                        failed_step, step_start = detect_failed_step(output_lines)
                        section = self.host_sections.get(host_name)
                        if failed_step is None and section and section.current_step:
                            failed_step = section.current_step
                        failed_step_output = list(output_lines[step_start:])

                    # Calculate total time before stopping tracking
                    total_time = None
                    start_time = self.build_summary_collector.host_start_times.get(
                        host_name
                    )
                    if start_time is not None:
                        total_time = time.time() - start_time

                    # Extract timing data from build output
                    timing_data = self._extract_build_timing(result.get("output", []))

                    # Record the build result with calculated total time
                    self.build_summary_collector.record_build_result(
                        host_name=host_name,
                        success=success,
                        error_message=error_message,
                        total_time=total_time,
                        failed_step=failed_step,
                        output_lines=failed_step_output,
                    )

                    # Record timing data in cache if available
                    if self.timing_cache and timing_data:
                        try:
                            # Get proper cache key in user@hostname format
                            cache_key = self._get_cache_key(host_name)
                            self.timing_cache.record_build_timing(
                                host_name=cache_key,
                                configure_time=timing_data.get("configure", 0.0),
                                make_time=timing_data.get("make", 0.0),
                                make_check_time=timing_data.get("make_check", 0.0),
                                total_time=total_time or 0.0,
                                success=success,
                            )
                            logging.debug(
                                f"Recorded timing data for {cache_key} (original:"
                                f" {host_name}): {timing_data}"
                            )
                        except Exception as e:
                            logging.warning(
                                f"Failed to record timing data for {host_name}: {e}"
                            )

                    # Stop tracking build time for this host
                    self.build_summary_collector.stop_build_tracking(host_name)

                    # Complete progress tracking if enabled
                    if self.progress_display_manager:
                        self.progress_display_manager.complete_build_tracking(host_name)
                        logging.debug(f"Completed progress tracking for {host_name}")

                    logging.debug(
                        f"Build completed for {host_name}: success={success},"
                        f" total_time={total_time:.2f}s"
                    )

        # Check if ALL builds are now complete and trigger auto-exit
        # Only trigger auto-exit if we haven't already
        if (
            self.ssh_manager.is_build_complete()
            and not self.auto_exit_manager.is_countdown_active()
        ):
            logging.info("All builds completed, starting auto-exit countdown")
            # Trigger auto-exit for the overall completion
            self.auto_exit_manager.on_build_completed("all_builds", True)

    def _handle_step_change(self, host_name: str, step: str) -> None:
        """
        Handle step changes from host sections.

        Args:
            host_name: Name of the host
            step: New step name
        """
        if self.step_change_callback:
            self.step_change_callback(host_name, step)
        else:
            logging.debug(
                f"Step change callback not available for {host_name} -> {step}"
            )

    def _update_progress_info(self) -> None:
        """Continuously update progress info for all active builds."""
        if not self.progress_display_manager:
            return

        # Update progress info for all active builds
        for host_name in self.host_visibility_manager.host_sections:
            host_section = self.host_visibility_manager.host_sections[host_name]

            # Only update if this host is actively building
            if host_name in self.ssh_manager.active_connections and hasattr(
                host_section, "progress_info"
            ):
                # Get current progress info
                current_progress = self.progress_display_manager.get_host_progress_info(
                    host_name
                )
                if current_progress:
                    # Update the host section's progress info
                    host_section.progress_info = current_progress
                    logging.debug(
                        f"Updated continuous progress info for {host_name}:"
                        f" {current_progress}"
                    )


def read_hosts_from_file(filename: str) -> list[str]:
    """Read hosts from a file, one per line."""
    hosts = []
    try:
        with open(filename, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                # Skip blank lines and comments
                if not line or line.startswith("#"):
                    continue
                # If hostname doesn't contain @, assume current user
                if "@" not in line:
                    import getpass

                    username = getpass.getuser()
                    line = f"{username}@{line}"
                hosts.append(line)
    except FileNotFoundError:
        logging.error(f"Hosts file not found: {filename}")
        raise

    if not hosts:
        logging.warning(f"No valid hosts found in {filename}")

    return hosts


def parse_arguments() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description=f"{Config.APP_NAME} - {Config.APP_TAGLINE}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{Config.APP_NAME} {get_version()}",
        help="Show version number and exit",
    )

    parser.epilog = """
Examples:
  %(prog)s redland-1.1.0.tar.gz user1@host1 user2@host2
  %(prog)s redland-1.1.0.tar.gz -f hosts.txt
  %(prog)s redland-1.1.0.tar.gz --max-concurrent 6 user1@host1,user2@host2

Hosts file format:
  # Comments start with #
  user1@host1
  user2@host2
  # Blank lines are ignored
  user3@host3
"""
    parser.add_argument(
        "tarball",
        nargs="?",
        help="The Redland package tarball (e.g., redland-1.1.0.tar.gz)",
    )
    parser.add_argument(
        "hosts",
        nargs="*",
        help="One or more username@hostname pairs. Can be comma-separated.",
    )
    parser.add_argument(
        "-f",
        "--hosts-file",
        help=(
            "Read hosts from file, one per line. Lines starting with # or blank lines"
            " are ignored."
        ),
    )
    parser.add_argument(
        "--max-concurrent",
        type=int,
        help="Maximum concurrent builds (default: auto-detect based on screen size)",
    )
    parser.add_argument(
        "--color",
        choices=["auto", "always", "never"],
        default="auto",
        help="Control color output: auto (default), always, or never",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging to debug.log file",
    )
    parser.add_argument(
        "--auto-exit-delay",
        type=int,
        default=300,
        help=(
            "Auto-exit delay in seconds after last build completes (default: 300 = 5"
            " minutes)"
        ),
    )
    parser.add_argument(
        "--no-auto-exit",
        action="store_true",
        help="Disable auto-exit functionality",
    )

    # Timing cache options
    parser.add_argument(
        "--cache-file",
        type=str,
        help=f"Custom cache file location (default: {Config.TIMING_CACHE_FILE})",
    )
    parser.add_argument(
        "--cache-retention",
        type=int,
        default=30,
        help="Cache retention period in days (default: 30)",
    )
    parser.add_argument(
        "--cache-keep-builds",
        type=int,
        default=5,
        help="Number of recent builds to keep in cache (default: 5)",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable timing cache functionality",
    )
    parser.add_argument(
        "--no-progress",
        action="store_true",
        help="Disable progress display",
    )
    parser.add_argument(
        "--failure-lines",
        type=int,
        default=Config.FAILURE_SUMMARY_LINES,
        metavar="N",
        help=(
            "Number of trailing log lines from the failed step to show under "
            "each FAILED host in the build summary (default: "
            f"{Config.FAILURE_SUMMARY_LINES}, 0 disables)"
        ),
    )

    parser.add_argument(
        "--cleanup-demo-hosts",
        action="store_true",
        help="Clean up demo/test host data from timing cache and exit",
    )
    parser.add_argument(
        "--remove-testing-hosts",
        action="store_true",
        help="Remove specific testing hosts from timing cache and exit",
    )
    parser.add_argument(
        "--bindings-languages",
        type=str,
        help="Comma-separated list of language bindings to build.",
    )

    args = parser.parse_args()

    # Validate that we have either hosts or hosts-file (unless cleaning up demo hosts)
    if (
        not args.cleanup_demo_hosts
        and not args.remove_testing_hosts
        and not args.hosts
        and not args.hosts_file
    ):
        parser.error("Either hosts or --hosts-file must be specified")

    if args.failure_lines < 0:
        parser.error("--failure-lines must be 0 or a positive number")

    return args


def format_host_table(hosts: list[str]) -> str:
    """Formats the host list into a text table with a border."""
    if not hosts:
        return "No hosts."

    max_to_show = 5
    num_hosts = len(hosts)

    hosts_to_show = hosts[:max_to_show]

    title = f" Starting TUI with {num_hosts} hosts "

    # Determine the width of the table
    max_len = max(len(h) for h in hosts_to_show) if hosts_to_show else 0
    width = max(max_len, len(title)) + 4

    # Top border
    table = ["┌" + "─" * (width - 2) + "┐"]

    # Title
    title_padding = (width - 2 - len(title)) // 2
    table.append(
        "│"
        + " " * title_padding
        + title
        + " " * (width - 2 - len(title) - title_padding)
        + "│"
    )

    # Separator
    table.append("├" + "─" * (width - 2) + "┤")

    # Host list
    for host in hosts_to_show:
        padded_host = f"  {host}".ljust(width - 2)
        table.append("│" + padded_host + "│")

    if num_hosts > max_to_show:
        more_text = f"  ... and {num_hosts - max_to_show} more."
        padded_more = more_text.ljust(width - 2)
        table.append("│" + padded_more + "│")

    # Bottom border
    table.append("└" + "─" * (width - 2) + "┘")

    return "\n".join(table)


def _main_impl() -> int:
    """Main function."""
    try:
        args = parse_arguments()
    except SystemExit as e:
        # argparse raises SystemExit(0) for --help and --version, and a
        # non-zero status for invalid arguments. Preserve that distinction.
        return e.code if isinstance(e.code, int) else 1

    # Handle demo host cleanup if requested (before logging setup)
    if args.cleanup_demo_hosts:
        try:
            from .build_timing_cache import BuildTimingCache

            cache = BuildTimingCache()
            cache.clear_demo_hosts()
            print("Demo host data cleaned up successfully")
            return 0
        except Exception as e:
            print(f"Error cleaning up demo hosts: {e}")
            return 1

    # Handle testing host removal if requested (before logging setup)
    if args.remove_testing_hosts:
        try:
            from .build_timing_cache import BuildTimingCache

            cache = BuildTimingCache()
            cache.clear_demo_hosts()
            print("Testing host data removed successfully")
            return 0
        except Exception as e:
            print(f"Error removing testing hosts: {e}")
            return 1

    # Set up logging to debug.log by default
    logging.basicConfig(
        level=Config.DEBUG_LOG_LEVEL if args.debug else Config.DEFAULT_LOG_LEVEL,
        format="%(asctime)s - %(levelname)s - %(message)s",
        handlers=[
            logging.FileHandler(Config.LOG_FILE),
            # Never add console handler - debug logs only go to file
            logging.NullHandler(),
        ],
    )

    if args.debug:
        logging.debug("Debug logging enabled")
    else:
        logging.info("Logging to debug.log (use --debug for console output)")

    # Set color mode
    set_color_mode(args.color)

    # Get hosts list
    if args.hosts_file:
        try:
            userhosts = read_hosts_from_file(args.hosts_file)
        except FileNotFoundError:
            return 1
    else:
        # Split comma-separated hosts if provided as single string
        userhosts = []
        for host_arg in args.hosts:
            userhosts.extend(host_arg.split(","))

    # Clean up hosts list
    userhosts = [host.strip() for host in userhosts if host.strip()]

    if not userhosts:
        logging.error("No valid hosts specified")
        return 1

    # Create and run TUI
    try:
        print(format_host_table(userhosts))
        logging.debug("About to create BuildTUI instance")

        # Prepare auto-exit options
        auto_exit_delay = None if args.no_auto_exit else args.auto_exit_delay
        auto_exit_enabled = not args.no_auto_exit

        # Prepare timing cache options
        cache_file = args.cache_file
        cache_retention = args.cache_retention
        cache_keep_builds = args.cache_keep_builds
        cache_enabled = not args.no_cache
        progress_enabled = not args.no_progress

        bindings_languages = (
            args.bindings_languages.split(",") if args.bindings_languages else None
        )

        tui = BuildTUI(
            userhosts,
            args.tarball,
            args.max_concurrent,
            auto_exit_delay=auto_exit_delay,
            auto_exit_enabled=auto_exit_enabled,
            cache_file=cache_file,
            cache_retention=cache_retention,
            cache_keep_builds=cache_keep_builds,
            cache_enabled=cache_enabled,
            progress_enabled=progress_enabled,
            bindings_languages=bindings_languages,
            failure_lines=args.failure_lines,
        )
        logging.debug("BuildTUI instance created successfully, about to call run()")
        tui.run()
        logging.debug("BuildTUI.run() completed successfully")
    except FileNotFoundError as e:
        # Handle file not found errors with a clean message
        logging.error(f"File not found: {e}")
        print(f"Error: {e}")
        return 1
    except Exception as e:
        exception_results = ExceptionHandler.handle_exception(
            e, "Main application error", show_user=True
        )
        print(f"\n{ExceptionHandler.format_exception_summary(exception_results)}")
        print("Full traceback:")
        traceback.print_exc()
        return 1

    return 0


def main() -> int:
    """Main entry point for the redland-forge application."""
    return _main_impl()
