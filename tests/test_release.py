"""The kit's own release: its version and date in every place that states them, and the three states it says."""
import json
import re
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hitw import __released__, __version__, brand, clock, release

from . import support

ROOT = support.ROOT
RELEASED = datetime.strptime(__released__, "%Y-%m-%d").replace(tzinfo=timezone.utc)
# The pages a person or an agent reads, where a printed version of the tool must be this one.
PAGES = ["README.md", "SECURITY.md", "CONTRIBUTING.md", "AGENTS.md", "llms.txt", "SETUP.md"]


def days_after(days):
    return RELEASED + timedelta(days=days, hours=12)


class TheReleaseFacts(unittest.TestCase):

    def test_the_version_is_the_same_in_the_package_the_manifest_the_changelog_and_the_dashboards_fixture(self):
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        heading = re.search(r"(?m)^## (\S+) · (\S+)$", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
        kit = support.load_json("api", "state.json")["kit"]
        self.assertIsNotNone(heading)
        self.assertEqual({__version__, plugin["version"], heading.group(1), kit["version"]}, {__version__})
        self.assertEqual({__released__, heading.group(2), kit["released"]}, {__released__})

    def test_the_marketplace_entry_sets_no_version_beside_the_manifests(self):
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertTrue(market["plugins"])
        self.assertTrue(all("version" not in entry for entry in market["plugins"]))

    def test_every_page_that_prints_the_tools_version_prints_this_one(self):
        pages = PAGES + ["docs/" + path.name for path in sorted((ROOT / "docs").glob("*.md"))]
        self.assertGreater(len(pages), len(PAGES))
        printed = re.compile(r"\b%s (\d+\.\d+\.\d+)\b" % re.escape(brand.HANDLE))
        for name in pages:
            for found in printed.findall((ROOT / name).read_text(encoding="utf-8")):
                self.assertEqual(found, __version__, name)

    def test_the_version_is_three_whole_numbers_and_the_date_a_real_one(self):
        self.assertIsNotNone(release.parse(__version__))
        self.assertIsNotNone(release.released_on(__released__))

    def test_the_marketplace_and_the_plugin_carry_the_name_the_sentences_use(self):
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual((plugin["name"], market["name"]), (brand.NAME, brand.NAME))
        self.assertIn("%s@%s" % (plugin["name"], market["name"]), release.UPDATE)
        self.assertTrue(release.REFRESH.endswith(" " + market["name"]))


class Versions(unittest.TestCase):

    def test_three_whole_numbers_compare_as_numbers(self):
        self.assertLess(release.parse("0.9.0"), release.parse("0.10.0"))
        self.assertEqual(release.parse("1.2.3"), (1, 2, 3))

    def test_anything_else_is_unknown(self):
        for text in ("", "1.2", "1.2.3.4", "v1.2.3", "1.2.3-beta", "01.2.3", "1.2.x", "1.2.3\n<b>", "1" * 50,
                     None, 1, ["1.2.3"], "١.٢.٣", "1234567.0.0"):
            self.assertIsNone(release.parse(text), repr(text))

    def test_an_unknown_project_version_raises_no_notice(self):
        for text in ("9.9", "banana", "", None, "0.0.1-rc1", "9" * 41):
            found = release.standing(text, RELEASED)
            self.assertEqual((found.behind, found.ahead, found.sentences()), (False, False, []), repr(text))

    def test_an_older_project_is_behind_and_a_newer_one_ahead(self):
        self.assertTrue(release.standing("0.0.9", RELEASED, version="0.1.0").behind)
        self.assertTrue(release.standing("0.1.1", RELEASED, version="0.1.0").ahead)
        same = release.standing("0.1.0", RELEASED, version="0.1.0")
        self.assertEqual((same.behind, same.ahead, same.sentences()), (False, False, []))

    def test_a_hostile_project_version_is_kept_as_cleaned_text_and_never_enters_a_sentence(self):
        found = release.standing("1.0.0\n<script>x</script>" + "y" * 100, RELEASED)
        self.assertEqual(found.sentences(), [])
        self.assertNotIn("\n", found.project_version)
        self.assertLessEqual(len(found.project_version), release.VERSION_MAX)


class TheSentences(unittest.TestCase):

    def test_behind_says_both_versions_and_that_setup_changes_nothing_before_a_yes(self):
        said = release.standing("0.0.9", RELEASED, version="0.1.0").sentences()
        self.assertEqual(said, [release.BEHIND % ("0.0.9", "0.1.0")])
        self.assertIn("/setup", said[0])
        self.assertIn("changes nothing before your yes", said[0])

    def test_ahead_says_both_versions_and_the_two_commands(self):
        said = release.standing("0.2.0", RELEASED, version="0.1.0").sentences()
        self.assertEqual(said, [release.AHEAD % ("0.2.0", "0.1.0")])
        self.assertIn("`%s`" % release.REFRESH, said[0])
        self.assertIn("`%s`" % release.UPDATE, said[0])

    def test_a_version_is_printed_as_its_numbers(self):
        said = release.standing("0.0.9", RELEASED, version="0.1.0").sentences()[0]
        self.assertIn(" 0.0.9, ", said)

    def test_the_sentences_name_no_host(self):
        for sentence in (release.BEHIND, release.AHEAD, release.OLD):
            self.assertIsNone(re.search(r"https?:|www\.|\.com\b|github", sentence, re.I), sentence)


class Age(unittest.TestCase):

    def test_older_than_180_days_by_the_clock_says_how_many_months_and_the_commands(self):
        found = release.standing("0.1.0", days_after(181), version="0.1.0")
        self.assertTrue(found.old)
        self.assertEqual(found.sentences(), [release.OLD % 6])
        self.assertIn("never checks for newer releases itself", found.sentences()[0])
        self.assertIn(release.UPDATE, found.sentences()[0])

    def test_180_days_is_not_old(self):
        found = release.standing("0.1.0", days_after(180), version="0.1.0")
        self.assertEqual((found.old, found.age_days, found.sentences()), (False, 180, []))

    def test_a_clock_before_the_release_raises_nothing(self):
        found = release.standing("0.1.0", RELEASED - timedelta(days=400), version="0.1.0")
        self.assertEqual((found.old, found.age_days, found.sentences()), (False, None, []))

    def test_an_unreadable_release_date_raises_nothing(self):
        for text in ("", "2026-13-40", "soon", "20261202", None):
            found = release.standing("0.1.0", days_after(4000), version="0.1.0", released=text)
            self.assertEqual((found.old, found.age_days), (False, None), repr(text))

    def test_the_age_comes_through_the_clock(self):
        with mock.patch.dict("os.environ", {clock.PIN: days_after(400).isoformat()}):
            self.assertEqual(release.standing("0.1.0", version="0.1.0").age_days, 400)

    def test_months_are_rounded_from_days(self):
        self.assertEqual([release.months(d) for d in (181, 365, 730, 3653)], [6, 12, 24, 120])

    def test_behind_and_old_are_said_together_in_that_order(self):
        said = release.standing("0.0.1", days_after(400), version="0.1.0").sentences()
        self.assertEqual(said, [release.BEHIND % ("0.0.1", "0.1.0"), release.OLD % 13])


class TheReleasePages(unittest.TestCase):

    def test_the_pages_are_the_repositorys_releases_and_one_release_by_its_tag(self):
        self.assertEqual(release.RELEASES, brand.REPOSITORY + "/releases")
        self.assertEqual(release.RELEASE % "0.2.0", brand.REPOSITORY + "/releases/tag/v0.2.0")

    def test_a_project_ahead_links_the_newer_release_and_any_other_the_installed_one(self):
        self.assertEqual(release.standing("0.2.0", RELEASED, version="0.1.0").answer()["release_url"],
                         release.RELEASE % "0.2.0")
        for recorded in ("0.0.9", "0.1.0", None, "banana"):
            self.assertEqual(release.standing(recorded, RELEASED, version="0.1.0").answer()["release_url"],
                             release.RELEASE % "0.1.0", repr(recorded))

    def test_an_installed_version_that_is_not_three_numbers_has_no_release_page(self):
        found = release.standing("0.1.0", RELEASED, version="dev").answer()
        self.assertIsNone(found["release_url"])
        self.assertEqual(found["releases_url"], release.RELEASES)

    def test_a_hostile_project_version_never_enters_a_page_address(self):
        found = release.standing("9.9.9\"><b>x</b>", RELEASED, version="0.1.0").answer()
        self.assertEqual(found["release_url"], release.RELEASE % "0.1.0")

    def test_the_answer_carries_the_sentences_of_the_states_that_hold_in_their_order(self):
        standing = release.standing("0.0.1", days_after(400), version="0.1.0")
        self.assertEqual(standing.answer()["sentences"], standing.sentences())
        self.assertEqual(len(standing.answer()["sentences"]), 2)

    def test_the_answer_reaches_no_network(self):
        source = (ROOT / "lib" / "hitw" / "release.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"^\s*(?:import|from)\s+(?:urllib|http|socket|ssl)\b", source, re.M))


if __name__ == "__main__":
    unittest.main()
