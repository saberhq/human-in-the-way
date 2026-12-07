"""The kit's icon: its dot is the dashboard's default accent; the rest of the drawing is as it was."""
import importlib.util
import re
import unittest

from . import support

TOOL = support.ROOT / "tools" / "make_icon.py"
STATIC = support.ROOT / "lib" / "hitw" / "dashboard" / "static"


def tool():
    spec = importlib.util.spec_from_file_location("make_icon_for_dot", str(TOOL))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def hexed(colour):
    return "#%02X%02X%02X" % colour


class TheDot(unittest.TestCase):

    def setUp(self):
        self.tool = tool()

    def test_the_dot_is_carmine_as_the_dark_theme_draws_it_on_the_icons_dark_ground(self):
        css = (STATIC / "accents.css").read_text(encoding="utf-8")
        dark = re.search(r'\[data-theme="dark"\],[^{]*\{--accent:(#[0-9A-F]{6})', css)
        self.assertIsNotNone(dark)
        self.assertEqual(hexed(self.tool.DOT), dark.group(1))

    def test_the_shipped_svg_draws_the_dot_in_that_colour_and_keeps_the_ground_and_the_lines(self):
        svg = (STATIC / "icon.svg").read_text(encoding="utf-8")
        self.assertIn('<circle cx="132" cy="190" r="19" fill="%s"/>' % hexed(self.tool.DOT), svg)
        self.assertEqual((hexed(self.tool.GROUND), hexed(self.tool.LINE)), ("#1B1F2A", "#ECE8DE"))
        self.assertEqual(len(re.findall(r"<rect ", svg)), 4)

    def test_the_small_png_holds_the_dots_colour_at_its_centre(self):
        size = 180
        rows = self.tool.pixels(size)
        x, y = (round(v * size / self.tool.BOX) for v in self.tool.DOT_AT[:2])
        at = y * (size * 4 + 1) + 1 + x * 4
        self.assertEqual(tuple(rows[at:at + 3]), self.tool.DOT)


if __name__ == "__main__":
    unittest.main()
