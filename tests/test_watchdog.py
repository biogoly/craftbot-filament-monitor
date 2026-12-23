"""Offline policy checks. No serial, GPIO, network or service access."""
import unittest

from watchdog import Policy


class Trace:
    """Replay a sampled switch, an encoder level, and sparse XYZE reports."""
    def __init__(self, temp=210, mode="auto", loaded=True):
        self.messages = []
        self.policy = Policy(log=lambda *args: self.messages.append(args))
        self.mode, self.temp = mode, temp
        self.loaded, self.level = loaded, False
        self.x, self.e = 100., 0.
        self.tick = 0
        self.pauses = []
        self.run(.5)
        self.position(0, 0)

    @property
    def now(self):
        return self.tick / 100

    def run(self, seconds, *, loaded=None, flip=False):
        if loaded is not None:
            self.loaded = loaded
        if flip:
            self.level = not self.level
        for _ in range(round(100 * seconds)):
            self.tick += 1
            if self.temp is not None and self.tick % 100 == 1:
                self.policy.temperature(self.now, self.temp)
            event = self.policy.sample(self.now, self.loaded, self.level, self.mode)
            if event is not None:
                self.pauses.append(event)

    def position(self, de=1., dx=1.):
        self.x += dx
        self.e += de
        self.policy.position(self.now, (self.x, 80., .8, self.e))

    def feed(self, n=4, spacing=1.1, de=1., dx=1.):
        for _ in range(n):
            self.run(spacing-.1)
            self.position(de, dx)
            self.run(.1, flip=True)

    def stationary(self, seconds, de=1., dx=1.):
        """No encoder pulses. Continue reporting one position per second."""
        for _ in range(seconds):
            self.run(.99)
            self.position(de, dx)
            self.run(.01)


class PolicyTests(unittest.TestCase):
    def tracking(self, mode="auto"):
        t = Trace(mode=mode)
        t.feed()
        self.assertTrue(t.policy.armed)
        self.assertEqual(t.pauses, [])
        return t

    def test_cold_motion_and_initial_empty_never_pause(self):
        for temp in (None, 18, 149, 160, 164.9):
            with self.subTest(temp=temp):
                t = Trace(temp=temp)
                t.feed()
                self.assertFalse(t.policy.armed)
                t.run(1, loaded=False)
                self.assertEqual(t.pauses, [])
        t = Trace(loaded=False)
        t.feed()
        self.assertFalse(t.policy.armed)
        t.run(2, loaded=True)
        t.run(2, loaded=False)
        self.assertEqual(t.pauses, [])

    def test_thermal_hysteresis_then_cooldown_clears_evidence(self):
        t = self.tracking()
        t.temp = 155
        t.run(1.1)
        self.assertTrue(t.policy.hot)
        self.assertTrue(t.policy.armed)
        t.temp = 149
        t.run(1.1)
        self.assertFalse(t.policy.hot)
        self.assertFalse(t.policy.armed)
        t.temp = 165
        t.run(1.1)
        self.assertTrue(t.policy.hot)
        self.assertFalse(t.policy.armed)
        t.run(1, loaded=False)
        self.assertEqual(t.pauses, [])

    def test_stale_temperature_or_sampling_gap_disarms(self):
        for failure in ("stale", "gap"):
            with self.subTest(failure=failure):
                t = self.tracking()
                if failure == "stale":
                    t.temp = None
                    t.feed(18)
                    self.assertFalse(t.policy.hot)
                else:
                    t.tick += 20
                    t.run(.1)
                    self.assertEqual(t.policy.gaps, 1)
                self.assertFalse(t.policy.armed)
                t.run(.5, loaded=False)
                self.assertEqual(t.pauses, [])

    def test_requires_sustained_encoder_and_recent_xy_plus_e(self):
        for de, dx in ((0, 1), (-1, 1), (1, 0), (50, 1), (.001, 1)):
            with self.subTest(de=de, dx=dx):
                t = Trace()
                t.feed(7, de=de, dx=dx)
                self.assertFalse(t.policy.armed)
        t = Trace()
        t.stationary(23)
        self.assertFalse(t.policy.armed)
        t.feed(5, spacing=.25)
        self.assertFalse(t.policy.armed)
        t.run(1)
        self.assertFalse(t.policy.armed)
        t.feed(2)
        self.assertTrue(t.policy.armed)
        self.assertEqual(t.pauses, [])

    def test_encoder_spikes_and_short_empty_bounce_are_filtered(self):
        t = self.tracking()
        before = t.policy.last_edge
        for _ in range(10):
            t.run(.01, flip=True)
            t.run(.09, flip=True)
        self.assertEqual(before, t.policy.last_edge)
        t.run(.19, loaded=False)
        t.run(.5, loaded=True)
        self.assertEqual(t.pauses, [])
        self.assertTrue(t.policy.armed)

    def test_runout_is_one_shot_and_reload_alone_does_not_rearm(self):
        t = self.tracking()
        t.run(.26, loaded=False)
        self.assertEqual(t.pauses, ["runout"])
        self.assertFalse(t.policy.armed)
        t.run(16)
        t.run(1, loaded=True)
        t.run(1, loaded=False)
        self.assertEqual(t.pauses, ["runout"])
        self.assertEqual(t.policy.pause_count, 1)

    def test_post_trip_cooldown_then_fresh_feed_can_rearm(self):
        t = self.tracking()
        t.run(.3, loaded=False)
        t.run(.5, loaded=True)
        t.feed(8)
        self.assertFalse(t.policy.armed)
        t.run(4)
        self.assertFalse(t.policy.armed)
        t.feed()
        self.assertTrue(t.policy.armed)
        t.run(.3, loaded=False)
        self.assertEqual(t.pauses, ["runout", "runout"])

    def test_no_pause_on_completion_idle_or_travel(self):
        for de, dx in ((0, 0), (0, 1), (1, 0)):
            with self.subTest(de=de, dx=dx):
                t = self.tracking()
                t.stationary(32, de=de, dx=dx)
                self.assertFalse(t.policy.armed)
                t.run(.5, loaded=False)
                self.assertEqual(t.pauses, [])
        t = self.tracking()
        t.run(16)
        t.run(.5, loaded=False)
        self.assertEqual(t.pauses, [])

    def test_jam_requires_proven_feed_and_sustained_missing_motion(self):
        t = self.tracking()
        t.stationary(14)
        self.assertEqual(t.pauses, [])
        t.stationary(2)
        self.assertEqual(t.pauses, ["jam"])
        t.stationary(25)
        self.assertFalse(t.policy.armed)
        self.assertEqual(t.pauses, ["jam"])
        self.assertEqual(t.policy.pause_count, 1)

    def test_sparse_position_reports_and_completion_with_no_recent_feed(self):
        # Three-second position cadence. One 7 mm step alone cannot prove a jam.
        t = self.tracking()
        for delta in (0, 7, 0, 0, 0, 0):
            t.run(2.99)
            t.position(delta)
            t.run(.01)
        self.assertEqual(t.pauses, [])
        t.run(9)  # More than 20 s after the final forward position report.
        self.assertFalse(t.policy.armed)
        t = self.tracking()
        for _ in range(6):
            t.run(2.99)
            t.position(2.)
            t.run(.01)
        self.assertEqual(t.pauses, ["jam"])

    def test_retraction_motion_or_low_volume_invalidates_jam_evidence(self):
        t = self.tracking()
        t.stationary(13)
        t.stationary(1, de=-1)
        t.stationary(4, de=.2)
        self.assertEqual(t.pauses, [])
        t.run(.1, flip=True)
        t.stationary(12)
        self.assertEqual(t.pauses, [])
        t = self.tracking()
        t.stationary(25, de=.15)
        self.assertEqual(t.pauses, [])
        t.stationary(5, de=1)
        self.assertEqual(t.pauses, ["jam"])

    def test_slow_tpu_extends_quiet_limit_then_detects_prolonged_loss(self):
        t = Trace()
        t.feed(7, spacing=8, de=2.88)
        self.assertTrue(t.policy.armed)
        self.assertGreaterEqual(t.policy.quiet_limit(), 19.9)
        t.stationary(18, de=.4)
        self.assertEqual(t.pauses, [])
        t.stationary(4, de=.4)
        self.assertEqual(t.pauses, ["jam"])

    def test_runout_mode_only_sends_runout_and_observe_never_sends(self):
        for mode in ("runout", "observe"):
            with self.subTest(mode=mode):
                jam = self.tracking(mode)
                jam.stationary(17)
                self.assertEqual(jam.pauses, [])
                if mode == "observe":
                    self.assertIn(("LOG ONLY", "jam"), jam.messages)
                self.assertTrue(jam.policy.armed)
                jam.run(.3, loaded=False)
                self.assertEqual(jam.pauses, ["runout"] if mode == "runout" else [])
                empty = self.tracking(mode)
                empty.run(.3, loaded=False)
                self.assertEqual(empty.pauses, ["runout"] if mode == "runout" else [])
                if mode == "observe":
                    self.assertIn(("LOG ONLY", "runout"), empty.messages)

    def test_lockout_blocks_runout_and_jam(self):
        t = self.tracking()
        t.policy.locked = True
        t.stationary(20)
        t.run(1, loaded=False)
        self.assertEqual(t.pauses, [])


class MonitorLoopTests(unittest.TestCase):
    def simulate(self, mode="auto"):
        """Run the normal monitor loop with a synthetic clock and simulated I/O."""
        from unittest.mock import patch, Mock
        import watchdog as w
        tick, answers, sent, reports = [0], [], [], []

        def now():
            return tick[0]/100

        def advance(_):
            tick[0] += 1
            if now() >= 85:
                w.stopping = True

        def sample(_):
            # First a runout, then a reload. End motion at 46 s while E advances.
            t = now()
            return not (13 <= t < 20), bool(int(min(46, t)) % 2)

        def write(fd, data):
            cmd = data.decode().strip()
            sent.append((now(),cmd))
            if cmd == "M105":
                reply = "ok T:14 B:15" if now() >= 70 else "ok T:215 B:60"
            elif cmd == "M114":
                reply = "ok X:%.2f Y:81 Z:1 E:%.2f" % (90+now(),now())
            elif cmd == "G199":
                reply = "ok P:1"
            else:
                self.fail("Unexpected command " + cmd)
            answers.append((reply+"\r\n").encode())
            return len(data)

        with patch.object(w,"Policy",lambda:Policy(log=lambda *args:None)), \
             patch.object(w,"time",Mock(monotonic=now,sleep=advance)), \
             patch.object(w,"os",Mock(write=write,read=lambda *_:answers.pop(0))), \
             patch.object(w,"select",Mock(select=lambda *_:(answers,[],[]))), \
             patch.object(w,"sensorctl",Mock(mode=lambda:mode)), \
             patch.object(w,"report",lambda state, **kw: reports.append((state,kw))), \
             patch.object(w.cbio,"sample",sample), patch.object(w.cbio,"log",Mock()), \
             patch.object(w,"stopping",False):
            w.run_link(45,46)
        self.assertEqual(reports[-1][0], "cold")
        self.assertFalse(reports[-1][1]["armed"])
        return [t for t,command in sent if command=="G199"]

    def test_full_loop_two_events_then_cooldown(self):
        runout, jam = self.simulate()
        self.assertTrue(13.19 <= runout < 13.4)
        self.assertTrue(61 <= jam < 70)

    def test_full_loop_restricted_modes(self):
        self.assertEqual(len(self.simulate("runout")),1)
        self.assertEqual(self.simulate("observe"),[])


class SerialTests(unittest.TestCase):
    def test_fragmented_replies(self):
        from unittest.mock import patch, Mock
        import watchdog as w
        line = w.Link(45)
        writer = Mock(side_effect=lambda fd, data:len(data))
        reader = Mock(side_effect=[b"ok T:21",b"3 B:60\r\n",b"ok X:13.5 Y:120 Z:50 E:10.25\n",b"ok P:1\n"])
        with patch.object(w, "os", Mock(read=reader,write=writer)), \
             patch.object(w, "select", Mock(select=lambda *a:([45],[],[]))), \
             patch.object(w.cbio,"log",Mock()):
            line.request(0,"M105")
            self.assertIsNone(line.poll(.01))
            self.assertEqual(w.parse_temperature(line.poll(.02)[1]),213.)
            line.request(1,"M114")
            self.assertEqual(w.parse_position(line.poll(1.1)[1]), (13.5,120,50,10.25))
            line.request(2,"G199")
            self.assertEqual(line.poll(2.9), ("G199","ok P:1"))
            for unwanted in ("G198","G1 X10","M104 S215","G197"):
                with self.assertRaises(RuntimeError):
                    line.request(3,unwanted)
            self.assertEqual(writer.call_count,3)

    def test_timeout_no_queued_pause(self):
        from unittest.mock import Mock,patch
        import watchdog as w
        line = w.Link(45)
        with patch.object(w,"os",Mock(write=Mock(return_value=5))) as io:
            line.request(1,"M105")
            with self.assertRaises(RuntimeError):
                line.request(1.1,"G199")
            with self.assertRaises(RuntimeError):
                line.poll(7)
            io.write.assert_called_once_with(45,b"M105\n")

    def test_reject_incomplete_readings(self):
        import watchdog as w
        for line in ["ok","ok B:60","ok T:nan","ok T:9999"]:
            with self.assertRaises(ValueError):
                w.parse_temperature(line)
        with self.assertRaises(ValueError):
            w.parse_position("ok X:50 Y:110 E:10")


if __name__ == "__main__":
    unittest.main()
