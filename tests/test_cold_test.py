"""Replay the supervised cold trial with no GPIO, printer, service or terminal."""
from contextlib import nullcontext, redirect_stderr
from io import StringIO
from pathlib import Path
import unittest
from unittest.mock import Mock, call, patch

import cold_test as cb


def ready_gate():
    gate = cb.Gate()
    for ms in range(0, 2010, 10):
        gate.step(ms / 1000, True)
    return gate


class GateTests(unittest.TestCase):
    def test_start_requires_loaded_and_wait(self):
        for presence, action in [(False, None), (True, b"A")]:
            with self.assertRaises(RuntimeError):
                cb.Gate().step(0, presence, action)
        self.assertEqual(ready_gate().state, "READY")

    def test_disarmed_runout_and_early_rearm_refused(self):
        gate = ready_gate()
        for ms in range(2010, 2510, 10):
            self.assertIsNone(gate.step(ms / 1000, False))
        self.assertEqual(gate.step(2.51, False, b"A"), "REFUSED")
        self.assertEqual(gate.step(2.52, True, b"A"), "REFUSED")
        self.assertEqual(gate.state, "READY")

    def test_bounce_then_gap_resets_debounce(self):
        gate = ready_gate()
        self.assertEqual(gate.step(2.01, True, b"A"), "ARMED")
        for ms in range(2020, 2220, 10):
            self.assertIsNone(gate.step(ms / 1000, False))
        gate.step(2.22, True)
        gate.step(2.23, False)
        for ms in range(2500, 2700, 10):
            self.assertIsNone(gate.step(ms / 1000, False))
        self.assertEqual(gate.step(2.71, False), "TRIP")
        self.assertEqual(gate.state, "HOLD")

    def test_timeout_never_trips(self):
        for arm in (True, False):
            gate = ready_gate()
            if arm:
                gate.step(2.01, True, b"A")
                self.assertEqual(gate.deadline, 92.01)
            else:
                self.assertEqual(gate.deadline, 302)
            self.assertEqual(gate.step(gate.deadline, False), "EXPIRED")
            self.assertIsNone(gate.step(gate.deadline - 1, True, b"A"))
            self.assertEqual(gate.step(gate.deadline, False), "EXIT")


class MonitorTests(unittest.TestCase):
    def simulate(self, responses, actions):
        # 10 ms samples. Remove, reload, then remove again.
        ticks = range(601)
        clock, console, poll = Mock(), Mock(), Mock()
        clock.monotonic.side_effect = [i / 100 for i in ticks]
        console.read.side_effect = [actions[i] for i in ticks if i in actions]
        poll.select.side_effect = [([0] if i in actions else [], [], []) for i in ticks]
        signals = Mock(side_effect=[(i < 245 or 300 <= i < 480, False) for i in ticks])
        self.serial = Mock(side_effect=responses)
        with patch.multiple(cb, sample=signals, exchange=self.serial, log=Mock(),
                            select=poll, time=clock, os=console):
            return cb.monitor(123, 456)

    def test_one_pause_even_with_reload_rearm_or_serial_failure(self):
        for reply, code in [("ok P:1", 0), ("", 3), ("ok", 3), ("ok P:0", 3),
                            (RuntimeError("write failed"), 3), (OSError("port lost"), 3)]:
            actions = {210: b"A\n", 450: b"A\n", 600: b"Q\n"}
            self.assertEqual(self.simulate([reply], actions), code)
            self.assertEqual(self.serial.call_args_list, [call(456, b"G199\n", 10)])

    def test_no_operator_arm_or_control_lost(self):
        for actions, code in [({600: b"Q\n"}, 2), ({210: b"A\n", 250: b""}, 1),
                              ({210: b"A\n", 250: b"Q\n"}, 2), ({210: b"A"}, 1)]:
            self.assertEqual(self.simulate([], actions), code)
            self.serial.assert_not_called()


class StartupTests(unittest.TestCase):
    def test_no_hardware_before_interactive_idle_confirmation(self):
        pins, console = Mock(), Mock()
        with patch.multiple(cb, os=console, inputs=pins, sys=Mock(platform="linux")):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                cb.main([])
            for platform, uid, missing_tty in [("win32", 1, None), ("linux", 0, None),
                                                ("linux", 1, 0), ("linux", 1, 1)]:
                cb.sys.platform = platform
                console.geteuid.return_value = uid
                console.isatty.side_effect = lambda fd: fd != missing_tty
                with self.assertRaises(RuntimeError):
                    cb.main(["--idle"])
        pins.assert_not_called()

    def test_loaded_and_checked_printer_required_before_monitor(self):
        console, installer, monitor = Mock(), Mock(), Mock()
        console.geteuid.return_value = 1000
        console.isatty.return_value = True
        installer.checked_printer.side_effect = [RuntimeError("refused"), nullcontext(456)]
        samples = Mock(side_effect=[(False, False), (True, False), (True, False)])
        with patch.dict("sys.modules", {"install": installer}), \
             patch.multiple(cb, os=console, sys=Mock(platform="linux"), log=Mock(),
                            time=Mock(), inputs=Mock(return_value=123), sample=samples,
                            monitor=monitor):
            with self.assertRaises(RuntimeError):
                cb.main(["--idle"])
            installer.checked_printer.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "refused"):
                cb.main(["--idle"])
            monitor.assert_not_called()
            cb.main(["--idle"])
            monitor.assert_called_once_with(123, 456)
        self.assertEqual(console.close.call_args_list, [call(123)] * 3)


class FixtureTests(unittest.TestCase):
    def test_only_cold_homing_sweeps_and_finish(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "CB2PAUSE.gcode"
        commands = [line for line in path.read_text(encoding="ascii").splitlines()
                    if not line.startswith(";")]
        expected = ["T0", "M104 S0", "M140 S0", "G28 X0 Y0", "G28 Z0", "G21",
                    "G90", "G1 Z20 F300", "G1 X85 Y75 F1200"]
        for row in range(50):
            y = 75 + row
            if row:
                expected.append(f"G1 Y{y} F1200")
            xs = range(164, 84, -1) if row % 2 else range(86, 166)
            expected.extend(f"G1 X{x} Y{y} F1200" for x in xs)
        expected.extend(["G28 X0 Y0", "M84"])
        self.assertEqual(commands, expected)


if __name__ == "__main__":
    unittest.main()
