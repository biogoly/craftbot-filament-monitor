"""Offline tests for the first-install helper. USB and GPIO are simulated."""
import json
import os
import sys
import tempfile
import unittest
from contextlib import nullcontext, redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import call, patch

import install

DEVICE = [*install.USB, "test-fixture"]
FIRMWARE = ("ok FIRMWARE_VERSION:1.1.12701 EXTRUDER_COUNT:1 "
            "MACHINE_TYPE:CraftBot FIRMWARE_NAME:pr3Dator")
TEMPS = "ok T:22 B:23"
POSITION = "ok X:0 Y:100 Z:15.8 E:1.22"


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(install.shutil, "which", return_value="/usr/bin/fuser"))
        self.identity = self.enterContext(patch.object(install.cbio, "identity", return_value=DEVICE))
        self.printer = self.enterContext(patch.object(install.cbio, "printer", return_value=nullcontext(8)))
        self.exchange = self.enterContext(patch.object(install.cbio, "exchange",
                                                      side_effect=[FIRMWARE, TEMPS, POSITION]))

    def test_no_control_commands(self):
        with install.checked_printer(DEVICE) as fd:
            self.assertEqual(fd, 8)
        self.printer.assert_called_once_with(DEVICE)
        self.assertEqual(self.exchange.call_args_list, [
            call(8, b"M115\n", 6), call(8, b"M105\n", 5), call(8, b"M114\n", 5)])

    def test_wrong_or_blank_identity_never_opens_port(self):
        for device in ([*install.USB, ""], ["other"] + DEVICE[1:], [*install.USB, "changed"]):
            self.identity.return_value = device
            with self.assertRaises(RuntimeError), install.checked_printer(DEVICE):
                self.fail("Unexpected connection")
        self.printer.assert_not_called()

    def test_fuser_required(self):
        with patch.object(install.shutil, "which", return_value=None):
            with self.assertRaises(RuntimeError), install.checked_printer():
                self.fail("Unexpected connection")
        self.printer.assert_not_called()

    def test_refuses_hot_wrong_or_missing_data(self):
        for replies in [
            [FIRMWARE.replace("12701", "12702")],
            [FIRMWARE, "ok T:40 B:22"], [FIRMWARE, "ok T:22 B:65"],
            [FIRMWARE, "ok T:22"], [FIRMWARE, ""], [FIRMWARE, "Error T:20 B:20"],
            [FIRMWARE, TEMPS, "ok X:0 Y:0 Z:0"], [FIRMWARE, TEMPS, ""],
        ]:
            with self.subTest(replies=replies):
                self.exchange.side_effect = replies
                with self.assertRaises((ValueError, RuntimeError)), install.checked_printer():
                    self.fail("Unexpected permission to proceed")

    def test_install_requires_explicit_idle(self):
        with patch.object(sys, "argv", ["install.py", "install"]), redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as error:
                install.main()
        self.assertEqual(error.exception.code, 2)
        self.printer.assert_not_called()

    def test_signal_monitor_closes_gpio_and_never_opens_serial(self):
        with (patch.object(install.cbio, "inputs", return_value=7),
              patch.object(install.cbio, "sample", side_effect=KeyboardInterrupt),
              patch.object(os, "close") as close, patch("builtins.print")):
            with self.assertRaises(KeyboardInterrupt):
                install.check_sensor()
            close.assert_called_once_with(7)
        self.printer.assert_not_called()


class LocalInstallTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.dest, self.unit = install.locations(self.home)

    def test_observation_first_and_private_identity(self):
        install.write_installation(self.home, DEVICE)
        self.assertEqual((self.dest / "mode").read_text(), "observe\n")
        self.assertEqual(json.loads((self.dest / "station.json").read_text()), {"usb": DEVICE})
        self.assertEqual(self.unit.read_bytes(), (install.SOURCE / install.UNIT).read_bytes())
        for program in install.PROGRAMS:
            self.assertEqual((self.dest / program).read_bytes(), (install.SOURCE / program).read_bytes())
        if os.name == "posix":
            self.assertEqual(self.dest.stat().st_mode & 0o077, 0)

    def test_existing_install_left_intact(self):
        install.write_installation(self.home, DEVICE)
        (self.dest / "mode").write_text("runout\n")
        with self.assertRaises(FileExistsError):
            install.install(self.home)
        self.assertEqual((self.dest / "mode").read_text(), "runout\n")

    def test_existing_unit_left_intact(self):
        self.unit.parent.mkdir(parents=True)
        self.unit.write_text("unrelated")
        with self.assertRaises(FileExistsError):
            install.write_installation(self.home, DEVICE)
        self.assertEqual(self.unit.read_text(), "unrelated")
        self.assertFalse(self.dest.exists())

    def test_failed_staging_exposes_no_partial_program(self):
        with patch.object(install.shutil, "copyfile", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                install.write_installation(self.home, DEVICE)
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.unit.exists())
