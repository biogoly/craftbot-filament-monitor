"""Offline delivery checks. All network clients and credentials are fake."""
import base64
from contextlib import ExitStack
import json
import os
from pathlib import Path
import ssl
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch, sentinel
from urllib.parse import parse_qs

import alert_delivery as delivery
from alert_events import Alert


EMAIL = dict(channel="email", label="Test printer", host="smtp.example.invalid",
             port="465", login="test-user", secret="mock-password",
             sender="from@example.invalid", recipient="to@example.invalid")
SMS = dict(channel="sms", label="Test printer", account="AC" + "a" * 32,
           key="SK" + "b" * 32, secret="mock-token", sender="+12025550100",
           recipient="+12025550101")
RUNOUT = Alert("runout", "acknowledged", 1_700_000_000)
JAM = Alert("jam", "unconfirmed", 1_700_000_000)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch("socket.create_connection", side_effect=AssertionError("network")))
        stack.enter_context(patch.object(ssl, "create_default_context", return_value=sentinel.tls))
        self.tls = stack.enter_context(patch.object(delivery.smtplib, "SMTP_SSL"))
        self.smtp = stack.enter_context(patch.object(delivery.smtplib, "SMTP"))
        self.https = stack.enter_context(patch.object(delivery.http.client, "HTTPSConnection"))

    def test_implicit_tls_and_minimal_email(self):
        delivery.send(EMAIL, RUNOUT)
        self.smtp.assert_not_called()
        self.tls.assert_called_once_with(host=EMAIL["host"], port=465, timeout=12,
                                         local_hostname="cb2.invalid", context=sentinel.tls)
        client = self.tls.return_value
        client.starttls.assert_not_called()
        client.login.assert_called_once_with(EMAIL["login"], EMAIL["secret"])
        client.send_message.assert_called_once()
        msg = client.send_message.call_args.args[0]
        self.assertEqual((msg["From"], msg["To"]), (EMAIL["sender"], EMAIL["recipient"]))
        self.assertEqual(msg["Subject"], "Test printer - Filament runout")
        self.assertIn("Pause acknowledged", msg.get_content())
        self.assertIn("22:13:20 UTC", msg.get_content())
        self.assertTrue(msg["Message-ID"].endswith("@cb2.invalid>"))
        for key in ("login", "host", "secret"):
            self.assertNotIn(EMAIL[key], msg.as_string())
        client.close.assert_called_once()

    def test_starttls_precedes_login(self):
        delivery.send(dict(EMAIL, port="587"), JAM)
        self.tls.assert_not_called()
        self.assertEqual(self.smtp.call_args.kwargs["port"], 587)
        client = self.smtp.return_value
        self.assertEqual(client.method_calls[:2], [
            call.starttls(context=sentinel.tls), call.login(EMAIL["login"], EMAIL["secret"])])
        self.assertIn("UNCONFIRMED", client.send_message.call_args.args[0].get_content())
        client.close.assert_called_once()

    def test_tls_failure_never_authenticates_or_sends(self):
        self.tls.side_effect = ssl.SSLError("handshake failed")
        self.smtp.return_value.starttls.side_effect = ssl.SSLError("upgrade failed")
        for port in ("465", "587"):
            with self.subTest(port=port), self.assertRaises(ssl.SSLError):
                delivery.send(dict(EMAIL, port=port), RUNOUT)
        for client in (self.tls.return_value, self.smtp.return_value):
            client.login.assert_not_called()
            client.send_message.assert_not_called()
        self.smtp.return_value.close.assert_called_once()

    def test_sms_https_request_and_message_privacy(self):
        client = self.https.return_value
        client.getresponse.return_value.status = 201
        delivery.send(SMS, JAM)
        self.https.assert_called_once_with("api.twilio.com", timeout=12, context=sentinel.tls)
        client.request.assert_called_once()
        method, path, data, headers = client.request.call_args.args
        self.assertEqual((method, path), ("POST", f"/2010-04-01/Accounts/{SMS['account']}/Messages.json"))
        self.assertEqual(headers["Content-Type"], "application/x-www-form-urlencoded")
        expected = base64.b64encode(f"{SMS['key']}:{SMS['secret']}".encode()).decode()
        self.assertEqual(headers["Authorization"], "Basic " + expected)
        form = parse_qs(data, strict_parsing=True)
        self.assertEqual(set(form), {"From", "To", "Body"})
        self.assertEqual((form["From"], form["To"]), ([SMS["sender"]], [SMS["recipient"]]))
        body, = form["Body"]
        self.assertIn("Possible filament jam", body)
        self.assertIn("UNCONFIRMED", body)
        for key in ("account", "key", "secret", "recipient", "sender"):
            self.assertNotIn(SMS[key], body)
        client.close.assert_called_once()

    def test_sms_rejection_does_not_echo_provider_details(self):
        client = self.https.return_value
        response = client.getresponse.return_value
        response.status = 403
        response.reason = SMS["secret"]
        with self.assertRaises(RuntimeError) as error:
            delivery.send(SMS, RUNOUT)
        self.assertNotIn(SMS["secret"], str(error.exception))
        client.close.assert_called_once()


class ConfigTests(unittest.TestCase):
    def test_unsafe_config_rejected(self):
        for config in (dict(EMAIL, port="25"), dict(EMAIL, label="Test\r\nBcc: other"),
                       dict(EMAIL, recipient="one@example.invalid,two@example.invalid"),
                       dict(SMS, recipient="2025550101"), dict(SMS, secret="")):
            with self.assertRaises(ValueError):
                delivery.validate(config)

    def test_owner_permissions_and_symlink_checked_before_read(self):
        path = Mock()
        path.read_text.return_value = json.dumps(EMAIL)
        with patch.object(os, "getuid", return_value=1000, create=True):
            for kind, mode, owner in [(stat.S_IFREG, 0o644, 1000), (stat.S_IFREG, 0o600, 1001),
                                      (stat.S_IFLNK, 0o600, 1000)]:
                path.lstat.return_value = SimpleNamespace(st_mode=kind | mode, st_uid=owner)
                with self.assertRaises(PermissionError):
                    delivery.load_config(path)
            path.read_text.assert_not_called()
            path.lstat.return_value = SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_uid=1000)
            self.assertEqual(delivery.load_config(path), EMAIL)

    @unittest.skipUnless(os.name == "posix", "requires POSIX file modes")
    def test_private_file_round_trip(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "alerts" / "delivery.json"
            delivery.save_config(SMS, path)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(delivery.load_config(path), SMS)
