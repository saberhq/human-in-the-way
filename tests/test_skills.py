"""The skills: each folder's SKILL.md names itself and says when to use it; /away schedules and clears its
keep-alives."""
import re
import unittest

from hitw import brand, hook

from . import support

SKILLS = support.ROOT / "skills"
AWAY = SKILLS / "away" / "SKILL.md"
PROMPT = hook.KEEP_ALIVE


def front_matter(text):
    lines = text.split("\n")
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return {}
    values = {}
    for line in lines[1:lines.index("---", 1)]:
        key, _, value = line.partition(":")
        values[key.strip()] = value.strip()
    return values


def folders():
    return sorted(p for p in SKILLS.iterdir() if p.is_dir())


def flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


class EverySkill(unittest.TestCase):

    def test_every_skill_folder_has_a_skill_file_with_its_own_name_and_a_description(self):
        found = folders()
        self.assertGreaterEqual(len(found), 5)
        for folder in found:
            page = folder / "SKILL.md"
            self.assertTrue(page.is_file(), folder.name)
            values = front_matter(page.read_text(encoding="utf-8"))
            self.assertEqual(values.get("name"), folder.name)
            self.assertGreater(len(values.get("description", "")), 40, folder.name)

    def test_no_skill_spells_the_kits_name(self):
        found = folders()
        self.assertGreater(len(found), 0)
        for folder in found:
            self.assertNotIn(brand.NAME.lower(), (folder / "SKILL.md").read_text(encoding="utf-8").lower(), folder.name)


class Away(unittest.TestCase):

    def setUp(self):
        self.text = AWAY.read_text(encoding="utf-8")
        self.flat = flat(AWAY)

    def test_its_description_says_the_words_a_person_uses(self):
        description = front_matter(self.text)["description"]
        for words in ("/away", "away 2h", "keep this warm", "stepping away"):
            self.assertIn(words, description)

    def test_it_schedules_one_shot_prompts_with_cron_create_every_50_minutes_with_two_hours_by_default(self):
        for words in ("`CronCreate`", "`recurring: false`", "every 50 minutes", "2 when they name none",
                      "minute, hour, day and month pinned", "A time on :00 or :30 moves one minute later"):
            self.assertIn(words, self.flat)

    def test_each_prompts_time_is_read_from_the_clock_with_one_command_per_prompt(self):
        for words in ("one command per prompt", "`date -v+50M '+%M %H %d %m'` on macOS",
                      "`date -d '+50 min' '+%M %H %d %m'` elsewhere", "+100 and +150 for the second and the third"):
            self.assertIn(words, self.flat)
        self.assertNotIn("date '+%M %H %d %m'", self.flat)

    def test_its_prompt_is_the_hooks_keep_alive_word_for_word_once_on_a_line_of_its_own(self):
        self.assertEqual([line.strip() for line in self.text.split("\n") if PROMPT in line], [PROMPT])
        self.assertIn("answered `ok` and nothing else", self.flat)
        self.assertIn("an answer the person gives on the dashboard meanwhile waits for their next prompt", self.flat)

    def test_a_return_before_the_last_prompt_deletes_the_pending_ones_first_by_the_listed_ids(self):
        self.assertIn("start the answer by deleting every pending one with the `CronDelete` tool", self.flat)
        self.assertIn("by the ids your earlier reply listed", self.flat)
        self.assertIn("A job that has already run gives an error on delete, which is harmless", self.flat)

    def test_above_three_hours_it_offers_the_task_file_and_compact_first_and_schedules_on_a_yes(self):
        self.assertIn("Above 3 hours, first offer the cheaper road", self.flat)
        self.assertIn("`/compact`", self.flat)
        self.assertIn("Schedule anyway when they say so", self.flat)

    def test_it_says_where_the_jobs_live_what_they_add_and_that_it_is_for_a_one_hour_cache(self):
        for words in ("live only in this session", "closing it drops them", "one prompt and one `ok`",
                      "It is for a one-hour cache", "five minutes or one hour", "do not help"):
            self.assertIn(words, self.flat)

    def test_it_says_what_to_do_without_cron_create(self):
        self.assertIn("no `CronCreate` tool, not even by a tool search", self.flat)

    def test_it_spells_neither_the_handle_nor_the_name_and_stays_under_60_lines(self):
        self.assertIsNone(re.search(r"\b%s\b" % re.escape(brand.HANDLE), self.text))
        self.assertNotIn(brand.NAME, self.text)
        self.assertLess(len(self.text.rstrip("\n").split("\n")), 60)


if __name__ == "__main__":
    unittest.main()
