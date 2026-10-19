#!/usr/bin/python3
"""
Screen Buffer Module

An off-screen frame buffer for the TUI. Rendering code writes complete rows
into the buffer; `flush` then compares the frame with the previously flushed
frame and emits only the rows that changed, in a single write to the terminal
stream. This avoids clearing the whole screen on every frame and avoids the
many small, individually flushed writes that make the display flicker.
"""

import sys
from typing import List, Optional, TextIO

from blessed import Terminal


class ScreenBuffer:
    """Double-buffered terminal frame with row-level change detection."""

    def __init__(self, term: Terminal, stream: Optional[TextIO] = None) -> None:
        """
        Initialize the screen buffer.

        Args:
            term: Blessed terminal used for size and cursor control sequences
            stream: Output stream; defaults to the terminal's own stream, or
                stdout when the terminal has none
        """
        self.term = term
        if stream is None:
            stream = getattr(term, "stream", None)
        self.stream: TextIO = stream if stream is not None else sys.stdout
        self.width = 0
        self.height = 0
        self._rows: List[str] = []
        self._previous: Optional[List[str]] = None
        self._force_full = True
        self._next_row = 0
        self.begin_frame()

    def begin_frame(self) -> None:
        """Start a new empty frame sized to the current terminal."""
        width = int(self.term.width)
        height = int(self.term.height)
        if (width, height) != (self.width, self.height):
            # A resize leaves unknown content on screen; redraw everything
            self._force_full = True
        self.width = width
        self.height = height
        self._rows = [""] * height
        self._next_row = 0

    def write_line(self, y: int, text: str, x: int = 0) -> None:
        """
        Place a full row of text in the frame.

        Args:
            y: Row index, 0 at the top; rows outside the frame are ignored
            text: Row content, which may contain ANSI colour codes and must
                not contain newlines
            x: Column at which the text starts
        """
        if 0 <= y < self.height:
            self._rows[y] = (" " * x) + text if x > 0 else text
        self._next_row = y + 1

    def write_next(self, text: str = "", x: int = 0) -> None:
        """Place text on the row after the last one written."""
        self.write_line(self._next_row, text, x)

    def invalidate(self) -> None:
        """Force the next flush to redraw every row."""
        self._force_full = True

    def get_row(self, y: int) -> str:
        """Return the current frame content of a row (empty if out of range)."""
        if 0 <= y < self.height:
            return self._rows[y]
        return ""

    def flush(self) -> None:
        """Write the rows that changed since the last flush to the terminal."""
        full = (
            self._force_full
            or self._previous is None
            or len(self._previous) != len(self._rows)
        )
        parts: List[str] = []
        if full:
            parts.append(str(self.term.clear()))
        previous = self._previous if self._previous is not None else []
        for y, row in enumerate(self._rows):
            if full or row != previous[y]:
                parts.append(
                    str(self.term.move_yx(y, 0)) + str(self.term.clear_eol) + row
                )
        if parts:
            self.stream.write("".join(parts))
            self.stream.flush()
        self._previous = list(self._rows)
        self._force_full = False
