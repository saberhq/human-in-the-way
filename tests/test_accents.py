"""The dashboard's one accent: each named accent in both themes, readable on every ground it sits on, and no other."""
import re
import unittest

from . import support

try:
    from hitw.config import ACCENTS, DEFAULT_ACCENT
except ImportError:  # until the settings carry the names
    ACCENTS, DEFAULT_ACCENT = ("carmine", "vermillion", "ochre", "green", "teal", "indigo"), "carmine"

STATIC = support.ROOT / "lib" / "hitw" / "dashboard" / "static"
DARK = '[data-theme="dark"]'
OWN = ("--accent", "--accent-strong", "--accent-wash")
VERMILLION = ("#A94A00", "#873C00", "#F7E9DE", "#F08A3E", "#FFA057", "#37312C")
LEAST = 4.5


def read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def rules(css):
    """Each rule of a sheet as (its selectors, its properties), comments left out."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    found = []
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        props = dict((k.strip(), v.strip()) for k, v in re.findall(r"(--[\w-]+)\s*:\s*([^;]+)", body))
        found.append(([s.strip() for s in selectors.split(",")], props))
    return found


def accents():
    """name -> {"light": props, "dark": props}, in the sheet's order."""
    out = {}
    for selectors, props in rules(read("accents.css")):
        for sel in selectors:
            m = re.fullmatch(r'(\[data-theme="dark"\])?\[data-accent="([a-z]+)"\]', sel)
            if m:
                out.setdefault(m.group(2), {})["dark" if m.group(1) == DARK else "light"] = props
    return out


def grounds():
    """The page's ground and the raised panel in each theme, from board.css."""
    found = {}
    for selectors, props in rules(read("board.css")):
        if selectors == [":root"] and "--paper" in props:
            found["light"] = props
        if selectors == [DARK] and "--paper" in props:
            found["dark"] = props
    return {theme: {k: found[theme][k] for k in ("--paper", "--surface")} for theme in found}


def luminance(colour):
    channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class TheContrastCheck(unittest.TestCase):

    def test_black_on_white_is_21_and_a_colour_on_itself_is_1(self):
        self.assertAlmostEqual(contrast("#000000", "#FFFFFF"), 21.0, places=2)
        self.assertAlmostEqual(contrast("#A62B4D", "#A62B4D"), 1.0)

    def test_a_known_pair_falls_below_the_bar(self):
        self.assertLess(contrast("#F08A3E", "#FDFBF7"), LEAST)


class TheAccents(unittest.TestCase):

    def test_the_sheet_names_the_settings_accents_in_their_order_each_in_both_themes(self):
        found = accents()
        self.assertEqual(tuple(found), ACCENTS)
        for name, themes in found.items():
            with self.subTest(accent=name):
                self.assertEqual(sorted(themes), ["dark", "light"])
                for props in themes.values():
                    self.assertEqual(sorted(props), sorted(OWN))
                    self.assertTrue(all(re.fullmatch(r"#[0-9A-F]{6}", v) for v in props.values()), props)

    def test_the_default_is_carmine_and_shows_with_no_name_or_an_unknown_one(self):
        self.assertEqual(DEFAULT_ACCENT, "carmine")
        self.assertEqual(ACCENTS[0], DEFAULT_ACCENT)
        bare = [(selectors, props) for selectors, props in rules(read("accents.css"))
                if ":root" in selectors or DARK in selectors]
        self.assertEqual(len(bare), 2)
        light, dark = bare
        self.assertIn('[data-accent="carmine"]', light[0])
        self.assertIn('[data-theme="dark"][data-accent="carmine"]', dark[0])
        self.assertEqual((light[1]["--accent"], dark[1]["--accent"]), ("#A62B4D", "#EC7A90"))
        # the dark default comes after the light one, so with no name the theme decides
        css = read("accents.css")
        self.assertLess(css.index(":root,"), css.index(DARK + ","))

    def test_an_element_that_names_an_accent_takes_its_colours_in_either_theme(self):
        for selectors, _ in rules(read("accents.css")):
            names = set(re.findall(r'data-accent="([a-z]+)"', " ".join(selectors)))
            self.assertEqual(len(names), 1, selectors)
            name = names.pop()
            dark = any(sel.startswith(DARK) for sel in selectors)
            self.assertIn((DARK + ' [data-accent="%s"]' if dark else '[data-accent="%s"]') % name, selectors)

    def test_every_accent_and_its_strong_form_reach_the_bar_on_every_ground_of_its_theme(self):
        ground = grounds()
        self.assertEqual(sorted(ground), ["dark", "light"])
        checked = 0
        for name, themes in accents().items():
            for theme, props in themes.items():
                for fore in ("--accent", "--accent-strong"):
                    for back, colour in list(ground[theme].items()) + [("--accent-wash", props["--accent-wash"])]:
                        with self.subTest(accent=name, theme=theme, colour=fore, ground=back):
                            ratio = contrast(props[fore], colour)
                            self.assertGreaterEqual(ratio, LEAST, "%.2f" % ratio)
                        checked += 1
        self.assertEqual(checked, len(ACCENTS) * 2 * 2 * 3)

    def test_the_sheet_opens_with_one_line_on_adding_an_accent(self):
        first = read("accents.css").splitlines()[0]
        self.assertRegex(first, r"^/\* .*[Tt]o add one.*\*/$")

    def test_the_page_script_knows_the_same_names(self):
        listed = re.search(r"var ACCENTS = \[([^\]]*)\]", read("kit.js"))
        self.assertIsNotNone(listed)
        self.assertEqual(tuple(re.findall(r'"([a-z]+)"', listed.group(1))), ACCENTS)

    def test_the_page_links_the_accents_just_before_the_main_sheet(self):
        sheets = re.findall(r'<link rel="stylesheet" href="/static/([\w.-]+)">', read("index.html"))
        self.assertEqual(sheets[:2], ["accents.css", "board.css"])


class OneAccent(unittest.TestCase):

    def test_the_main_sheet_leaves_the_accent_to_the_accents_sheet_and_the_second_is_the_first(self):
        top = [props for selectors, props in rules(read("board.css")) if selectors in ([":root"], [DARK])]
        self.assertTrue(top)
        for props in top:
            self.assertEqual([k for k in OWN if k in props], [])
        light = next(p for s, p in rules(read("board.css")) if s == [":root"] and "--accent-2" in p)
        self.assertEqual((light["--accent-2"], light["--accent-2-wash"]), ("var(--accent)", "var(--accent-wash)"))
        self.assertFalse(any("--accent-2" in p for s, p in rules(read("board.css")) if s == [DARK]))

    def test_no_sheet_or_script_but_the_accents_holds_the_vermillion(self):
        files = [p for p in sorted(STATIC.glob("*.css")) + sorted(STATIC.glob("*.js")) if p.name != "accents.css"]
        self.assertGreater(len(files), 4)
        found = ["%s: %s" % (p.name, c) for p in files for c in VERMILLION
                 if c.lower() in p.read_text(encoding="utf-8").lower()]
        self.assertEqual(found, [])

    def test_every_rule_that_colours_with_an_accent_names_the_one_family(self):
        files = sorted(STATIC.glob("*.css"))
        self.assertTrue(files)
        names = set()
        for path in files:
            names |= set(re.findall(r"var\((--accent[\w-]*)\)", path.read_text(encoding="utf-8")))
        self.assertTrue(names)
        self.assertLessEqual(names, set(OWN) | {"--accent-2", "--accent-2-wash"})

    def test_the_last_task_type_colour_is_a_hue_none_of_the_other_seven_has(self):
        for selectors, props in rules(read("board.css")):
            if selectors not in ([":root"], [DARK]) or "--ty-7" not in props:
                continue
            with self.subTest(theme=selectors[0]):
                others = [props["--ty-%d" % i] for i in range(7)]
                self.assertNotIn(props["--ty-7"], others)
                self.assertNotIn(props["--ty-7"].upper(), VERMILLION)
                hues = [hue(c) for c in others]
                self.assertGreater(min(abs((hue(props["--ty-7"]) - h + 180) % 360 - 180) for h in hues), 8)


def hue(colour):
    import colorsys
    r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hls(r, g, b)[0] * 360


if __name__ == "__main__":
    unittest.main()
