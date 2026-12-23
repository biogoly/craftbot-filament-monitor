"""No network, GPIO, password, email or SMS service is used here."""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
import subprocess
import unittest
from unittest.mock import Mock, patch

import alerts
from alert_events import Alert
from test_alert_events import ACK, record


class ListenerTests(unittest.TestCase):
    def test_follows_every_line_since_start(self):
        with patch.object(alerts.time, "time", return_value=1234.75):
            self.assertEqual(alerts.journal_command(), [
                "journalctl", "--user", "-b", "-u", "cb2-watchdog.service", "--no-pager",
                "-o", "json", "--follow", "--no-tail", "--since", "@1234.750000"])

    def test_check_source_never_replays_past_alerts(self):
        probe = subprocess.CompletedProcess([], 0, record("Requesting one pause for jam").encode())
        with patch.object(alerts.subprocess, "run", return_value=probe), \
             patch.object(alerts, "send") as sender, redirect_stdout(StringIO()):
            alerts.check_source()
            probe.stdout = b""
            with self.assertRaises(RuntimeError):
                alerts.check_source()
            sender.assert_not_called()

    def test_fragmented_stream_and_complete_events(self):
        lines = [record("Requesting one pause for runout"), record("TX G199"), record(ACK),
                 record("DISARM feed-stopped", 200), record("LOG ONLY jam", 210),
                 record("Requesting one pause for jam", 310), record("TX G199", 310),
                 record("Connection locked out", 320)]
        stream = ("\n".join(lines) + "\n").encode()
        with patch.object(alerts.select, "select", return_value=([1], [], [])), \
             patch.object(alerts.os, "read", side_effect=[stream[:7], stream[7:340], stream[340:], b""]):
            reader = alerts.follow(Mock())
            self.assertEqual(next(reader), Alert("runout", "acknowledged", 1_700_000_010))
            self.assertEqual(next(reader), Alert("jam", "unconfirmed", 1_700_000_310))
            with self.assertRaises(RuntimeError):
                next(reader)

    def test_missing_ack_when_nothing_else_arrives(self):
        with patch.object(alerts.select, "select", side_effect=[([1], [], []), ([], [], [])]), \
             patch.object(alerts.os, "read", return_value=(record("Requesting one pause for jam")+"\n").encode()), \
             patch.object(alerts.time, "monotonic", return_value=25):
            alert = next(alerts.follow(Mock()))
        self.assertEqual(alert, Alert("jam", "unconfirmed", 1_700_000_010))


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.log = stack.enter_context(redirect_stdout(StringIO()))
        self.send = stack.enter_context(patch.object(alerts, "send"))
        self.clock = stack.enter_context(patch.object(alerts, "time"))
        self.clock.time.return_value = 1000
        self.alert = Alert("jam", "acknowledged", 998)

    def test_retries_only_on_pre_submission_failure(self):
        self.send.side_effect = [alerts.Unreachable, alerts.Unreachable, None]
        self.assertTrue(alerts.deliver({}, self.alert))
        self.assertEqual(self.send.call_count, 3)
        self.assertEqual([item.args[0] for item in self.clock.sleep.call_args_list], [10, 30])

    def test_unknown_result_never_retried_and_private_details_not_logged(self):
        self.send.side_effect = TimeoutError("private provider reply")
        self.assertFalse(alerts.deliver({}, self.alert))
        self.assertNotIn("private provider reply", self.log.getvalue())
        self.send.assert_called_once()
        self.clock.sleep.assert_not_called()

    def test_connection_test_is_one_attempt(self):
        self.send.side_effect = alerts.Unreachable
        self.assertFalse(alerts.deliver({}, Alert("test", "test", 999)))
        self.send.assert_called_once()

    def test_stale_event_dropped(self):
        self.assertFalse(alerts.deliver({}, Alert("runout", "unconfirmed", 40)))
        self.send.assert_not_called()
