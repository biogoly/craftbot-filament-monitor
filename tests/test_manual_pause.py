"""Replay manual touchscreen pauses offline. There is no pause status input."""
import unittest

from test_watchdog import Trace


class ManualPauseTests(unittest.TestCase):
    def printing(self):
        t = Trace(temp=215)
        t.feed(n=6)
        self.assertEqual(t.policy.session, "tracking")
        self.assertTrue(t.policy.armed)
        self.assertEqual(t.pauses, [])
        return t

    def park(self, t, seconds):
        """Reports every three seconds, no XY/E advance and no sensor changes."""
        for _ in range(seconds // 3):
            t.run(3)
            t.position(0, 0)
        t.run(seconds % 3)

    def test_short_pause_retract_travel_and_play_keep_tracking(self):
        t = self.printing()
        t.run(.5)
        t.position(-.8, -60)
        self.park(t, 8)
        self.assertTrue(t.policy.armed)
        t.position(.8, 0)  # Recover a retraction while parked.
        t.run(.5)
        t.position(0, 60)
        t.feed(n=6)
        self.assertTrue(t.policy.armed)
        self.assertEqual(t.pauses, [])

    def test_disarm_after_both_feed_and_motion_quiet_for_twenty_seconds(self):
        t = self.printing()
        t.run(1.5, flip=True)  # A final sensor change as the head parks.
        most_recent = max(t.policy.last_edge, t.policy.last_feed)
        self.park(t, 18)
        t.run(most_recent + 19.98 - t.now)
        self.assertTrue(t.policy.armed)
        t.run(.04)
        self.assertEqual(t.policy.session, "feed-stopped")
        self.assertFalse(t.policy.armed)
        self.assertTrue(t.policy.hot)
        self.assertEqual(t.pauses, [])

    def test_early_unload_can_still_request_a_pause_during_manual_hold(self):
        # The 15 s window is measured at the confirmed switch transition,
        # from the last qualifying XY/E report, not from touching Pause.
        for start, expected in ((14.74, ["runout"]), (14.84, [])):
            with self.subTest(start_seconds_after_feed=start):
                t = self.printing()
                self.park(t, 12)
                t.run(t.policy.last_feed + start - t.now)
                self.assertTrue(t.policy.armed)
                t.run(.19, loaded=False)
                self.assertEqual(t.pauses, [])
                t.run(.05)
                self.assertEqual(t.pauses, expected)
                self.assertFalse(t.policy.armed)
                t.run(30)
                self.assertEqual(t.pauses, expected)

    def test_long_manual_hold_reload_and_stationary_prime_need_new_print_feed(self):
        t = self.printing()
        self.park(t, 90)
        self.assertEqual(t.policy.session, "feed-stopped")
        t.run(3, loaded=False)
        t.run(1, loaded=True)
        t.feed(n=5, dx=0, de=2)  # Prime moves the sensor and E alone.
        self.assertFalse(t.policy.armed)
        self.assertEqual(t.pauses, [])
        t.feed(n=4)
        self.assertTrue(t.policy.armed)
        t.run(.3, loaded=False)
        self.assertEqual(t.pauses, ["runout"])

    def test_long_hold_followed_by_play_requires_fresh_motion_and_feed(self):
        t = self.printing()
        self.park(t, 30)
        self.assertFalse(t.policy.armed)
        t.feed(n=2)
        self.assertFalse(t.policy.armed)
        t.feed(n=1)
        self.assertTrue(t.policy.armed)
        self.assertEqual(t.pauses, [])
        t.stationary(17, de=1., dx=1.)  # Post-resume loss with XY/E advancing.
        self.assertEqual(t.pauses, ["jam"])

    def test_prior_advance_does_not_cause_a_jam_once_feed_is_stale(self):
        t = self.printing()
        t.stationary(9, de=1., dx=1.)
        self.assertGreaterEqual(sum(d for _, d in t.policy.advances), 6)
        self.park(t, 45)
        self.assertFalse(t.policy.armed)
        self.assertEqual(t.pauses, [])

    def test_manual_hold_cooling_and_reheat_do_not_rearm_on_temperature_alone(self):
        t = self.printing()
        t.temp = 145
        self.park(t, 12)
        self.assertFalse(t.policy.hot)
        self.assertFalse(t.policy.armed)
        t.temp = 215
        self.park(t, 12)
        self.assertTrue(t.policy.hot)
        self.assertFalse(t.policy.armed)
        t.feed()
        self.assertTrue(t.policy.armed)
        self.assertEqual(t.pauses, [])

    def test_manual_pause_during_missing_motion_can_still_meet_jam_rule(self):
        # Characterize a boundary case. Several real forward XY/E reports
        # without encoder motion precede a manual pause just before timeout.
        t = self.printing()
        t.stationary(13, de=1., dx=1.)
        self.assertEqual(t.pauses, [])
        self.park(t, 4)
        self.assertEqual(t.pauses, ["jam"])
        self.park(t, 25)
        self.assertEqual(t.pauses, ["jam"])


if __name__ == "__main__":
    unittest.main()
