#!/usr/bin/python3
"""
Renderer Module

A module for handling all UI rendering logic in the TUI.
"""

import logging
import time
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from .auto_exit_manager import AutoExitManager

from blessed import Terminal

from .color_manager import ColorManager
from .config import Config
from .screen_buffer import ScreenBuffer
from .statistics_manager import StatisticsManager
from .text_formatter import TextFormatter, visual_length


class Renderer:
    """Handles all UI rendering logic for the TUI."""

    def __init__(
        self,
        terminal: Terminal,
        statistics_manager: StatisticsManager,
        auto_exit_manager: Optional["AutoExitManager"] = None,
    ) -> None:
        """
        Initialize the renderer.

        Args:
            terminal: Blessed terminal object
            statistics_manager: Statistics manager for build data
            auto_exit_manager: Optional auto-exit manager for countdown display
        """
        self.term = terminal
        self.screen = ScreenBuffer(terminal)
        self.statistics_manager = statistics_manager
        self.auto_exit_manager = auto_exit_manager
        self.last_clear = 0.0
        self.render_requested = False
        self.last_render = 0.0
        self.last_timer_update = 0.0

    def render_header(
        self,
        tarball: str,
        host_sections: dict[str, Any],
        ssh_results: dict[str, dict[str, Any]],
    ) -> None:
        """
        Render the header with a nice border.

        Args:
            tarball: Name of the tarball being built
            host_sections: Dictionary of host sections
            ssh_results: Dictionary of SSH results
        """
        logging.debug(
            f"Terminal dimensions: width={self.term.width}, height={self.term.height}"
        )

        header = f"{Config.APP_NAME} - {Config.APP_TAGLINE}"
        tarball_info = f"Tarball: {tarball}"

        # Get statistics using the statistics manager
        stats = self.statistics_manager.calculate_statistics(host_sections, ssh_results)
        host_info = f"Hosts: {stats['visible_hosts']}/{stats['total_hosts']}"
        subtitle = f"{tarball_info} | {host_info}"

        # Use consistent border color (white) for all borders
        border_color = ColorManager.get_ansi_color(ColorManager.DEFAULT_BORDER_COLOR)

        # Handle small terminals
        if self.term.height < 10:
            # Simple header for small terminals
            self.screen.write_line(
                0,
                ColorManager.get_ansi_color("BRIGHT_CYAN")
                + header
                + ColorManager.get_ansi_color("RESET"),
            )
            self.screen.write_line(
                1,
                ColorManager.get_ansi_color("DIM")
                + subtitle
                + ColorManager.get_ansi_color("RESET"),
            )

            # Auto-exit countdown for small terminals
            if self.auto_exit_manager and self.auto_exit_manager.is_countdown_active():
                countdown_text = self.auto_exit_manager.get_countdown_display()
                if countdown_text:
                    logging.debug(f"Small terminal countdown: {countdown_text}")
                    self.screen.write_line(
                        2,
                        ColorManager.get_ansi_color("YELLOW")
                        + countdown_text
                        + ColorManager.get_ansi_color("RESET"),
                    )
        else:
            # Full bordered header - use proper cursor positioning
            # Top border
            top_border = (
                border_color
                + "┌"
                + "─" * (self.term.width - 2)
                + "┐"
                + ColorManager.get_ansi_color("RESET")
            )
            self.screen.write_line(0, top_border)

            # Title line - manually center the content
            title_content = (
                ColorManager.get_ansi_color("BRIGHT_CYAN")
                + header
                + ColorManager.get_ansi_color("RESET")
            )
            title_width = visual_length(title_content)
            available_width = self.term.width - 4  # Account for borders and padding
            left_padding = (available_width - title_width) // 2
            right_padding = available_width - title_width - left_padding
            title_line = (
                border_color
                + "│ "
                + ColorManager.get_ansi_color("RESET")
                + (" " * left_padding)
                + title_content
                + (" " * right_padding)
                + border_color
                + " │"
                + ColorManager.get_ansi_color("RESET")
            )
            self.screen.write_line(1, title_line)

            # Subtitle line - manually center the content
            subtitle_content = (
                ColorManager.get_ansi_color("DIM")
                + subtitle
                + ColorManager.get_ansi_color("RESET")
            )
            subtitle_width = visual_length(subtitle_content)
            left_padding = (available_width - subtitle_width) // 2
            right_padding = available_width - subtitle_width - left_padding
            subtitle_line = (
                border_color
                + "│ "
                + ColorManager.get_ansi_color("RESET")
                + (" " * left_padding)
                + subtitle_content
                + (" " * right_padding)
                + border_color
                + " │"
                + ColorManager.get_ansi_color("RESET")
            )
            self.screen.write_line(2, subtitle_line)

            # Auto-exit countdown line (if enabled and active)
            if self.auto_exit_manager and self.auto_exit_manager.is_countdown_active():
                countdown_text = self.auto_exit_manager.get_countdown_display()
                if countdown_text:
                    logging.debug(f"Displaying countdown: {countdown_text}")
                    countdown_content = (
                        ColorManager.get_ansi_color("YELLOW")
                        + countdown_text
                        + ColorManager.get_ansi_color("RESET")
                    )
                    countdown_width = visual_length(countdown_content)
                    left_padding = (available_width - countdown_width) // 2
                    right_padding = available_width - countdown_width - left_padding
                    countdown_line = (
                        border_color
                        + "│ "
                        + ColorManager.get_ansi_color("RESET")
                        + (" " * left_padding)
                        + countdown_content
                        + (" " * right_padding)
                        + border_color
                        + " │"
                        + ColorManager.get_ansi_color("RESET")
                    )
                    self.screen.write_line(3, countdown_line)

                    # Bottom border moved down one line
                    bottom_border = (
                        border_color
                        + "└"
                        + "─" * (self.term.width - 2)
                        + "┘"
                        + ColorManager.get_ansi_color("RESET")
                    )
                    self.screen.write_line(4, bottom_border)
                else:
                    # No countdown text, use normal bottom border
                    bottom_border = (
                        border_color
                        + "└"
                        + "─" * (self.term.width - 2)
                        + "┘"
                        + ColorManager.get_ansi_color("RESET")
                    )
                    self.screen.write_line(3, bottom_border)
            else:
                # No countdown, use normal bottom border
                bottom_border = (
                    border_color
                    + "└"
                    + "─" * (self.term.width - 2)
                    + "┘"
                    + ColorManager.get_ansi_color("RESET")
                )
                self.screen.write_line(3, bottom_border)

    def render_footer(
        self, host_sections: dict[str, Any], ssh_results: dict[str, dict[str, Any]]
    ) -> None:
        """
        Render the footer with a nice border.

        Args:
            host_sections: Dictionary of host sections
            ssh_results: Dictionary of SSH results
        """
        footer_y = self.term.height - 4  # Leave space for border

        # Get statistics using the statistics manager
        stats = self.statistics_manager.calculate_statistics(host_sections, ssh_results)

        status_line = (
            f"Global Status: {stats['active']} active, {stats['completed']} completed,"
            f" {stats['failed']} failed"
        )
        progress_line = (
            f"Visible Progress: {stats['overall_progress']:.1f}%"
            f" ({stats['total_completed']}/{stats['total_hosts']})"
        )

        # Use consistent border color (white) for all borders
        border_color = ColorManager.get_ansi_color(ColorManager.DEFAULT_BORDER_COLOR)

        # Top border
        top_border = (
            border_color
            + "┌"
            + "─" * (self.term.width - 2)
            + "┐"
            + ColorManager.get_ansi_color("RESET")
        )
        self.screen.write_line(footer_y, top_border)

        # Status line - manually center the content
        status_content = (
            ColorManager.get_ansi_color("BRIGHT_CYAN")
            + status_line
            + ColorManager.get_ansi_color("RESET")
        )
        status_width = visual_length(status_content)
        available_width = self.term.width - 4  # Account for borders and padding
        left_padding = (available_width - status_width) // 2
        right_padding = available_width - status_width - left_padding
        status_line_formatted = (
            border_color
            + "│ "
            + ColorManager.get_ansi_color("RESET")
            + (" " * left_padding)
            + status_content
            + (" " * right_padding)
            + border_color
            + " │"
            + ColorManager.get_ansi_color("RESET")
        )
        self.screen.write_line(footer_y + 1, status_line_formatted)

        # Progress line - manually center the content
        progress_content = (
            ColorManager.get_ansi_color("BRIGHT_CYAN")
            + progress_line
            + ColorManager.get_ansi_color("RESET")
        )
        progress_width = visual_length(progress_content)
        left_padding = (available_width - progress_width) // 2
        right_padding = available_width - progress_width - left_padding
        progress_line_formatted = (
            border_color
            + "│ "
            + ColorManager.get_ansi_color("RESET")
            + (" " * left_padding)
            + progress_content
            + (" " * right_padding)
            + border_color
            + " │"
            + ColorManager.get_ansi_color("RESET")
        )
        self.screen.write_line(footer_y + 2, progress_line_formatted)

        # Bottom border
        bottom_border = (
            border_color
            + "└"
            + "─" * (self.term.width - 2)
            + "┘"
            + ColorManager.get_ansi_color("RESET")
        )
        self.screen.write_line(footer_y + 3, bottom_border)

    def render_completion_message(
        self,
        visible_hosts: int,
        ssh_results: dict[str, dict[str, Any]],
        connection_queue: list,
        active_connections: dict[str, Any],
    ) -> None:
        """
        Render completion message when no hosts are visible.

        Args:
            visible_hosts: List of currently visible hosts
            ssh_results: Dictionary of SSH results
            connection_queue: List of hosts in queue
            active_connections: Dictionary of active connections
        """
        if visible_hosts:
            return  # Don't show completion message if hosts are visible

        # Check if all builds are completed
        total_processed = len(ssh_results)
        queue_size = len(connection_queue)
        active_count = len(active_connections)

        logging.debug(
            f"Build status: processed={total_processed}, queue={queue_size},"
            f" active={active_count}, visible_hosts={visible_hosts}"
        )

        # All builds are completed if:
        # 1. No hosts are visible (all completed and hidden)
        # 2. No hosts are in the queue waiting to start
        # 3. No hosts are currently building
        all_completed = visible_hosts == 0 and queue_size == 0 and active_count == 0

        if all_completed:
            msg = "All visible builds completed!"
        else:
            # This shouldn't happen since we only process visible hosts
            msg = f"Processing {active_count} hosts"

        msg_pad = max(0, (self.term.width - visual_length(msg) - 4) // 2)
        msg_line = (
            f"│ {msg_pad * ' '}{ColorManager.get_ansi_color('BRIGHT_GREEN')}{msg}"
        )
        remaining_space = self.term.width - visual_length(msg_line) - 1
        if remaining_space > 0:
            msg_line += " " * remaining_space
        msg_line += " │"

        # Draw completion message box using proper terminal methods
        top_border = "┌" + "─" * (self.term.width - 2) + "┐"
        bottom_border = "└" + "─" * (self.term.width - 2) + "┘"

        self.screen.write_line(5, top_border)
        self.screen.write_line(6, msg_line)
        self.screen.write_line(7, bottom_border)

    def render_host_sections(
        self,
        host_sections: dict[str, Any],
        ssh_results: dict[str, dict[str, Any]],
        focused_host: str | None = None,
    ) -> int:
        """
        Render all host sections.

        Args:
            host_sections: Dictionary of host sections
            ssh_results: Dictionary of SSH results
            focused_host: Currently focused host for visual highlighting

        Returns:
            Number of visible hosts rendered
        """
        visible_hosts = 0
        for host, section in host_sections.items():
            if host in ssh_results:
                result = ssh_results[host]

                # Show if building or completed within timeout
                is_focused = focused_host == host
                if result["status"] == "BUILDING":
                    section.render(self.screen, is_focused)
                    visible_hosts += 1
                elif result["status"] == "SUCCESS":
                    time_since_update = time.time() - section.last_update
                    if time_since_update < Config.HOST_VISIBILITY_TIMEOUT_SECONDS:
                        section.render(self.screen, is_focused)
                        visible_hosts += 1
                    else:
                        logging.debug(
                            f"Host {host} completed {time_since_update:.1f}s ago,"
                            " hiding from display"
                        )
                elif result["status"] == "FAILED":
                    time_since_update = time.time() - section.last_update
                    if time_since_update < Config.HOST_VISIBILITY_TIMEOUT_SECONDS:
                        section.render(self.screen, is_focused)
                        visible_hosts += 1
                    else:
                        logging.debug(
                            f"Host {host} failed {time_since_update:.1f}s ago, hiding"
                            " from display"
                        )

        return visible_hosts

    def update_timers(self, host_sections: dict[str, Any]) -> None:
        """
        Update duration timers for all host sections.

        Args:
            host_sections: Dictionary of host sections
        """
        current_time = time.time()
        for host, section in host_sections.items():
            if section.start_time:
                section.duration = current_time - section.start_time

    def needs_timer_update(self) -> bool:
        """
        Check if timer update is needed.

        Returns:
            True if timer update is needed, False otherwise
        """
        current_time = time.time()
        return (
            current_time - self.last_timer_update
            >= Config.TIMER_UPDATE_INTERVAL_SECONDS
        )

    def needs_render(self, has_updates: bool, needs_timer_update: bool) -> bool:
        """
        Check if a render is needed.

        Args:
            has_updates: Whether there are content updates
            needs_timer_update: Whether timer update is needed

        Returns:
            True if render is needed, False otherwise
        """
        needs_full_render = self.last_clear == 0
        current_time = time.time()

        # An explicit request (for example a key press) renders immediately
        if self.render_requested:
            return True

        # Only render if there are updates, timer updates, or it's the first render
        if not needs_full_render and not has_updates and not needs_timer_update:
            return False

        # Also add a minimum interval between renders to prevent flickering
        min_render_interval = Config.MIN_RENDER_INTERVAL_SECONDS
        if (
            not needs_full_render
            and not needs_timer_update
            and current_time - self.last_render < min_render_interval
        ):
            return False

        return True

    def clear_screen(self) -> None:
        """Force the next frame to redraw the whole screen."""
        self.screen.invalidate()

    def invalidate(self) -> None:
        """
        Mark the on-screen contents as unknown.

        Call this after anything else has drawn on the terminal (for example
        the help overlay) so the next render repaints every row.
        """
        self.screen.invalidate()
        self.render_requested = True

    def request_render(self) -> None:
        """Ask for a render on the next call regardless of timers."""
        self.render_requested = True

    def flush_output(self) -> None:
        """Write the changed rows of the current frame to the terminal."""
        self.screen.flush()

    def update_timestamps(self, needs_timer_update: bool) -> None:
        """
        Update render timestamps.

        Args:
            needs_timer_update: Whether timer update was performed
        """
        current_time = time.time()
        if self.last_clear == 0:
            self.last_clear = current_time
        self.last_render = current_time
        self.render_requested = False
        if needs_timer_update:
            self.last_timer_update = current_time

    def render_full_ui(
        self,
        tarball: str,
        host_sections: dict[str, Any],
        ssh_results: dict[str, dict[str, Any]],
        connection_queue: list,
        active_connections: dict[str, Any],
        has_updates: bool = False,
        full_screen_mode: bool = False,
        full_screen_host: str | None = None,
        menu_mode: bool = False,
        menu_options: list | None = None,
        menu_selection: int = 0,
        focused_host: str | None = None,
        scroll_offset: int = 0,
        scroll_mode: bool = False,
        max_scroll_offset: int = 0,
    ) -> None:
        """
        Render the complete UI.

        Args:
            tarball: Name of the tarball being built
            host_sections: Dictionary of host sections
            ssh_results: Dictionary of SSH results
            connection_queue: List of hosts in queue
            active_connections: Dictionary of active connections
            has_updates: Whether there are content updates
            full_screen_mode: Whether to render in full-screen mode
            full_screen_host: Host to show in full-screen mode
            focused_host: Currently focused host for visual highlighting
        """
        try:
            # Update timers for all sections
            self.update_timers(host_sections)

            # Check if timer update is needed
            needs_timer_update = self.needs_timer_update()

            # Check if render is needed
            if not self.needs_render(has_updates, needs_timer_update):
                return

            # Compose the whole frame off-screen; flush_output() then writes
            # only the rows that changed since the previous frame
            self.screen.begin_frame()

            if menu_mode and menu_options:
                # Menu mode: show the menu
                self.render_menu(menu_options, menu_selection)
            elif full_screen_mode and full_screen_host:
                # Full-screen mode: show only the focused host
                import logging

                logging.debug(
                    f"Renderer: Entering full-screen mode for host {full_screen_host}"
                )
                self.render_full_screen_host(
                    full_screen_host,
                    host_sections,
                    ssh_results,
                    scroll_offset,
                    scroll_mode,
                    max_scroll_offset,
                )
            else:
                # Normal mode: show all hosts
                # Render header
                self.render_header(tarball, host_sections, ssh_results)

                # Render host sections
                visible_hosts = self.render_host_sections(
                    host_sections, ssh_results, focused_host
                )

                # Render completion message if no hosts visible
                self.render_completion_message(
                    visible_hosts, ssh_results, connection_queue, active_connections
                )

                # Render footer
                self.render_footer(host_sections, ssh_results)

            # Flush output
            self.flush_output()

            # Update timestamps
            self.update_timestamps(needs_timer_update)

        except Exception as e:
            # Fallback to simple output if blessed fails
            import traceback

            # The fallback output overwrites the screen, so repaint next time
            self.screen.invalidate()
            print(f"TUI Error: {e}")
            print("Full traceback:")
            print(traceback.format_exc())
            print("Falling back to simple output mode...")
            self._simple_output_mode(host_sections, ssh_results)

    def _simple_output_mode(
        self, host_sections: dict[str, Any], ssh_results: dict[str, dict[str, Any]]
    ) -> None:
        """
        Fallback simple output mode when blessed fails.

        Args:
            host_sections: Dictionary of host sections
            ssh_results: Dictionary of SSH results
        """
        print("\n" + "=" * 80)
        print(f"{Config.APP_NAME} - Simple Output Mode")
        print("=" * 80)

        for host in host_sections:
            status = "IDLE"
            if host in ssh_results:
                status = ssh_results[host]["status"]

            print(f"{host}: {status}")

            if host in ssh_results:
                result = ssh_results[host]
                for line in result["output"][-5:]:  # Show last 5 lines
                    print(f"  {line}")
            print()

    def _write_row(self, text: str = "") -> None:
        """
        Write text on the next row of the frame, clipped to the terminal width.

        Clipping prevents long lines from wrapping, which would shift every
        following row and corrupt the display.
        """
        width = self.screen.width
        if width > 0 and visual_length(text) > width:
            text = TextFormatter.truncate_text(text, width)
        self.screen.write_next(text)

    def render_full_screen_host(
        self,
        host_name: str,
        host_sections: dict[str, Any],
        ssh_results: dict[str, dict[str, Any]],
        scroll_offset: int = 0,
        scroll_mode: bool = False,
        max_scroll_offset: int = 0,
    ) -> None:
        """
        Render a single host in full-screen mode.

        Args:
            host_name: Name of the host to render
            host_sections: Dictionary of host sections
            ssh_results: Dictionary of SSH results
        """
        import logging

        logging.debug(
            f"render_full_screen_host called: host={host_name},"
            f" scroll_offset={scroll_offset}, scroll_mode={scroll_mode}"
        )

        if host_name not in host_sections:
            logging.debug(f"Host {host_name} not found in host_sections")
            return

        section = host_sections[host_name]
        result = ssh_results.get(host_name, {})

        # Render full-screen header
        header = f"=== FULL-SCREEN MODE: {host_name} ==="
        if result.get("status"):
            header += f" | Status: {result['status']}"
        if section.current_step:
            header += f" | Step: {section.current_step}"

        self._write_row(self.term.bold(header))
        self._write_row("=" * self.term.width)
        self._write_row()

        # Show host information
        if result:
            status = result.get("status", "UNKNOWN")
            self._write_row(f"Host: {host_name}")
            self._write_row(f"Status: {status}")
            if section.current_step:
                self._write_row(f"Current Step: {section.current_step}")
            self._write_row()

        # Show output with scrolling support
        if result and "output" in result:
            output_lines = result["output"]
            total_lines = len(output_lines)

            # Debug logging for scroll calculations
            import logging

            logging.debug(
                f"Full-screen render: host={host_name}, total_lines={total_lines},"
                f" scroll_offset={scroll_offset}, scroll_mode={scroll_mode}"
            )

            if total_lines > 0:
                # Calculate visible lines based on scroll offset
                available_height = (
                    self.term.height - 8
                )  # Account for header, info, footer

                # Ensure scroll_offset doesn't exceed maximum possible
                max_scroll = max(0, total_lines - available_height)
                actual_scroll_offset = min(scroll_offset, max_scroll)

                # Calculate start and end lines for display
                if total_lines <= available_height:
                    # All lines fit, no scrolling needed
                    start_line = 0
                    end_line = total_lines
                else:
                    # Calculate visible range based on scroll offset
                    start_line = max(
                        0, total_lines - available_height - actual_scroll_offset
                    )
                    end_line = total_lines - actual_scroll_offset

                # Show scroll indicator
                if scroll_mode:
                    self._write_row(
                        f"--- SCROLL MODE: Showing lines {start_line + 1}-{end_line} of"
                        f" {total_lines} ---"
                    )
                elif total_lines > available_height:
                    self._write_row(
                        f"--- Showing last {available_height} of {total_lines}"
                        " lines ---"
                    )

                # Display visible lines
                visible_lines = output_lines[start_line:end_line]
                for line in visible_lines:
                    self._write_row(line.rstrip())

                # Show scroll position indicator
                if total_lines > available_height:
                    if actual_scroll_offset > 0:
                        self._write_row(
                            f"--- Scroll: {actual_scroll_offset} lines up from"
                            " bottom ---"
                        )
                    else:
                        self._write_row("--- At latest output ---")
            else:
                self._write_row("No output available")

        # Show full-screen footer
        self._write_row()
        self._write_row("=" * self.term.width)
        self._write_row("Press ESC or ENTER to exit full-screen mode")
        if scroll_mode:
            self._write_row(
                "Scroll: PAGE_UP/DOWN, HOME/END | Press q to quit | Press h for help"
            )
        else:
            self._write_row("Press q to quit | Press h for help")

    def render_menu(
        self,
        menu_options: list,
        menu_selection: int,
    ) -> None:
        """
        Render the menu overlay.

        Args:
            menu_options: List of menu options
            menu_selection: Currently selected menu option index
        """
        # Render menu header
        header = "=== BUILD TUI MENU ==="
        self._write_row(self.term.bold(header))
        self._write_row("=" * self.term.width)
        self._write_row()

        # Render menu options
        for i, option in enumerate(menu_options):
            if option["type"] == "separator":
                # Render separator line
                self._write_row(f"  {option['text']}")
            else:
                # Render selectable option
                if i == menu_selection:
                    # Highlight selected option
                    self._write_row(f"  > {option['text']} <")
                else:
                    self._write_row(f"    {option['text']}")

        # Render menu footer
        self._write_row()
        self._write_row("=" * self.term.width)
        self._write_row(
            "Navigation: UP/DOWN arrows | Selection: ENTER | Exit: ESC or TAB"
        )
        self._write_row("Press q to quit | Press h for help")
