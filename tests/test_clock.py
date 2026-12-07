"""The one clock: its stored form, the pin a test may set, and ages."""
import os
import unittest
from datetime import datetime, timedelta, timezone

from hitw import clock

from . import support


class Clock(unittest.TestCase):
    def setUp(self):
        saved = os.environ.get(clock.PIN)
        self.addCleanup(lambda: os.environ.__setitem__(clock.PIN, saved) if saved is not None
                        else os.environ.pop(clock.PIN, None))

    def test_the_pin_sets_the_time(self):
        os.environ[clock.PIN] = support.PINNED
        self.assertEqual(clock.stamp(), support.PINNED)
        self.assertEqual(clock.now().utcoffset(), timedelta(0))

    def test_a_pin_that_is_not_a_time_with_an_offset_is_ignored(self):
        for bad in ("", "soon", "2026-03-12", "2026-03-12T15:30:00", "x" * 100):
            os.environ[clock.PIN] = bad
            self.assertLess(abs((clock.now() - datetime.now(timezone.utc)).total_seconds()), 5, bad)

    def test_without_a_pin_the_time_carries_an_offset_and_no_fraction(self):
        os.environ.pop(clock.PIN, None)
        now = clock.now()
        self.assertIsNotNone(now.utcoffset())
        self.assertEqual(now.microsecond, 0)
        self.assertRegex(clock.stamp(), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$")

    def test_the_same_instant_in_two_offsets_is_equal(self):
        a = clock.parse("2026-03-12T15:30:00Z")
        b = clock.parse("2026-03-12T08:30:00-07:00")
        c = clock.parse("2026-03-12T15:30:00+00:00")
        self.assertEqual(a, b)
        self.assertEqual(a, c)
        self.assertEqual(sorted([clock.parse("2026-03-12T09:00:00-07:00"), a])[0], a)

    def test_what_is_not_a_stored_time_parses_to_nothing(self):
        for bad in (None, 5, "", "yesterday", "2026-03-12", "2026-03-12T15:30:00", "2026-13-40T00:00:00+00:00"):
            self.assertIsNone(clock.parse(bad), repr(bad))

    def test_an_age_is_whole_seconds_and_never_negative(self):
        os.environ[clock.PIN] = support.PINNED
        self.assertEqual(clock.age_seconds("2026-03-12T14:52:30+00:00"), 2250)
        self.assertEqual(clock.age_seconds("2026-03-12T16:00:00+00:00"), 0)
        self.assertIsNone(clock.age_seconds("not a time"))
        self.assertEqual(clock.age_seconds("2026-03-12T15:00:00+00:00", clock.parse("2026-03-12T15:01:00+00:00")), 60)


if __name__ == "__main__":
    unittest.main()
