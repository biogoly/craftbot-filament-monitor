"""Exercise the separate notification listener with local, synthetic journal entries."""
import json
import unittest

import alert_events as events
from watchdog import Policy


def record(text, when=10, actor="test", unit=events.WATCHDOG):
    return json.dumps({"_SYSTEMD_USER_UNIT": unit, "_SYSTEMD_INVOCATION_ID": actor,
                       "__REALTIME_TIMESTAMP": str(int((1_700_000_000 + when)*1e6)),
                       "__MONOTONIC_TIMESTAMP": str(int(when*1e6)),
                       "MESSAGE": f"{when:7.2f}s {text}"})


ACK = "Pause acknowledged. Resume locally only."


class EventTests(unittest.TestCase):
    def setUp(self):
        self.listener = events.Events()

    def receive(self, *lines):
        return [a for line in lines for a in self.listener.feed(line)]

    def test_watchdog_policy_output_and_single_notification(self):
        for when, cause in [(300, "runout"), (450, "jam"), (600, "jam")]:
            output = []
            p = Policy(log=lambda *parts: output.append(record(" ".join(parts), when)))
            p.trip(when, cause, "auto")
            output.extend([record("TX G199", when+.1), record(ACK, when+.3),
                           record(ACK, when+.4), record("SWITCH loaded", when+17)])
            self.assertEqual(self.receive(*output),
                             [events.Alert(cause, "acknowledged", 1_700_000_000 + when)])
            self.assertIsNone(self.listener.expire(when+18))

    def test_no_alert_for_mode_suppression_or_manual_pause(self):
        output = []
        p = Policy(log=lambda *parts: output.append(record(" ".join(parts))))
        for cause, mode in (("jam", "runout"), ("runout", "observe"), ("jam", "observe")):
            p.trip(10, cause, mode)
        for text in ("DISARM feed-stopped", "TX G199", ACK, "SWITCH empty",
                     "SWITCH loaded", "ARMED auto", "DISARM cold", "Waiting"):
            output.append(record(text))
        self.assertEqual(self.receive(*output), [])
        self.assertIsNone(self.listener.expire(50))

    def test_failed_or_unanswered_request_never_claims_a_pause(self):
        for tail in [[], [record("TX G199")],
                     [record("Connection locked out RuntimeError('No reply')")],
                     [record("TX G199"), record(ACK, actor="another")],
                     [record(ACK)], [record("Serial port closed.")],
                     [record("TX G199"), record(ACK, when=29)]]:
            output = self.receive(record("Requesting one pause for jam"), *tail)
            alert = self.listener.expire(24)
            if alert:
                output.append(alert)
            self.assertEqual(output, [events.Alert("jam", "unconfirmed", 1_700_000_010)])
            self.assertIsNone(self.listener.expire(50))

    def test_expired_or_mode_change(self):
        for text in ("Expired or cleared request runout", "Mode observe"):
            output = self.receive(record("Requesting one pause for runout"), record(text))
            self.assertEqual(output, [events.Alert("runout", "cleared", 1_700_000_010)])

    def test_irrelevant_or_bad_input(self):
        msg = "Requesting one pause for runout"
        data = ["", "{}", "null", "[]", "garbage", record(msg, unit="other.service"),
                record("RX " + msg), record(msg + " extra"), record("TX G199"), record(ACK)]
        self.assertEqual(self.receive(*data), [])
        self.assertIsNone(self.listener.expire(30))
