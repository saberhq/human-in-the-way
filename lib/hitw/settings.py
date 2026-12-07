"""The settings a person changes after setup, under one name: the project's header word and accent, written to
`config.json`, and the lines `settings` prints for the project and for the kit."""
from __future__ import annotations

import os
from typing import Dict, List, Optional, Tuple

from . import brand, config, manifest, paths, release, store, tasks

H = brand.HANDLE

# Why a write of a project setting was refused, beside config's words. Fixed words.
NO_CONFIG = "no-config"
NOT_AN_OBJECT = "dashboard-not-an-object"
NEWER = config.NEWER

# What the tool says. Fixed lines.
NAMES = config.PROJECT_SETTINGS + config.CHOICES
UNKNOWN = "Nothing was written: a setting is name=value, and the names are %s." % ", ".join(NAMES)
REFUSED = {
    config.SETTING_UNKNOWN: UNKNOWN,
    config.MARK_TOO_LONG: "Nothing was written: mark takes one line of at most %d characters." % config.MARK_MAX,
    config.MARK_HIDDEN: ("Nothing was written: mark takes one line of text, with no control, format or private-use "
                         "character."),
    config.ACCENT_UNKNOWN: "Nothing was written: accent takes one of %s." % ", ".join(config.ACCENTS),
    NO_CONFIG: ("Nothing was written: .ledger/config.json is missing or cannot be read; `%s doctor` says what is "
                "wrong with it." % H),
    NOT_AN_OBJECT: "Nothing was written: `dashboard` in .ledger/config.json is not an object; mend it by hand first.",
    NEWER: "Nothing was written: .ledger/config.json was written by a newer version of the kit; update the kit here.",
}
WRITTEN = "Written to .ledger/config.json: %s."
UNSET = "%s unset, so the folder's name shows"
SAME = "Nothing changed: those are the settings in force."

PROJECT_HEAD = "This project (.ledger/config.json, which travels with the repository):"
MACHINE_HEAD = "This machine (.ledger/config.local.json, which stays here):"
KIT_HEAD = "The kit:"
MARK_ROW = "mark = %s (the word in the dashboard's header)"
MARK_UNSET_ROW = "mark = %s (the word in the dashboard's header: none is set, so the folder's name)"
ACCENT_ROW = "accent = %s (the dashboard's colour: %s)" % ("%s", ", ".join(config.ACCENTS))
TYPES_ROW = "task_types = %s (the words a task's type may take; /setup changes them)"
PIECES_ROW = ("pieces = %s (the pieces turned on; /setup turns one on, `%s remove <piece>` takes one out)"
              % ("%s", H))
NO_PIECE = "none"
PROJECT_HOW = "`%s settings set mark=<word> accent=<name>` changes these two; an empty mark unsets it." % H
MACHINE_HOW = ("`%s settings set <name>=<value>` changes a choice, as `%s local set` does; `%s dashboard service "
               "install` or `remove` the service." % (H, H, H))
VERSION_ROW = "version = %s (installed, released %s)"
SET_UP_ROW = "set up with = %s (the version this project's config.json records)"
UNKNOWN_VERSION = "unknown"


def split(pairs: List[str]) -> Tuple[Dict[str, str], List[str], Optional[str]]:
    """`name=value` words as the project's settings by name, this machine's pairs as given, and the refusal."""
    project: Dict[str, str] = {}
    machine: List[str] = []
    seen = set()
    for pair in pairs:
        name, sep, value = pair.partition("=")
        if not sep or name not in NAMES:
            return {}, [], UNKNOWN
        if name in seen:
            return {}, [], config.CHOICE_TWICE % name
        seen.add(name)
        if name in config.PROJECT_SETTINGS:
            problem = config.setting_problem(name, value)
            if problem:
                return {}, [], REFUSED[problem]
            project[name] = value
        else:
            machine.append(pair)
    return project, machine, None


def put(root: os.PathLike, wanted: Dict[str, str]) -> Tuple[List[str], Optional[str]]:
    """Write project settings into `config.json` in one step, under the records' lock, every other key and its order
    kept; the names that changed, and the refusal's word (nothing is then written). Raises store.Closed or Busy."""
    for name, value in wanted.items():
        problem = config.setting_problem(name, value)
        if problem:
            return [], problem
    with store.Ledger(root) as ledger:
        with ledger.lock():
            raw, _ = config.raw_config(root)
            if raw is None:
                return [], NO_CONFIG
            cfg = config.load(root)
            if config.newer(cfg):
                return [], NEWER
            if "dashboard" in raw and not isinstance(raw["dashboard"], dict):
                return [], NOT_AN_OBJECT
            changed = [name for name, value in wanted.items() if not config.setting_unchanged(cfg, name, value)]
            if not changed:
                return [], None
            for name in changed:
                raw = config.with_setting(raw, name, config.stored_setting(name, wanted[name]))
            try:
                manifest.write_ledger_file(root, paths.CONFIG, config.dumps(raw))
            except manifest.Newer:
                return [], NEWER
    return changed, None


def written(wanted: Dict[str, str], changed: List[str]) -> str:
    """The line that says which settings were written, and their values."""
    shown = [(name, config.stored_setting(name, wanted[name])) for name in changed]
    return WRITTEN % ", ".join("%s=%s" % (name, value) if value is not None else UNSET % name for name, value in shown)


def project_lines(root: os.PathLike, cfg: config.Config) -> List[str]:
    """The project's settings, a line each, with what each is and how it changes."""
    pieces = [name for name in config.PIECES if cfg.on(name)]
    mark = (MARK_ROW if cfg.mark else MARK_UNSET_ROW) % config.shown_mark(cfg, root)
    return [PROJECT_HEAD, "  " + mark, "  " + ACCENT_ROW % cfg.accent,
            "  " + TYPES_ROW % ", ".join(tasks.types_of(cfg)), "  " + PIECES_ROW % (", ".join(pieces) or NO_PIECE),
            "  " + PROJECT_HOW]


def machine_lines(shown: List[str]) -> List[str]:
    """This machine's choices as `local show` prints them, each `name = value`, under their head."""
    rows = [line.strip().replace(": ", " = ", 1) for line in shown if line.strip()]
    return [MACHINE_HEAD] + ["  " + row for row in rows] + ["  " + MACHINE_HOW]


def kit_lines(cfg: config.Config) -> List[str]:
    """The installed kit's version and date, the version the project records, and the release's sentence, if any."""
    found = release.standing(cfg.kit_version or None)
    return [KIT_HEAD, "  " + VERSION_ROW % (found.version, found.released),
            "  " + SET_UP_ROW % (found.project_version or UNKNOWN_VERSION)] + ["  " + s for s in found.sentences()]
