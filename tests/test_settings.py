"""`settings`: every setting a person may change, shown in three groups and set by name, each checked before anything is
written."""
import json
import os
from unittest import mock

from hitw import accounts, brand, cli, config, paths, release, service, settings, store

from .test_cli import ChoicesCase, call, choose, installed


class Case(ChoicesCase):
    def setUp(self):
        super().setUp()
        self.root = installed(self.project("street-trees", settings=dict(config.default(cli.__version__),
                                                                            pieces={**dict.fromkeys(config.PIECES, False),
                                                                                    "tasks": True, "dashboard": True})))

    @property
    def config_path(self):
        return self.root / paths.LEDGER / paths.CONFIG

    def stored(self):
        return json.loads(self.config_path.read_text(encoding="utf-8"))

    def files(self):
        return {name: (self.root / paths.LEDGER / name).read_bytes() for name in (paths.CONFIG, paths.LOCAL)}


class Show(Case):
    def test_it_prints_three_groups_in_order_each_setting_as_name_equals_value(self):
        code, out, err = call(["settings"], self.root)
        self.assertEqual((code, err), (0, ""))
        lines = out.splitlines()
        heads = [settings.PROJECT_HEAD, settings.MACHINE_HEAD, settings.KIT_HEAD]
        self.assertEqual([line for line in lines if not line.startswith(" ")], heads)
        rows = [line.strip() for line in lines if line.startswith("  ") and " = " in line.split("(")[0]]
        names = [row.split(" = ")[0] for row in rows]
        self.assertEqual(names, ["mark", "accent", "task_types", "pieces", "dashboard.port", "dashboard.remember",
                                 "reads.claude_code", "shared_ok", "other accounts", "service", "version",
                                 "set up with"])

    def test_the_project_group_shows_the_folders_name_carmine_the_types_and_the_pieces_with_how_each_changes(self):
        out = call(["settings"], self.root)[1]
        self.assertIn("  " + settings.MARK_UNSET_ROW % "street-trees", out)
        self.assertIn("  " + settings.ACCENT_ROW % "carmine", out)
        self.assertIn("carmine, vermillion, ochre, green, teal, indigo", out)
        self.assertIn("  " + settings.TYPES_ROW % "build, measure, write, review, research, ops", out)
        self.assertIn("  " + settings.PIECES_ROW % "tasks, dashboard", out)
        self.assertIn("/setup", settings.TYPES_ROW)
        self.assertIn("`%s remove <piece>`" % brand.HANDLE, settings.PIECES_ROW)
        self.assertIn("  " + settings.PROJECT_HOW, out)

    def test_a_set_mark_is_shown_as_set(self):
        call(["settings", "set", "mark=Field notes"], self.root)
        self.assertIn("  " + settings.MARK_ROW % "Field notes", call(["settings"], self.root)[1])

    def test_the_machine_group_is_what_local_show_prints_never_the_key(self):
        choose(self.root, {config.PORT: 24817, config.REMEMBER: True})
        out = call(["settings"], self.root)[1]
        self.assertIn("  dashboard.port = 24817", out)
        self.assertIn("  dashboard.remember = yes (a browser stays signed in for up to 30 days)", out)
        self.assertIn("  " + cli.LOCAL_ROWS[config.READS][1].replace(": ", " = ", 1), out)
        self.assertIn("  " + service.STATUS_ABSENT.replace(": ", " = ", 1), out)
        self.assertIn("  " + settings.MACHINE_HOW, out)
        self.assertNotIn(config.raw_local(self.root)["key"], out)

    def test_with_the_kit_off_here_the_machine_group_says_so_and_the_rest_still_shows(self):
        root = self.project("off", enabled=False)
        code, out, _ = call(["settings"], root)
        self.assertEqual(code, 0)
        self.assertIn(settings.MACHINE_HEAD + "\n  " + cli.LOCAL_OFF + "\n" + settings.KIT_HEAD, out)
        self.assertIn("  " + settings.MARK_UNSET_ROW % "off", out)

    def test_the_kit_group_shows_both_versions_and_the_releases_sentence_when_it_has_one(self):
        out = call(["settings"], self.root)[1]
        self.assertIn("  " + settings.VERSION_ROW % (cli.__version__, cli.__released__), out)
        self.assertIn("  " + settings.SET_UP_ROW % cli.__version__, out)
        self.config_path.write_text(config.dumps(dict(self.stored(), kit_version="0.0.1")), encoding="utf-8")
        out = call(["settings"], self.root)[1]
        self.assertIn("  " + settings.SET_UP_ROW % "0.0.1", out)
        self.assertIn("  " + release.BEHIND % ("0.0.1", cli.__version__), out)
        self.config_path.write_text(config.dumps({k: v for k, v in self.stored().items() if k != "kit_version"}),
                                    encoding="utf-8")
        self.assertIn("  " + settings.SET_UP_ROW % settings.UNKNOWN_VERSION, call(["settings"], self.root)[1])

    def test_showing_writes_nothing(self):
        before = self.files()
        call(["settings"], self.root)
        self.assertEqual(self.files(), before)

    def test_outside_a_project_it_says_the_kit_is_not_on(self):
        bare = self.tmp / "bare"
        bare.mkdir()
        self.assertEqual(call(["settings"], bare), (1, "", cli.OFF + "\n"))


class SetProject(Case):
    def test_mark_and_accent_are_written_in_one_step_every_other_key_kept_in_its_order(self):
        before = self.stored()
        code, out, err = call(["settings", "set", "mark=Field notes", "accent=teal"], self.root)
        self.assertEqual((code, out, err), (0, settings.WRITTEN % "mark=Field notes, accent=teal" + "\n", ""))
        after = self.stored()
        self.assertEqual(list(after), list(before))
        self.assertEqual({k: v for k, v in after.items() if k != "dashboard"},
                         {k: v for k, v in before.items() if k != "dashboard"})
        self.assertEqual(after["dashboard"], {"mark": "Field notes", "accent": "teal"})
        self.assertFalse((self.root / paths.LEDGER / (".%s.new" % paths.CONFIG)).exists())
        cfg = config.load(self.root)
        self.assertEqual((cfg.mark, cfg.accent, cfg.problems), ("Field notes", "teal", []))

    def test_each_accent_on_the_list_is_taken(self):
        for name in reversed(config.ACCENTS):
            self.assertEqual(call(["settings", "set", "accent=" + name], self.root)[0], 0, name)
            self.assertEqual(config.load(self.root).accent, name)

    def test_a_mark_loses_its_outer_spaces_and_an_empty_one_takes_the_key_out(self):
        call(["settings", "set", "mark=  Field notes "], self.root)
        self.assertEqual(self.stored()["dashboard"]["mark"], "Field notes")
        code, out, _ = call(["settings", "set", "mark="], self.root)
        self.assertEqual((code, out), (0, settings.WRITTEN % (settings.UNSET % "mark") + "\n"))
        self.assertNotIn("mark", self.stored()["dashboard"])

    def test_an_unchanged_value_writes_nothing(self):
        call(["settings", "set", "mark=Field notes", "accent=teal"], self.root)
        before = self.config_path.read_bytes()
        inode = os.stat(self.config_path).st_ino
        for pairs in (["accent=teal"], ["mark=Field  notes"], ["mark=Field notes", "accent=teal"]):
            self.assertEqual(call(["settings", "set"] + pairs, self.root), (0, settings.SAME + "\n", ""), pairs)
        self.assertEqual((self.config_path.read_bytes(), os.stat(self.config_path).st_ino), (before, inode))

    def test_carmine_where_none_is_set_writes_nothing(self):
        before = self.config_path.read_bytes()
        self.assertEqual(call(["settings", "set", "accent=carmine", "mark="], self.root)[1], settings.SAME + "\n")
        self.assertEqual(self.config_path.read_bytes(), before)

    def test_only_the_changed_setting_is_named(self):
        call(["settings", "set", "accent=teal"], self.root)
        self.assertEqual(call(["settings", "set", "accent=teal", "mark=x"], self.root)[1], settings.WRITTEN % "mark=x" + "\n")

    def test_a_bad_entry_of_the_file_is_mended_by_writing_its_default(self):
        self.config_path.write_text(config.dumps(dict(self.stored(), dashboard={"accent": "red"})), encoding="utf-8")
        self.assertEqual(call(["settings", "set", "accent=carmine"], self.root)[0], 0)
        self.assertEqual(self.stored()["dashboard"], {"accent": "carmine"})
        self.assertEqual(config.load(self.root).problems, [])


class Refusals(Case):
    def refused(self, pairs, said, root=None):
        root = root or self.root
        before = {name: (root / paths.LEDGER / name).read_bytes() for name in (paths.CONFIG, paths.LOCAL)
                  if (root / paths.LEDGER / name).exists()}
        self.assertEqual(call(["settings", "set"] + pairs, root), (1, "", said + "\n"), pairs)
        after = {name: (root / paths.LEDGER / name).read_bytes() for name in (paths.CONFIG, paths.LOCAL)
                 if (root / paths.LEDGER / name).exists()}
        self.assertEqual(after, before, pairs)

    def test_an_unknown_name_or_a_pair_without_a_value_names_every_setting(self):
        for pairs in (["colour=red"], ["dashboard.mark=x"], ["Mark=x"], ["mark"], ["accent=teal", "task_types=x"]):
            self.refused(pairs, settings.UNKNOWN)
        for name in config.PROJECT_SETTINGS + config.CHOICES:
            self.assertIn(name, settings.UNKNOWN)

    def test_a_name_twice_is_refused(self):
        self.refused(["accent=teal", "accent=ochre"], config.CHOICE_TWICE % "accent")
        self.refused(["reads.claude_code=yes", "reads.claude_code=no"], config.CHOICE_TWICE % "reads.claude_code")

    def test_an_accent_off_the_list_is_refused_with_the_list(self):
        for value in ("red", "Teal", "", " teal", "#A62B4D"):
            self.refused(["accent=" + value], settings.REFUSED[config.ACCENT_UNKNOWN])
        self.assertIn(", ".join(config.ACCENTS), settings.REFUSED[config.ACCENT_UNKNOWN])

    def test_a_title_over_40_characters_is_refused(self):
        self.refused(["mark=" + "x" * 41], settings.REFUSED[config.MARK_TOO_LONG])

    def test_a_title_with_a_hidden_character_is_refused(self):
        for value in ("a\nb", "a\tb", "a\x07b", "a​b", "‮ab", "ab"):
            self.refused(["mark=" + value], settings.REFUSED[config.MARK_HIDDEN])

    def test_one_bad_pair_writes_none_of_the_good_ones(self):
        self.refused(["mark=Field notes", "accent=red"], settings.REFUSED[config.ACCENT_UNKNOWN])
        self.refused(["accent=teal", "dashboard.port=80"], config.CHOICE_BAD_PORT)
        self.refused(["accent=teal", "dashboard.remember=yes"], config.REMEMBER_NEEDS_PORT)

    def test_a_file_that_cannot_take_the_write_is_refused_and_left_as_it_is(self):
        good = self.stored()
        self.config_path.write_text(config.dumps(dict(good, dashboard=["x"])), encoding="utf-8")
        self.refused(["accent=teal"], settings.REFUSED[settings.NOT_AN_OBJECT])
        self.config_path.write_text(config.dumps(dict(good, v=config.VERSION + 1)), encoding="utf-8")
        self.refused(["accent=teal"], settings.REFUSED[settings.NEWER])
        self.config_path.write_text("{", encoding="utf-8")
        self.refused(["accent=teal"], settings.REFUSED[settings.NO_CONFIG])

    def test_with_the_kit_off_here_nothing_is_written(self):
        root = self.project("off", enabled=False)
        self.refused(["reads.claude_code=yes"], cli.LOCAL_OFF, root)
        code, _, err = call(["settings", "set", "accent=teal"], root)
        self.assertEqual(code, 1)
        self.assertEqual(config.load(root).accent, "carmine")


class SetMachine(Case):
    """This machine's names go through the code `local set` runs: the same check, refusals and sentences."""

    def test_a_choice_is_written_as_local_set_writes_it(self):
        before = config.raw_local(self.root)
        code, out, err = call(["settings", "set", "dashboard.port=24817", "reads.claude_code=yes"], self.root)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, cli.LOCAL_SET % "dashboard.port=24817, reads.claude_code=yes" + "\n"
                         + config.PORT_CHANGED + "\n")
        after = config.raw_local(self.root)
        self.assertEqual(after["choices"], {config.PORT: 24817, config.READS: True})
        self.assertEqual({k: v for k, v in after.items() if k != "choices"}, before)

    def test_the_same_refusals_as_local_set(self):
        with mock.patch.object(accounts, "count", return_value=accounts.Count(1, guest=True)):
            for pairs in (["dashboard.port=24817"], ["dashboard.port=80"], ["reads.claude_code=maybe"],
                          ["dashboard.remember=yes"]):
                local = call(["local", "set"] + pairs, self.root)
                self.assertEqual(local[0], 1, pairs)
                self.assertEqual(call(["settings", "set"] + pairs, self.root), local, pairs)

    def test_an_unchanged_choice_writes_nothing(self):
        choose(self.root, {config.READS: True})
        before = self.files()
        self.assertEqual(call(["settings", "set", "reads.claude_code=yes"], self.root), (0, settings.SAME + "\n", ""))
        self.assertEqual(self.files(), before)

    def test_a_project_setting_and_a_choice_are_written_together(self):
        code, out, _ = call(["settings", "set", "accent=indigo", "reads.claude_code=yes"], self.root)
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [settings.WRITTEN % "accent=indigo", cli.LOCAL_SET % "reads.claude_code=yes"])
        self.assertEqual((config.load(self.root).accent, config.load_local(self.root).choices),
                         ("indigo", {config.READS: True}))

    def test_local_set_is_as_it_was(self):
        code, out, _ = call(["local", "set", "reads.claude_code=yes"], self.root)
        self.assertEqual((code, out), (0, cli.LOCAL_SET % "reads.claude_code=yes" + "\n"))
        self.assertEqual(call(["local", "set", "reads.claude_code=yes"], self.root)[1], cli.LOCAL_SAME + "\n")


class Put(Case):
    """`settings.put`, the one write both the tool and the dashboard use."""

    def test_it_writes_under_the_records_lock_and_refuses_while_the_kit_is_off(self):
        self.assertEqual(settings.put(self.root, {"accent": "green"}), (["accent"], None))
        root = self.project("off", enabled=False)
        with self.assertRaises(store.Closed):
            settings.put(root, {"accent": "green"})

    def test_a_bad_value_is_refused_before_the_file_is_opened(self):
        with mock.patch.object(config, "raw_config", side_effect=AssertionError("opened")):
            self.assertEqual(settings.put(self.root, {"accent": "red"}), ([], config.ACCENT_UNKNOWN))
            self.assertEqual(settings.put(self.root, {"colour": "x"}), ([], config.SETTING_UNKNOWN))

    def test_every_refusal_word_has_its_sentence_and_each_says_nothing_was_written(self):
        words = [config.SETTING_UNKNOWN, config.MARK_TOO_LONG, config.MARK_HIDDEN, config.ACCENT_UNKNOWN,
                 settings.NO_CONFIG, settings.NOT_AN_OBJECT, settings.NEWER]
        self.assertEqual(sorted(settings.REFUSED), sorted(words))
        for word in words:
            self.assertTrue(settings.REFUSED[word].startswith("Nothing was written: "), word)

    def test_the_command_is_in_the_tools_help(self):
        code, out, _ = call(["--help"], self.root)
        self.assertEqual(code, 0)
        self.assertIn("settings", out)
