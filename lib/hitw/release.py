"""The installed kit's version and date beside the version a project was set up with and this machine's clock. The kit
never looks up whether a newer release exists: these three facts are all it uses."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import List, Optional, Tuple

from . import __released__, __version__, brand, clock, store

# An installed kit released longer ago than this, by this machine's clock, says so.
OLD_DAYS = 180
VERSION_MAX = 40
_VERSION = re.compile(r"(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

# The two commands that update the plugin by hand, in the person's own terminal.
REFRESH = "claude plugin marketplace update %s" % brand.NAME
UPDATE = "claude plugin update %s@%s --scope local" % (brand.NAME, brand.NAME)
BY_HAND = "in your own terminal, run `%s`, then `%s`, then start Claude Code again" % (REFRESH, UPDATE)

# The three states, each one fixed sentence.
BEHIND = ("This project was set up with %s %%s, older than the installed kit, %%s: `/setup` in a session shows what "
          "it would bring up to date, and changes nothing before your yes." % brand.NAME)
AHEAD = ("This project was set up with %s %%s, newer than the installed kit, %%s. To update the plugin, %s."
         % (brand.NAME, BY_HAND))
OLD = ("The installed kit was released %%d months ago, and it never checks for newer releases itself. To update the "
       "plugin, %s." % BY_HAND)

# The repository's list of releases, and one release's page by its version.
RELEASES = brand.REPOSITORY + "/releases"
RELEASE = RELEASES + "/tag/v%s"

Version = Tuple[int, int, int]


def parse(text: object) -> Optional[Version]:
    """`MAJOR.MINOR.PATCH` as three whole numbers; None for anything else, which compares as unknown."""
    if not isinstance(text, str) or len(text) > VERSION_MAX:
        return None
    found = _VERSION.fullmatch(text.strip())
    return (int(found.group(1)), int(found.group(2)), int(found.group(3))) if found else None


def shown(version: Version) -> str:
    return "%d.%d.%d" % version


def released_on(text: object = __released__) -> Optional[date]:
    """The release's date, or None when it is not a real `YYYY-MM-DD`."""
    if not isinstance(text, str) or not _DATE.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def age_days(now: Optional[datetime] = None, released: object = __released__) -> Optional[int]:
    """Whole days from the release to this machine's clock; None for an unreadable date or a clock before it."""
    day = released_on(released)
    if day is None:
        return None
    days = ((now or clock.now()).date() - day).days
    return days if days >= 0 else None


@dataclass
class Standing:
    """The installed kit beside the project's recorded version and the clock."""

    version: str
    released: str
    project_version: Optional[str]
    installed: Optional[Version]
    project: Optional[Version]
    age_days: Optional[int]

    @property
    def behind(self) -> bool:
        return self.installed is not None and self.project is not None and self.project < self.installed

    @property
    def ahead(self) -> bool:
        return self.installed is not None and self.project is not None and self.project > self.installed

    @property
    def old(self) -> bool:
        return self.age_days is not None and self.age_days > OLD_DAYS

    def sentences(self) -> List[str]:
        """One fixed sentence for each state that holds, in the order behind, ahead, old."""
        out = []
        if self.behind:
            out.append(BEHIND % (shown(self.project), shown(self.installed)))
        if self.ahead:
            out.append(AHEAD % (shown(self.project), shown(self.installed)))
        if self.old:
            out.append(OLD % months(self.age_days))
        return out

    def answer(self) -> dict:
        """The `kit` key of the dashboard's state: the facts, their sentences, and the pages of the releases."""
        return {"version": self.version, "released": self.released, "project_version": self.project_version,
                "behind": self.behind, "ahead": self.ahead, "old": self.old, "age_days": self.age_days,
                "sentences": self.sentences(), "release_url": self.release_url(), "releases_url": RELEASES}

    def release_url(self) -> Optional[str]:
        """The page of the newest release this machine knows of: the project's when it is ahead, else the installed."""
        newest = self.project if self.ahead else self.installed
        return RELEASE % shown(newest) if newest is not None else None


def months(days: int) -> int:
    """Days as whole months, rounded."""
    return int(days * 12 / 365.25 + 0.5)


def standing(project_version: object = None, now: Optional[datetime] = None, version: str = __version__,
             released: str = __released__) -> Standing:
    """The installed kit beside a project's `kit_version` (text read from its file, or None) and the clock."""
    recorded = store.clean(project_version, VERSION_MAX) if isinstance(project_version, str) else ""
    return Standing(version=version, released=released, project_version=recorded or None, installed=parse(version),
                    project=parse(recorded), age_days=age_days(now, released))
