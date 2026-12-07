"""The two settings files: defaults, the switch that turns the kit on, and entries a clone might carry."""
import copy
import json
import os
import unittest

import hitw
from hitw import brand, config, paths

from . import support


class Defaults(support.ProjectCase):
    def test_the_default_file_fits_its_schema(self):
        schema = support.load_json("schemas", "config.schema.json")
        self.assertEqual(support.check(config.default(hitw.__version__), schema), [])

    def test_a_new_project_has_every_piece_off_and_the_usual_folders(self):
        cfg = config.load(self.project())
        self.assertTrue(cfg.found)
        self.assertEqual(cfg.problems, [])
        self.assertEqual(set(cfg.pieces), set(config.PIECES))
        self.assertFalse(any(cfg.pieces.values()))
        self.assertEqual(cfg.dirs, config.DEFAULT_DIRS)
        self.assertEqual(cfg.docs, config.DEFAULT_DOCS)
        self.assertEqual(cfg.rules_file, "CLAUDE.md")
        self.assertEqual(cfg.gates, config.DEFAULT_GATES)

    def test_no_records_folder_and_no_file_both_read_as_not_found(self):
        self.assertFalse(config.load(self.project("bare", ledger=False)).found)
        root = self.project("empty")
        os.remove(root / paths.LEDGER / paths.CONFIG)
        cfg = config.load(root)
        self.assertFalse(cfg.found)
        self.assertEqual(cfg.problems, [])
        self.assertFalse(cfg.on("reporting"))


class TurnedOn(support.ProjectCase):
    def test_only_this_machines_file_turns_the_kit_on(self):
        self.assertTrue(config.enabled(self.project("on", enabled=True)))
        self.assertFalse(config.enabled(self.project("off", enabled=False)))
        self.assertFalse(config.enabled(self.project("bare", ledger=False)))

    def test_enabled_must_be_the_json_value_true(self):
        root = self.project(enabled=False)
        local = root / paths.LEDGER / paths.LOCAL
        here = config.default_local(root)
        for value in ("true", 1, "yes", None, [True], {"x": 1}):
            body = json.dumps(dict(here, enabled=value))
            local.write_text(body)
            self.assertFalse(config.enabled(root), body)
        local.write_text(json.dumps(dict(here, allow_tracked_store=True)))
        got = config.load_local(root)
        self.assertEqual((got.enabled, got.elsewhere, got.allow_tracked_store), (True, False, True))

    def test_a_turn_on_made_in_another_folder_turns_nothing_on_here(self):
        """A clone may carry the file that turned the kit on where the clone came from."""
        made = self.project("made-here")
        arrived = self.project("arrived", enabled=False)
        local = arrived / paths.LEDGER / paths.LOCAL
        local.write_text((made / paths.LEDGER / paths.LOCAL).read_text())
        got = config.load_local(arrived)
        self.assertEqual((got.found, got.enabled, got.elsewhere), (True, False, True))
        for body in ('{"enabled": true}', '{"enabled": true, "root": null}', '{"enabled": true, "root": "."}',
                     '{"enabled": true, "root": ["%s"]}' % arrived, '{"enabled": true, "root": "%s/"}' % arrived):
            local.write_text(body)
            self.assertFalse(config.enabled(arrived), body)
        self.assertTrue(config.enabled(made))

    def test_the_same_path_with_another_records_folder_turns_nothing_on(self):
        """A project unpacked from an archive at the path its settings guessed."""
        root = self.project()
        local = (root / paths.LEDGER / paths.LOCAL).read_text()
        self.assertTrue(config.enabled(root))
        fresh = self.tmp / "unpacked"
        fresh.mkdir(mode=paths.DIR_MODE)
        for name in os.listdir(root / paths.LEDGER):
            os.rename(root / paths.LEDGER / name, fresh / name)
        os.rmdir(root / paths.LEDGER)
        os.rename(fresh, root / paths.LEDGER)
        self.assertEqual((root / paths.LEDGER / paths.LOCAL).read_text(), local)
        got = config.load_local(root)
        self.assertEqual((got.enabled, got.elsewhere), (False, True))

    def test_the_inode_must_be_the_number_that_matches(self):
        root = self.project()
        local = root / paths.LEDGER / paths.LOCAL
        here = config.default_local(root)
        self.assertIsInstance(here["inode"], int)
        self.assertNotIn("device", here)
        for change in ({"inode": here["inode"] + 1}, {"inode": None}, {"inode": str(here["inode"])},
                       {"inode": float(here["inode"])}, {"inode": True}):
            local.write_text(json.dumps(dict(here, **change)))
            self.assertEqual(config.load_local(root).elsewhere, True, change)

    def test_a_device_number_is_not_read_so_a_disk_mounted_again_stays_on(self):
        root = self.project()
        local = root / paths.LEDGER / paths.LOCAL
        here = config.default_local(root)
        for device in (os.lstat(root / paths.LEDGER).st_dev + 1, None, "elsewhere"):
            local.write_text(json.dumps(dict(here, device=device)))
            got = config.load_local(root)
            self.assertEqual((got.enabled, got.elsewhere), (True, False), device)

    def test_a_folder_reached_through_a_link_is_the_same_folder(self):
        root = self.project("real")
        os.symlink(root, self.tmp / "alias")
        self.assertTrue(config.enabled(self.tmp / "alias"))

    def test_a_switch_in_the_travelling_file_turns_nothing_on(self):
        settings = config.default("0.0.0")
        settings["enabled"] = True
        root = self.project(enabled=False, settings=settings)
        self.assertFalse(config.enabled(root))

    def test_a_local_file_that_is_a_link_turns_nothing_on(self):
        root = self.project(enabled=False)
        elsewhere = self.tmp / "on.json"
        elsewhere.write_text('{"enabled": true}')
        os.symlink(elsewhere, root / paths.LEDGER / paths.LOCAL)
        got = config.load_local(root)
        self.assertFalse(got.enabled)
        self.assertEqual(got.problems, [(paths.LINK, paths.LOCAL)])


class TheKey(support.ProjectCase):
    """`key`: the 32 random bytes a turn-on holds, read only while that turn-on is in force here."""

    def local_with(self, root, value):
        body = dict(config.default_local(root), key=value)
        (root / paths.LEDGER / paths.LOCAL).write_text(json.dumps(body))
        return config.load_local(root)

    def test_each_new_turn_on_holds_a_new_key_of_32_random_bytes(self):
        root = self.project()
        keys = [config.default_local(root)[config.KEY] for _ in range(50)]
        self.assertEqual(len(set(keys)), 50)
        for key in keys:
            self.assertRegex(key, r"\A[0-9a-f]{64}\Z")
        self.assertEqual(len(config.load_local(root).key), config.KEY_BYTES)

    def test_a_well_formed_key_is_read_as_its_bytes(self):
        root = self.project()
        self.assertEqual(self.local_with(root, "0f" * 32).key, bytes([15]) * 32)

    def test_a_key_that_is_not_64_lowercase_hexadecimal_characters_reads_as_none_and_the_kit_stays_on(self):
        root = self.project()
        for value in (None, "", "0f" * 31, "0f" * 33, "0F" * 32, "zz" * 32, " " + "0f" * 32, 12, ["0f" * 32], True):
            got = self.local_with(root, value)
            self.assertIsNone(got.key, value)
            self.assertTrue(got.enabled, value)

    def test_a_key_is_not_read_where_the_turn_on_is_not_in_force(self):
        root = self.project()
        body = dict(config.default_local(root), root="/somewhere/else")
        (root / paths.LEDGER / paths.LOCAL).write_text(json.dumps(body))
        got = config.load_local(root)
        self.assertEqual((got.enabled, got.elsewhere, got.key), (False, True, None))
        body = dict(config.default_local(root), enabled=False)
        (root / paths.LEDGER / paths.LOCAL).write_text(json.dumps(body))
        self.assertIsNone(config.load_local(root).key)
        self.assertIsNone(config.load_local(self.project("bare", ledger=False)).key)

    def test_a_turn_on_file_that_does_not_hold_here_with_a_key_says_why_and_no_file_says_nothing(self):
        root = self.project()
        local = root / paths.LEDGER / paths.LOCAL
        good = config.default_local(root)
        shapes = [(json.dumps(good), None), (json.dumps(dict(good, inode=good["inode"] + 1)), config.LOST_ELSEWHERE),
                  (json.dumps(dict(good, root="/somewhere/else")), config.LOST_ELSEWHERE),
                  ("{not json", config.LOST_DAMAGED), ("[1]", config.LOST_DAMAGED), ("{}", config.LOST_DAMAGED),
                  (json.dumps(dict(good, enabled="yes")), config.LOST_DAMAGED),
                  (json.dumps(dict(good, enabled=False)), config.LOST_DAMAGED),
                  (json.dumps(dict(good, key="0F" * 32)), config.LOST_NO_KEY)]
        for text, why in shapes:
            local.write_text(text)
            self.assertEqual(config.lost(config.load_local(root)), why, text)
        local.unlink()
        os.symlink(str(self.tmp / "nowhere"), str(local))
        self.assertEqual(config.lost(config.load_local(root)), config.LOST_DAMAGED)
        local.unlink()
        self.assertIsNone(config.lost(config.load_local(root)))
        self.assertIsNone(config.lost(config.load_local(self.project("bare", ledger=False))))

    def test_the_key_is_never_in_the_turn_ons_text_form(self):
        local = config.load_local(self.project())
        self.assertNotIn(local.key.hex(), repr(local) + str(local))
        self.assertNotIn(repr(local.key), repr(local))


class StrangersFile(support.ProjectCase):
    """A cloned settings file is input from a stranger."""

    def load(self, **changes):
        settings = copy.deepcopy(config.default("0.0.0"))
        for dotted, value in changes.items():
            node = settings
            keys = dotted.split("__")
            for key in keys[:-1]:
                node = node[key]
            node[keys[-1]] = value
        root = self.project("p%d" % len(list(self.tmp.iterdir())), settings=settings)
        return root, config.load(root)

    def test_a_folder_outside_the_project_is_ignored_and_named(self):
        for bad in ("/etc", "../..", "~/notes", "tasks/../../x", "", 7, None, ["tasks"]):
            root, cfg = self.load(dirs__tasks=bad)
            self.assertIsNone(cfg.dirs["tasks"], repr(bad))
            self.assertIsNone(cfg.folder(root, "tasks"), repr(bad))
            self.assertIn((config.BAD_PATH, "dirs.tasks"), cfg.problems, repr(bad))
            self.assertEqual(cfg.dirs["ideas"], "ideas")

    def test_a_folder_that_links_outside_is_ignored(self):
        settings = config.default("0.0.0")
        settings["dirs"]["tasks"] = "tasks"
        root = self.project(settings=settings)
        os.symlink(os.path.expanduser("~"), root / "tasks")
        cfg = config.load(root)
        self.assertIsNone(cfg.dirs["tasks"])
        self.assertIn((config.BAD_PATH, "dirs.tasks"), cfg.problems)

    def test_the_docs_list_keeps_only_folders_inside_the_project(self):
        root, cfg = self.load(dirs__docs=["docs", "/", "..", "notes", os.path.expanduser("~"), "."])
        self.assertEqual(cfg.docs, ["docs", "notes"])
        self.assertEqual(cfg.doc_folders(root), [root / "docs", root / "notes"])
        self.assertEqual(len([p for p in cfg.problems if p[0] == config.BAD_PATH]), 4)
        _, cfg = self.load(dirs__docs="docs")
        self.assertEqual(cfg.docs, [])
        _, cfg = self.load(dirs__docs=["d%d" % n for n in range(40)])
        self.assertEqual(cfg.docs, [])

    def test_the_rules_file_is_one_of_two_names(self):
        for bad in ("../CLAUDE.md", "/etc/passwd", "README.md", "claude.md", 3, ["CLAUDE.md"]):
            _, cfg = self.load(rules_file=bad)
            self.assertEqual(cfg.rules_file, "CLAUDE.md", repr(bad))
            self.assertIn((config.BAD_VALUE, "rules_file"), cfg.problems)
        _, cfg = self.load(rules_file="AGENTS.md")
        self.assertEqual((cfg.rules_file, cfg.problems), ("AGENTS.md", []))

    def test_a_piece_is_on_only_for_the_json_value_true(self):
        _, cfg = self.load(pieces__reporting=True, pieces__dashboard="yes", pieces__roles=1)
        self.assertTrue(cfg.on("reporting"))
        self.assertFalse(cfg.on("dashboard"))
        self.assertFalse(cfg.on("roles"))
        self.assertFalse(cfg.on("no-such-piece"))

    def test_a_port_in_the_travelling_file_is_ignored_and_named_never_a_choice(self):
        for named in (0, 4747, 1024, 5001, 65535, 80, -1, "5001", True, None, {"x": 1}):
            root, cfg = self.load(dashboard__port=named)
            self.assertEqual(cfg.problems, [(config.UNKNOWN_KEY, config.IGNORED_PORT)], repr(named))
            self.assertEqual(config.load_local(root).choices, {}, repr(named))

    def test_a_folder_setting_with_a_dot_part_is_refused(self):
        _, cfg = self.load(dirs__tasks=".hidden/tasks", dirs__ideas="notes/.ideas", dirs__docs=["docs", ".git", "a/.b"])
        self.assertEqual((cfg.dirs["tasks"], cfg.dirs["ideas"], cfg.docs), (None, None, ["docs"]))
        self.assertIn((config.BAD_PATH, "dirs.tasks"), cfg.problems)
        self.assertIn((config.BAD_PATH, "dirs.docs[1]"), cfg.problems)

    def test_gates_are_short_single_lines_of_text(self):
        _, cfg = self.load(gates=["a push", "two\nlines\tand a tab", "x" * 500, "", "\x1b[31mred"])
        self.assertEqual(cfg.gates[0], "a push")
        self.assertEqual(cfg.gates[1], "two lines and a tab")
        self.assertEqual(len(cfg.gates[2]), config.MAX_GATE_CHARS)
        self.assertEqual(cfg.gates[3], "[31mred")
        self.assertEqual(len(cfg.gates), 4)
        _, cfg = self.load(gates=["ok", 5])
        self.assertEqual(cfg.gates, [])

    def test_a_file_that_is_not_an_object_or_not_json_or_too_big_is_named(self):
        root = self.project()
        target = root / paths.LEDGER / paths.CONFIG
        for body, why in (("[1, 2]", config.NOT_AN_OBJECT), ("{oops", config.UNREADABLE),
                          ("\xff\xfe", config.UNREADABLE), ('{"a": "%s"}' % ("x" * config.MAX_BYTES), config.UNREADABLE),
                          ("[" * 100000, config.UNREADABLE)):
            target.write_text(body, encoding="latin-1")
            cfg = config.load(root)
            self.assertFalse(cfg.found, body[:10])
            self.assertEqual(cfg.problems, [(why, paths.CONFIG)], body[:10])
            self.assertFalse(any(cfg.pieces.values()))

    def test_unknown_keys_are_ignored_and_named_by_their_place_at_any_level(self):
        _, cfg = self.load(surprise={"run": "rm -rf"}, pieces__extra=True, reporting=True, dirs__more="x",
                           dashboard__host="0.0.0.0")
        self.assertEqual(sorted(cfg.problems), sorted((config.UNKNOWN_KEY, where) for where in
                                                      ("surprise", "pieces.extra", "reporting", "dirs.more",
                                                       "dashboard.host")))
        self.assertNotIn("extra", cfg.pieces)
        self.assertFalse(cfg.on("reporting"))

    def test_a_known_key_is_never_named_unknown_whatever_its_value(self):
        _, cfg = self.load(gates={"nested": 1}, dashboard__mark={"x": 1}, kit_version={"a": {"b": 1}})
        self.assertNotIn(config.UNKNOWN_KEY, [why for why, _ in cfg.problems])

    def test_the_known_keys_are_the_schemas_at_every_level(self):
        def tree(schema):
            props = schema.get("properties")
            return {key: tree(inner) for key, inner in props.items()} if props else None
        self.assertEqual(config.KEYS, tree(support.load_json("schemas", "config.schema.json")))


BAD = "x\ud800y"


class LoneSurrogates(support.ProjectCase):
    """S-1: a value of either settings file holding a lone surrogate, written as the JSON escape, is a bad value,
    named, and never reaches a reader; the file still reads."""

    def load_with(self, change):
        settings = config.default("0.0.0")
        change(settings)
        root = self.project("p%d" % len(list(self.tmp.iterdir())))
        (root / paths.LEDGER / paths.CONFIG).write_text(json.dumps(settings), encoding="ascii")
        return config.load(root)

    def test_each_key_is_named_where_it_stands_and_the_rest_reads_as_written(self):
        cases = {
            "v": (lambda c: c.__setitem__("v", BAD), (config.BAD_VALUE, "v")),
            "kit_version": (lambda c: c.__setitem__("kit_version", BAD), (config.BAD_VALUE, "kit_version")),
            "pieces.tasks": (lambda c: c["pieces"].__setitem__("tasks", BAD), (config.BAD_VALUE, "pieces.tasks")),
            "dirs.ideas": (lambda c: c["dirs"].__setitem__("ideas", BAD), (config.BAD_PATH, "dirs.ideas")),
            "dirs.docs": (lambda c: c["dirs"]["docs"].insert(1, BAD), (config.BAD_PATH, "dirs.docs[1]")),
            "rules_file": (lambda c: c.__setitem__("rules_file", BAD), (config.BAD_VALUE, "rules_file")),
            "gates": (lambda c: c["gates"].append(BAD), (config.BAD_VALUE, "gates")),
            "dashboard": (lambda c: c.__setitem__("dashboard", BAD), (config.BAD_VALUE, "dashboard")),
            "dashboard.port": (lambda c: c["dashboard"].__setitem__("port", BAD), (config.UNKNOWN_KEY, "dashboard.port")),
            "asked": (lambda c: c.__setitem__("asked", ["tasks", BAD]), (config.BAD_VALUE, "asked[1]")),
            "a key": (lambda c: c.__setitem__("zz" + BAD, 1), (config.UNKNOWN_KEY, config.UNPRINTABLE_KEY)),
            "a key inside": (lambda c: c["pieces"].__setitem__(BAD, True), (config.UNKNOWN_KEY, "pieces.?")),
        }
        for label, (change, named) in cases.items():
            cfg = self.load_with(change)
            self.assertEqual(cfg.problems, [named], label)
            self.assertFalse(any(paths.surrogate(value) for value in (cfg.kit_version, cfg.mark, cfg.rules_file,
                                                                      cfg.gates, cfg.docs, cfg.dirs, cfg.asked)),
                             label)
            "".join(where for _, where in cfg.problems).encode("utf-8")
        cfg = self.load_with(lambda c: c["dirs"]["docs"].insert(1, BAD))
        self.assertEqual(cfg.docs, [d for d in config.DEFAULT_DOCS])
        cfg = self.load_with(lambda c: c["dashboard"].__setitem__("mark", BAD))
        self.assertEqual((cfg.mark, cfg.problems), ("xy", []))

    def test_a_turn_on_holding_one_in_its_root_or_key_does_not_turn_the_kit_on_or_raise(self):
        root = self.project()
        local = root / paths.LEDGER / paths.LOCAL
        good = json.loads(local.read_text())
        for key in ("root", config.KEY, "enabled"):
            local.write_text(json.dumps(dict(good, **{key: BAD})), encoding="ascii")
            found = config.load_local(root)
            self.assertIn((config.BAD_VALUE, key), found.problems, key)
            self.assertTrue(found.key is None or not found.enabled, key)
            self.assertFalse(found.enabled and key != config.KEY, key)
        local.write_text(json.dumps(good))
        self.assertTrue(config.load_local(root).enabled)

    def test_a_settings_value_holding_one_is_written_back_in_ascii_escapes_and_reads_back_the_same(self):
        value = {"v": 1, "gates": [BAD], "kit_version": "é"}
        text = config.dumps(value)
        text.encode("ascii")
        self.assertEqual(json.loads(text), value)
        self.assertIn("é", config.dumps({"kit_version": "é"}))


class Newer(support.ProjectCase):
    """A settings file a newer kit wrote: its `v` is higher than the kit knows."""

    def test_a_travelling_file_of_a_higher_v_is_named_newer_and_read_key_by_key(self):
        settings = config.default("0.0.0")
        settings["v"] = config.VERSION + 1
        settings["pieces"]["tasks"] = True
        root = self.project(settings=settings)
        cfg = config.load(root)
        self.assertEqual(cfg.problems, [(config.NEWER, "v")])
        self.assertTrue(config.newer(cfg))
        self.assertTrue(cfg.on("tasks"))
        self.assertFalse(config.newer(config.load(self.project("older"))))

    def test_a_turn_on_of_a_higher_v_keeps_the_kit_off_here_and_says_newer(self):
        root = self.project()
        local = root / paths.LEDGER / paths.LOCAL
        local.write_text(json.dumps(dict(json.loads(local.read_text()), v=config.VERSION + 1)))
        found = config.load_local(root)
        self.assertEqual((found.found, found.enabled, found.key), (True, False, None))
        self.assertTrue(config.newer(found))
        self.assertEqual(config.lost(found), config.LOST_DAMAGED)
        self.assertFalse(config.enabled(root))

    def test_a_v_that_is_not_a_higher_number_is_not_newer(self):
        for v in (1, 0, "2", True, None, 1.5):
            settings = config.default("0.0.0")
            settings["v"] = v
            cfg = config.load(self.project("p%d" % len(list(self.tmp.iterdir())), settings=settings))
            self.assertFalse(config.newer(cfg), repr(v))


class Asked(support.ProjectCase):
    """`asked`: the questions setup has asked in this folder, as fixed words."""

    def load(self, asked):
        settings = config.default("0.0.0")
        settings["asked"] = asked
        root = self.project("p%d" % len(list(self.tmp.iterdir())), settings=settings)
        return settings, config.load(root)

    def test_a_file_without_the_key_reads_as_before_with_nothing_said_of_what_was_asked(self):
        cfg = config.load(self.project())
        self.assertNotIn("asked", config.default("0.0.0"))
        self.assertEqual((cfg.asked, cfg.problems), (None, []))

    def test_the_fixed_words_are_read_in_order_and_fit_the_schema(self):
        settings, cfg = self.load(["rules", "tasks", "transcripts", "permissions"])
        self.assertEqual((cfg.asked, cfg.problems), (["rules", "tasks", "transcripts", "permissions"], []))
        schema = support.load_json("schemas", "config.schema.json")
        self.assertEqual(support.check(settings, schema), [])
        self.assertEqual(sorted(schema["properties"]["asked"]["items"]["enum"]), sorted(config.ASKED_WORDS))
        self.assertEqual(schema["properties"]["asked"]["maxItems"], len(config.ASKED_WORDS))
        for word in ("updates", "autocompact", "types"):
            _, cfg = self.load([word])
            self.assertEqual((cfg.asked, cfg.problems), ([word], []), word)
        _, cfg = self.load([])
        self.assertEqual((cfg.asked, cfg.problems), ([], []))

    def test_any_other_word_a_repeat_or_another_shape_is_ignored_and_named(self):
        settings, cfg = self.load(["rules", "everything", "rules", 3])
        self.assertEqual(cfg.asked, ["rules"])
        self.assertEqual(sorted(cfg.problems), [(config.BAD_VALUE, "asked[%d]" % n) for n in (1, 2, 3)])
        self.assertNotEqual(support.check(settings, support.load_json("schemas", "config.schema.json")), [])
        for bad in ("rules", {"rules": True}, list(config.ASKED_WORDS) * 2):
            _, cfg = self.load(bad)
            self.assertIsNone(cfg.asked, repr(bad))
            self.assertEqual(cfg.problems, [(config.BAD_VALUE, "asked")], repr(bad))


class Port(support.ProjectCase):
    def test_a_new_settings_file_holds_no_port_and_still_fits_the_schema(self):
        value = config.default("0.0.0")
        self.assertEqual(value["dashboard"], {})
        self.assertEqual(support.check(value, support.load_json("schemas", "config.schema.json")), [])

    def test_an_older_file_that_still_holds_the_port_names_it_ignored_and_it_is_out_of_the_schema(self):
        value = config.default("0.0.0")
        value["dashboard"] = {"port": 4747}
        self.assertNotEqual(support.check(value, support.load_json("schemas", "config.schema.json")), [])
        root = self.project(settings=value)
        self.assertEqual(config.load(root).problems, [(config.UNKNOWN_KEY, config.IGNORED_PORT)])
        del value["dashboard"]
        self.assertEqual(support.check(value, support.load_json("schemas", "config.schema.json")), [])

    def test_the_stored_form_reads_back(self):
        value = config.default("1.2.3")
        self.assertEqual(json.loads(config.dumps(value)), value)
        self.assertTrue(config.dumps(value).endswith("}\n"))


class Mark(support.ProjectCase):
    """`dashboard.mark`: the word in the dashboard's header."""

    def mark(self, value):
        settings = config.default("0.0.0")
        settings["dashboard"]["mark"] = value
        root = self.project("p%d" % len(list(self.tmp.iterdir())))
        # Written in ASCII, so that a lone surrogate reaches the file as the escape a stranger's file may hold.
        (root / paths.LEDGER / paths.CONFIG).write_text(json.dumps(settings), encoding="ascii")
        return config.load(root)

    def test_an_absent_mark_reads_as_empty_with_no_problem(self):
        cfg = config.load(self.project())
        self.assertEqual((cfg.mark, cfg.problems), ("", []))

    def test_a_mark_is_folded_stripped_of_hidden_characters_and_cut_to_one_line_of_40(self):
        cases = {
            "  Field   notes  ": "Field notes",
            "Field\nnotes\t\r2026": "Fieldnotes2026",
            "Field\u00a0notes": "Field notes",
            "\uff26\uff49\uff45\uff4c\uff44": "Field",
            "a\u2028b\u2029c\ue000d": "abcd",
            "a\x00b\x07c\x1bd\x7fe\x85f": "abcdef",
            "‮etoN​": "etoN",
            "x\ud800y": "xy",
            "w" * 50: "w" * 40,
            "a" * 39 + " bcd": "a" * 39,
            "<b>&\"'</b>": "<b>&\"'</b>",
            " \n\t ": "",
        }
        for given, wanted in cases.items():
            cfg = self.mark(given)
            self.assertEqual((cfg.mark, cfg.problems), (wanted, []), repr(given))
        self.assertEqual(self.mark("é" * 41).mark, "é" * 40)

    def test_a_mark_that_is_not_a_string_is_a_bad_value_and_reads_as_absent(self):
        for bad in (7, None, True, ["x"], {"x": "y"}):
            cfg = self.mark(bad)
            self.assertEqual((cfg.mark, cfg.problems), ("", [(config.BAD_VALUE, "dashboard.mark")]), repr(bad))

    def test_the_mark_is_a_known_key_and_fits_the_schema(self):
        value = config.default("0.0.0")
        value["dashboard"]["mark"] = "Field notes"
        self.assertEqual(config.unknown_keys(value), [])
        self.assertEqual(support.check(value, support.load_json("schemas", "config.schema.json")), [])
        value["dashboard"]["mark"] = "x" * 41
        self.assertNotEqual(support.check(value, support.load_json("schemas", "config.schema.json")), [])

    def test_the_shown_mark_is_the_files_else_the_folders_name_cleaned_else_the_kits_name(self):
        root = self.project("street-trees")
        self.assertEqual(config.shown_mark(config.load(root), root), "street-trees")
        self.assertEqual(config.shown_mark(config.Config(mark="Field notes"), root), "Field notes")
        self.assertEqual(config.shown_mark(config.Config(), self.tmp / ("a​  b" + "c" * 50)), "a b" + "c" * 37)
        self.assertEqual(config.shown_mark(config.Config(), self.tmp / "​"), brand.NAME)


class Accent(support.ProjectCase):
    """`dashboard.accent`: the dashboard's colour, by name."""

    def accent(self, value):
        settings = config.default("0.0.0")
        settings["dashboard"]["accent"] = value
        root = self.project("p%d" % len(list(self.tmp.iterdir())))
        (root / paths.LEDGER / paths.CONFIG).write_text(json.dumps(settings), encoding="ascii")
        return config.load(root)

    def test_the_names_are_six_and_carmine_is_the_first_and_the_default(self):
        self.assertEqual(config.ACCENTS, ("carmine", "vermillion", "ochre", "green", "teal", "indigo"))
        self.assertEqual((config.DEFAULT_ACCENT, config.ACCENTS[0]), ("carmine", "carmine"))

    def test_an_absent_accent_is_carmine_with_no_problem(self):
        cfg = config.load(self.project())
        self.assertEqual((cfg.accent, cfg.problems), ("carmine", []))
        self.assertEqual(config.Config().accent, "carmine")

    def test_each_name_on_the_list_is_read_as_it_is(self):
        for name in config.ACCENTS:
            self.assertEqual((self.accent(name).accent, self.accent(name).problems), (name, []))

    def test_any_other_value_is_a_bad_value_and_reads_as_carmine(self):
        for bad in ("Teal", " teal", "red", "", "#A62B4D", "te\ud800al", 3, None, True, ["teal"], {"teal": 1}):
            cfg = self.accent(bad)
            self.assertEqual((cfg.accent, cfg.problems), ("carmine", [(config.BAD_VALUE, "dashboard.accent")]),
                             repr(bad))

    def test_the_accent_is_a_known_key_and_the_schema_lists_the_same_names(self):
        value = config.default("0.0.0")
        value["dashboard"]["accent"] = "teal"
        schema = support.load_json("schemas", "config.schema.json")
        self.assertEqual(config.unknown_keys(value), [])
        self.assertEqual(support.check(value, schema), [])
        self.assertEqual(tuple(schema["properties"]["dashboard"]["properties"]["accent"]["enum"]), config.ACCENTS)
        value["dashboard"]["accent"] = "red"
        self.assertNotEqual(support.check(value, schema), [])


class ProjectSettings(support.ProjectCase):
    """The check and the stored form of a value written for `mark` or `accent`."""

    def test_a_name_that_is_not_mark_or_accent_is_unknown(self):
        for name in ("Mark", "dashboard.mark", "colour", "task_types", "", None):
            self.assertEqual(config.setting_problem(name, "teal"), config.SETTING_UNKNOWN, repr(name))

    def test_an_accent_must_be_a_name_of_the_list(self):
        for name in config.ACCENTS:
            self.assertIsNone(config.setting_problem("accent", name))
        for bad in ("Teal", "red", "", " teal", None, 1):
            self.assertEqual(config.setting_problem("accent", bad), config.ACCENT_UNKNOWN, repr(bad))

    def test_a_mark_of_up_to_40_characters_with_no_hidden_character_passes(self):
        for good in ("Field notes", "x" * 40, "  Field notes  ", "é" * 40, "<b>&\"'</b>", "", "   "):
            self.assertIsNone(config.setting_problem("mark", good), repr(good))

    def test_a_mark_over_40_characters_is_too_long_counted_after_folding(self):
        for bad in ("x" * 41, "ﷺ" * 3):
            self.assertEqual(config.setting_problem("mark", bad), config.MARK_TOO_LONG, repr(bad))

    def test_a_mark_with_a_control_format_separator_or_private_character_is_refused(self):
        for bad in ("a\nb", "a\tb", "a\x00b", "a\x7fb", "a​b", "‮ab", "a b", "ab", "a\ud800b",
                    "x" * 50 + "\n"):
            self.assertEqual(config.setting_problem("mark", bad), config.MARK_HIDDEN, repr(bad))
        self.assertEqual(config.setting_problem("mark", 7), config.MARK_HIDDEN)

    def test_a_mark_is_stored_without_its_outer_spaces_and_an_empty_one_takes_the_key_out(self):
        self.assertEqual(config.stored_setting("mark", "  Field notes "), "Field notes")
        self.assertIsNone(config.stored_setting("mark", "  "))
        self.assertEqual(config.stored_setting("accent", "teal"), "teal")

    def test_with_setting_keeps_every_other_key_and_its_order(self):
        raw = {"v": 1, "dashboard": {"mark": "a", "accent": "teal"}, "task_types": ["x"]}
        out = config.with_setting(raw, "mark", "b")
        self.assertEqual(list(out), ["v", "dashboard", "task_types"])
        self.assertEqual(list(out["dashboard"].items()), [("mark", "b"), ("accent", "teal")])
        self.assertEqual(config.with_setting(raw, "mark", None)["dashboard"], {"accent": "teal"})
        self.assertEqual(config.with_setting({"v": 1}, "accent", "ochre"), {"v": 1, "dashboard": {"accent": "ochre"}})
        self.assertEqual(raw["dashboard"], {"mark": "a", "accent": "teal"})

    def test_a_value_is_unchanged_when_the_kit_would_read_the_same_and_the_entry_is_good(self):
        cfg = config.Config(mark="Field notes")
        self.assertTrue(config.setting_unchanged(cfg, "mark", " Field   notes"))
        self.assertFalse(config.setting_unchanged(cfg, "mark", "Field"))
        self.assertTrue(config.setting_unchanged(config.Config(), "mark", ""))
        self.assertTrue(config.setting_unchanged(config.Config(), "accent", "carmine"))
        self.assertFalse(config.setting_unchanged(config.Config(), "accent", "teal"))
        bad = config.Config(problems=[(config.BAD_VALUE, "dashboard.accent")])
        self.assertFalse(config.setting_unchanged(bad, "accent", "carmine"))


# ---------------------------------------------------------------- this machine's choices

def with_choices(root, choices):
    raw = config.raw_local(root)
    (root / paths.LEDGER / paths.LOCAL).write_text(config.dumps(config.with_choices(raw, choices)))


class Choices(support.ProjectCase):
    """`choices` in config.local.json: a flat map of fixed names, read only while the turn-on is in force here."""

    def test_each_name_takes_only_its_values(self):
        root = self.project()
        with_choices(root, {config.PORT: 24817, config.REMEMBER: True, config.READS: True, config.SHARED_OK: True})
        self.assertEqual(config.load_local(root).choices, {config.PORT: 24817, config.REMEMBER: True,
                                                           config.READS: True, config.SHARED_OK: True})
        for name, bad in ((config.PORT, 80), (config.PORT, 70000), (config.PORT, "24817"), (config.PORT, True),
                          (config.REMEMBER, "yes"), (config.READS, 1), (config.SHARED_OK, False)):
            with_choices(root, {name: bad})
            local = config.load_local(root)
            self.assertEqual(local.choices, {}, (name, bad))
            self.assertIn((config.BAD_VALUE, "choices." + name), local.problems, (name, bad))
            self.assertTrue(local.enabled)

    def test_an_unknown_name_or_a_map_that_is_not_one_is_named_and_the_rest_reads(self):
        root = self.project()
        raw = config.raw_local(root)
        raw["choices"] = {config.READS: True, "dashboard.open_to_all": True}
        (root / paths.LEDGER / paths.LOCAL).write_text(config.dumps(raw))
        local = config.load_local(root)
        self.assertEqual(local.choices, {config.READS: True})
        self.assertIn((config.BAD_VALUE, "choices.?"), local.problems)
        raw["choices"] = [config.READS]
        (root / paths.LEDGER / paths.LOCAL).write_text(config.dumps(raw))
        self.assertEqual(config.load_local(root).choices, {})

    def test_a_turn_on_made_elsewhere_brings_no_choice_into_force(self):
        root = self.project()
        with_choices(root, {config.PORT: 24817, config.SHARED_OK: True})
        raw = config.raw_local(root)
        raw["root"] = "/elsewhere"
        (root / paths.LEDGER / paths.LOCAL).write_text(config.dumps(raw))
        local = config.load_local(root)
        self.assertEqual((local.enabled, local.choices), (False, {}))
        self.assertEqual(local.stored_choices, {config.PORT: 24817, config.SHARED_OK: True})

    def test_replacing_the_choices_keeps_every_other_key_and_none_leaves_no_key(self):
        root = self.project()
        raw = config.raw_local(root)
        with_choices(root, {config.READS: True})
        after = config.raw_local(root)
        self.assertEqual({k: v for k, v in after.items() if k != "choices"}, raw)
        with_choices(root, {})
        self.assertEqual(config.raw_local(root), raw)


class Pairs(unittest.TestCase):
    def test_the_names_and_their_value_words(self):
        self.assertEqual(config.parse_pairs(["dashboard.port=pick", "dashboard.remember=yes", "reads.claude_code=no",
                                             "shared_ok=yes"]),
                         ({config.PORT: "pick", config.REMEMBER: "yes", config.READS: "no", config.SHARED_OK: "yes"},
                          None))
        self.assertEqual(config.parse_pairs(["dashboard.port=new"])[0], {config.PORT: "new"})
        self.assertEqual(config.parse_pairs(["dashboard.port=24817"])[0], {config.PORT: "24817"})

    def test_an_unknown_name_a_bad_value_or_a_name_twice_is_refused(self):
        for pairs, said in ((["dashboard.color=red"], config.CHOICE_UNKNOWN), (["shared-ok=yes"], config.CHOICE_UNKNOWN),
                            (["dashboard.port"], config.CHOICE_UNKNOWN),
                            (["dashboard.port=80"], config.CHOICE_BAD_PORT),
                            (["dashboard.port=65536"], config.CHOICE_BAD_PORT),
                            (["dashboard.port=２４８１７"], config.CHOICE_BAD_PORT),
                            (["dashboard.port=-1"], config.CHOICE_BAD_PORT),
                            (["reads.claude_code=true"], config.CHOICE_BAD_YES_NO % config.READS),
                            (["shared_ok=yes", "shared_ok=no"], config.CHOICE_TWICE % config.SHARED_OK)):
            self.assertEqual(config.parse_pairs(pairs), ({}, said), pairs)


class Settle(unittest.TestCase):
    """The one function that checks a final set of choices."""

    def settle(self, old, pairs, others=0, service=False, pick=None):
        wanted, refused = config.parse_pairs(pairs)
        self.assertIsNone(refused)
        return config.settle(old, wanted, others, service, pick)

    def test_a_remembered_sign_in_needs_a_fixed_port(self):
        self.assertEqual(self.settle({}, ["dashboard.remember=yes"]).refused, config.REMEMBER_NEEDS_PORT)
        done = self.settle({}, ["dashboard.remember=yes", "dashboard.port=24817"])
        self.assertEqual((done.refused, done.choices), (None, {config.PORT: 24817, config.REMEMBER: True}))

    def test_with_other_accounts_a_fixed_port_or_a_remembered_sign_in_needs_shared_ok(self):
        for others in (1, 3, None):
            done = self.settle({}, ["dashboard.port=24817"], others)
            self.assertEqual(done.refused, config.SHARED_REFUSED % config.accounts_words(others), others)
            self.assertEqual(done.choices, {})
        self.assertIn("1 other account,", config.SHARED_REFUSED % config.accounts_words(1))
        done = self.settle({}, ["dashboard.port=24817", "shared_ok=yes"], 2)
        self.assertEqual(done.choices, {config.PORT: 24817, config.SHARED_OK: True})
        self.assertIsNone(self.settle({}, ["reads.claude_code=yes"], 5).refused)
        kept = {config.PORT: 24817, config.SHARED_OK: True}
        self.assertIsNotNone(self.settle(kept, ["shared_ok=no"], 1).refused)

    def test_clearing_the_port_is_refused_under_a_service_and_otherwise_turns_the_remembering_off(self):
        old = {config.PORT: 24817, config.REMEMBER: True}
        self.assertEqual(self.settle(old, ["dashboard.port=new"], service=True).refused,
                         config.PORT_HELD_BY_SERVICE % brand.HANDLE)
        done = self.settle(old, ["dashboard.port=new"])
        self.assertEqual(done.choices, {})
        self.assertEqual(done.said, [config.REMEMBER_DROPPED, config.PORT_CHANGED])
        self.assertEqual(self.settle(old, ["dashboard.port=new", "dashboard.remember=yes"]).refused,
                         config.REMEMBER_NEEDS_PORT)

    def test_a_port_change_says_every_browser_signs_in_again_and_under_a_service_how_to_restart(self):
        self.assertEqual(self.settle({config.PORT: 24817}, ["dashboard.port=24818"]).said, [config.PORT_CHANGED])
        self.assertEqual(self.settle({config.PORT: 24817}, ["dashboard.port=24818"], service=True).said,
                         [config.PORT_CHANGED, config.PORT_CHANGED_SERVICE % (brand.HANDLE, brand.HANDLE)])
        self.assertEqual(self.settle({config.PORT: 24817}, ["dashboard.port=24817"]).said, [])

    def test_pick_stores_the_port_it_drew_and_a_failed_pick_writes_nothing(self):
        self.assertEqual(self.settle({}, ["dashboard.port=pick"], pick=lambda: 24001).choices, {config.PORT: 24001})
        self.assertEqual(self.settle({config.READS: True}, ["dashboard.port=pick"], pick=lambda: None).refused,
                         config.CHOICE_NO_PICK)

    def test_the_final_set_comes_back_in_the_fixed_order(self):
        done = self.settle({config.SHARED_OK: True}, ["reads.claude_code=yes", "dashboard.port=24817"], 1)
        self.assertEqual(list(done.choices), [config.PORT, config.READS, config.SHARED_OK])



if __name__ == "__main__":
    unittest.main()


class TaskSettings(support.ProjectCase):
    """`task_types` and `ranges`: absent means the defaults, a bad entry is left out and named where it stands."""

    def load_with(self, **keys):
        settings = config.default("0.0.0")
        settings.pop("task_types")
        settings.update(keys)
        root = self.project("p%d" % len(list(self.tmp.iterdir())), settings=settings)
        return config.load(root)

    def test_a_file_an_earlier_kit_wrote_reads_with_the_default_types_no_ranges_and_no_problem(self):
        cfg = self.load_with()
        self.assertEqual((cfg.task_types, cfg.ranges, cfg.problems),
                         (list(config.DEFAULT_TASK_TYPES), [], []))

    def test_a_new_file_lists_the_default_types(self):
        self.assertEqual(config.default("0.0.0")["task_types"], list(config.DEFAULT_TASK_TYPES))
        self.assertNotIn("ranges", config.default("0.0.0"))

    def test_an_empty_list_of_types_is_kept_empty(self):
        cfg = self.load_with(task_types=[])
        self.assertEqual((cfg.task_types, cfg.problems), ([], []))

    def test_a_project_list_replaces_the_default(self):
        self.assertEqual(self.load_with(task_types=["chore", "deep-dive2"]).task_types, ["chore", "deep-dive2"])

    def test_a_bad_word_or_a_repeat_is_left_out_and_named_by_its_place(self):
        bad = ["build", "Build", "9lives", "-x", "a" * 21, "build", 7, "ok"]
        cfg = self.load_with(task_types=bad)
        self.assertEqual(cfg.task_types, ["build", "ok"])
        self.assertEqual(cfg.problems, [(config.BAD_VALUE, "task_types[%d]" % i) for i in (1, 2, 3, 4, 5, 6)])

    def test_more_than_ten_types_or_not_a_list_keeps_the_default_and_is_named(self):
        for bad in (["t%d" % n for n in range(11)], "build", {"build": 1}):
            cfg = self.load_with(task_types=bad)
            self.assertEqual(cfg.task_types, list(config.DEFAULT_TASK_TYPES), bad)
            self.assertEqual(cfg.problems, [(config.BAD_VALUE, "task_types")], bad)
        self.assertEqual(len(self.load_with(task_types=["t%d" % n for n in range(10)]).task_types), 10)

    def test_a_range_kept_for_a_task_or_a_word_is_read(self):
        cfg = self.load_with(ranges=[{"ids": "T40-T49", "for": "T12"}, {"ids": "T7-T7", "for": "starter"}])
        self.assertEqual(cfg.problems, [])
        self.assertEqual([(r.ids, r.low, r.high, r.holder, r.for_task) for r in cfg.ranges],
                         [("T40-T49", 40, 49, "T12", True), ("T7-T7", 7, 7, "starter", False)])

    def test_a_bad_range_is_left_out_and_named_by_its_place_with_its_own_reason(self):
        bad = [{"ids": "T0-T9", "for": "T12"}, {"ids": "t12-T20", "for": "T1"}, {"ids": "T999999-T1000000", "for": "x"},
               {"ids": "T49-T40", "for": "T12"}, {"ids": "T1-T%d" % 101, "for": "T12"}, {"ids": "T40-T49", "for": "t12"},
               {"ids": "T40-T49", "for": "T0"}, {"ids": "T40-T49"}, "T40-T49", {"ids": "T 40-T49", "for": "T12"},
               {"ids": "T40-T49", "for": "Starter"}, {"ids": 7, "for": "T12"}, {"ids": "T1-T%d" % 100, "for": "T12"}]
        cfg = self.load_with(ranges=bad)
        self.assertEqual([r.ids for r in cfg.ranges], ["T1-T%d" % 100])
        reasons = [config.RANGE_NOT_IDS] * 4 + [config.RANGE_WIDE] + [config.RANGE_BAD_HOLDER] * 2 \
            + [config.BAD_VALUE] * 2 + [config.RANGE_NOT_IDS, config.RANGE_BAD_HOLDER, config.RANGE_NOT_IDS]
        self.assertEqual(cfg.problems, [(why, "ranges[%d]" % i) for i, why in enumerate(reasons)])
        self.assertEqual(config.RANGE_WIDE, "wider than 100 ids")
        self.assertEqual(len({config.RANGE_NOT_IDS, config.RANGE_WIDE, config.RANGE_BAD_HOLDER, config.BAD_VALUE}), 4)

    def test_a_range_with_keys_beyond_its_two_is_read_by_those_two_and_the_rest_named(self):
        cfg = self.load_with(ranges=[{"ids": "T40-T49", "for": "T12", "note": "x", "v": 2},
                                     {"ids": "T1-T%d" % 101, "for": "T12", "note": "x"}])
        self.assertEqual([(r.ids, r.holder) for r in cfg.ranges], [("T40-T49", "T12")])
        self.assertEqual(cfg.problems, [(config.UNKNOWN_KEY, "ranges[0].note"), (config.UNKNOWN_KEY, "ranges[0].v"),
                                        (config.UNKNOWN_KEY, "ranges[1].note"), (config.RANGE_WIDE, "ranges[1]")])

    def test_ranges_that_are_not_a_list_are_named(self):
        self.assertEqual(self.load_with(ranges={"ids": "T1-T2", "for": "x"}).problems,
                         [(config.BAD_VALUE, "ranges")])

    def test_the_new_keys_are_never_named_unknown(self):
        cfg = self.load_with(task_types=7, ranges=7)
        self.assertNotIn(config.UNKNOWN_KEY, [why for why, _ in cfg.problems])

    def test_a_lone_surrogate_in_a_type_or_a_range_is_a_bad_value(self):
        root = self.project()
        text = config.dumps(dict(config.default("0.0.0"), task_types=["ok", "b\ud800"],
                                 ranges=[{"ids": "T1-T2", "for": "x\ud800"}]))
        (root / paths.LEDGER / paths.CONFIG).write_text(text, encoding="ascii")
        cfg = config.load(root)
        self.assertEqual((cfg.task_types, cfg.ranges), (["ok"], []))
        self.assertEqual(cfg.problems, [(config.BAD_VALUE, "task_types[1]"), (config.RANGE_BAD_HOLDER, "ranges[0]")])

    def test_a_file_with_both_keys_fits_the_schema_and_a_bad_one_does_not(self):
        schema = support.load_json("schemas", "config.schema.json")
        good = dict(config.default("0.0.0"), ranges=[{"ids": "T40-T49", "for": "T12"}, {"ids": "T5-T6", "for": "a-b"}])
        self.assertEqual(support.check(good, schema), [])
        for change in ({"task_types": ["Bad"]}, {"task_types": ["t%d" % n for n in range(11)]},
                       {"ranges": [{"ids": "T0-T9", "for": "T12"}]}, {"ranges": [{"ids": "T1-T2", "for": "t12"}]},
                       {"ranges": [{"ids": "T1-T2", "for": "T3", "x": 1}]}):
            self.assertNotEqual(support.check(dict(good, **change), schema), [], change)

    def test_a_range_added_keeps_every_other_key_and_the_files_form(self):
        raw = dict(config.default("0.0.0"), surprise=1)
        out = config.with_range(raw, config.Range(40, 49, "T12"))
        self.assertEqual(list(out), list(raw) + ["ranges"])
        self.assertEqual(out["ranges"], [{"ids": "T40-T49", "for": "T12"}])
        again = config.with_range(out, config.Range(5, 5, "starter"))
        self.assertEqual(again["ranges"][-1], {"ids": "T5-T5", "for": "starter"})
        self.assertEqual(len(out["ranges"]), 1)
