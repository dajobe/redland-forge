#!/usr/bin/python3
"""
Tests for the ScreenBuffer module.
"""

import io
import unittest
from unittest.mock import Mock

from redland_forge.screen_buffer import ScreenBuffer


def create_mock_terminal(width: int = 20, height: int = 4) -> Mock:
    """Create a terminal mock whose control sequences are recognisable strings."""
    term = Mock()
    term.width = width
    term.height = height
    term.clear.return_value = "<clear>"
    term.clear_eol = "<eol>"
    term.move_yx.side_effect = lambda y, x: f"<move {y},{x}>"
    term.stream = io.StringIO()
    return term


class TestScreenBufferFrames(unittest.TestCase):
    """Test frame composition."""

    def setUp(self):
        self.term = create_mock_terminal()
        self.screen = ScreenBuffer(self.term)

    def test_initial_frame_matches_terminal_size(self):
        self.assertEqual(self.screen.width, 20)
        self.assertEqual(self.screen.height, 4)
        self.assertEqual([self.screen.get_row(y) for y in range(4)], [""] * 4)

    def test_write_line_places_text(self):
        self.screen.write_line(2, "hello")
        self.assertEqual(self.screen.get_row(2), "hello")

    def test_write_line_with_column_offset(self):
        self.screen.write_line(1, "box", x=3)
        self.assertEqual(self.screen.get_row(1), "   box")

    def test_write_line_outside_frame_is_ignored(self):
        self.screen.write_line(10, "lost")
        self.screen.write_line(-1, "lost")
        self.assertEqual(self.screen.get_row(10), "")
        self.assertEqual(self.screen.get_row(-1), "")

    def test_write_next_is_sequential(self):
        self.screen.write_next("a")
        self.screen.write_next("b")
        self.screen.write_line(3, "d")
        self.screen.write_next("overflow")
        self.assertEqual(
            [self.screen.get_row(y) for y in range(4)], ["a", "b", "", "d"]
        )

    def test_begin_frame_resets_rows(self):
        self.screen.write_line(0, "old")
        self.screen.begin_frame()
        self.assertEqual(self.screen.get_row(0), "")

    def test_uses_stdout_when_terminal_has_no_stream(self):
        term = create_mock_terminal()
        term.stream = None
        import sys

        self.assertIs(ScreenBuffer(term).stream, sys.stdout)


class TestScreenBufferFlush(unittest.TestCase):
    """Test the diffing output."""

    def setUp(self):
        self.term = create_mock_terminal()
        self.screen = ScreenBuffer(self.term)

    def output(self) -> str:
        value = self.term.stream.getvalue()
        self.term.stream.seek(0)
        self.term.stream.truncate()
        return value

    def test_first_flush_clears_and_writes_every_row(self):
        self.screen.write_line(0, "top")
        self.screen.flush()
        self.assertEqual(
            self.output(),
            "<clear>"
            "<move 0,0><eol>top"
            "<move 1,0><eol>"
            "<move 2,0><eol>"
            "<move 3,0><eol>",
        )

    def test_unchanged_frame_writes_nothing(self):
        self.screen.write_line(0, "top")
        self.screen.flush()
        self.output()
        self.screen.begin_frame()
        self.screen.write_line(0, "top")
        self.screen.flush()
        self.assertEqual(self.output(), "")

    def test_only_changed_rows_are_written(self):
        self.screen.write_line(0, "top")
        self.screen.write_line(3, "bottom")
        self.screen.flush()
        self.output()
        self.screen.begin_frame()
        self.screen.write_line(0, "top")
        self.screen.write_line(3, "changed")
        self.screen.flush()
        self.assertEqual(self.output(), "<move 3,0><eol>changed")

    def test_dropped_row_is_cleared(self):
        self.screen.write_line(1, "temporary")
        self.screen.flush()
        self.output()
        self.screen.begin_frame()
        self.screen.flush()
        self.assertEqual(self.output(), "<move 1,0><eol>")

    def test_invalidate_forces_full_redraw(self):
        self.screen.write_line(0, "top")
        self.screen.flush()
        self.output()
        self.screen.invalidate()
        self.screen.begin_frame()
        self.screen.write_line(0, "top")
        self.screen.flush()
        self.assertTrue(self.output().startswith("<clear><move 0,0><eol>top"))

    def test_resize_forces_full_redraw(self):
        self.screen.write_line(0, "top")
        self.screen.flush()
        self.output()
        self.term.height = 5
        self.screen.begin_frame()
        self.screen.write_line(0, "top")
        self.screen.flush()
        out = self.output()
        self.assertTrue(out.startswith("<clear>"))
        self.assertIn("<move 4,0><eol>", out)
        self.assertEqual(self.screen.height, 5)

    def test_flush_is_a_single_write(self):
        self.term.stream = Mock()
        screen = ScreenBuffer(self.term)
        screen.write_line(0, "a")
        screen.write_line(1, "b")
        screen.flush()
        self.term.stream.write.assert_called_once()
        self.term.stream.flush.assert_called_once()


if __name__ == "__main__":
    unittest.main()
