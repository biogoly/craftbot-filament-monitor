"""Local, private delivery settings and outgoing CraftBot alerts."""
import base64
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from getpass import getpass, GetPassWarning
import http.client
import json
import os
from pathlib import Path
import re
import smtplib
import ssl
import stat
import sys
import tempfile
import warnings
from urllib.parse import urlencode

CONFIG = Path.home() / ".config/cb2-alerts/delivery.json"
SUBJECTS = {"jam": "Possible filament jam", "runout": "Filament runout", "test": "Test alert"}
DETAILS = {
    "acknowledged": "Pause acknowledged. Check printer before local resume.",
    "unconfirmed": "Pause UNCONFIRMED. Check printer now.",
    "cleared": "Request cleared before pause. Check printer.",
    "test": "Test only. No printer commands sent.",
}


class Unreachable(Exception):
    """Connection failed before any message could be submitted."""


def validate(config):
    """Accept simple mailbox addresses or international numbers, one recipient each."""
    if not isinstance(config, dict):
        raise ValueError("Invalid configuration.")
    def field(key, pattern):
        value = config.get(key)
        if not isinstance(value, str) or not re.fullmatch(pattern, value):
            raise ValueError("Invalid " + key)
    field("label", r"[A-Za-z0-9 ._#-]{1,28}")
    field("channel", r"email|sms")
    field("secret", r"[^\x00-\x1f\x7f]{1,512}")
    if config["channel"] == "email":
        field("host", r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}")
        field("login", r"[!-~]{1,254}")
        field("port", r"465|587")
        for name in ("sender", "recipient"):
            field(name, r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
    else:
        field("account", r"AC[0-9a-fA-F]{32}")
        field("key", r"SK[0-9a-fA-F]{32}")
        for name in ("sender", "recipient"):
            field(name, r"\+[1-9][0-9]{6,14}")
    return config


def save_config(config, path=CONFIG):
    validate(config)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or path.parent.stat().st_uid != os.getuid():
        raise PermissionError("Expected a private settings directory.")
    path.parent.chmod(0o700)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
            tmp = Path(stream.name)
            json.dump(config, stream)
        tmp.replace(path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def load_config(path=CONFIG):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("Expected a private file owned by the current user.")
    return validate(json.loads(path.read_text()))


def hidden(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            return getpass(prompt)
        except GetPassWarning:
            raise RuntimeError("Hidden input unavailable. Use a private terminal.") from None


def configure():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise RuntimeError("Use an interactive terminal on the Pi.")
    if CONFIG.exists() and input("Replace existing alert settings? [y/N] ").lower() != "y":
        return
    channel = input("Channel (email or sms) [email] ").strip().lower() or "email"
    config = {"channel": channel,
              "label": input("Printer name [CraftBot 2 #1] ").strip() or "CraftBot 2 #1"}
    if channel == "email":
        host = input("SMTP server [smtp.gmail.com] ").strip() or "smtp.gmail.com"
        port = input("Port 465 for TLS or 587 for STARTTLS [465] ").strip() or "465"
        sender = input("From email address: ").strip()
        login = input("SMTP login [same as From] ").strip() or sender
        recipient = input("Send alerts to [same as From] ").strip() or sender
        secret = hidden("SMTP app password (hidden): ")
        if host.lower() == "smtp.gmail.com":
            secret = "".join(secret.split())
        config.update(host=host, port=port, sender=sender, login=login,
                      recipient=recipient, secret=secret)
    elif channel == "sms":
        print("Twilio SMS may incur charges. Use international numbers with +country code.")
        config.update(account=input("Account SID (AC...): ").strip(),
                      key=input("API key SID (SK...): ").strip(),
                      sender=input("Twilio sender number: ").strip(),
                      recipient=input("Your mobile number: ").strip(),
                      secret=hidden("API key secret (hidden): "))
    else:
        raise ValueError("Choose email or sms.")
    save_config(config)
    print("Saved privately on this Pi. No message sent. Restart the alert service after changes.")


def send_email(config, alert):
    msg = EmailMessage()
    msg["From"], msg["To"] = config["sender"], config["recipient"]
    msg["Date"], msg["Message-ID"] = formatdate(localtime=True), make_msgid(domain="cb2.invalid")
    msg["Subject"] = f"{config['label']} - {SUBJECTS[alert.cause]}"
    occurred = datetime.fromtimestamp(alert.timestamp, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    msg.set_content(f"{msg['Subject']}\n{occurred}\n\n{DETAILS[alert.outcome]}\n")
    context = ssl.create_default_context()
    port = int(config["port"])
    kwargs = {"host": config["host"], "port": port, "timeout": 12, "local_hostname": "cb2.invalid"}
    try:
        if port == 465:
            client = smtplib.SMTP_SSL(context=context, **kwargs)
        else:
            client = smtplib.SMTP(**kwargs)
    except (ssl.SSLError, smtplib.SMTPException):
        raise
    except OSError as error:
        raise Unreachable from error
    try:
        if port == 587:
            client.starttls(context=context)
        client.login(config["login"], config["secret"])
        client.send_message(msg)
    finally:
        client.close()


def send_sms(config, alert):
    timestamp = datetime.fromtimestamp(alert.timestamp, timezone.utc).strftime("%H:%M UTC")
    body = f"{config['label']} - {SUBJECTS[alert.cause]} at {timestamp}. {DETAILS[alert.outcome]}"
    form = urlencode({"From": config["sender"], "To": config["recipient"], "Body": body})
    auth = base64.b64encode(f"{config['key']}:{config['secret']}".encode()).decode("ascii")
    connection = http.client.HTTPSConnection("api.twilio.com", timeout=12,
                                             context=ssl.create_default_context())
    try:
        try:
            connection.connect()
        except ssl.SSLError:
            raise
        except OSError as error:
            raise Unreachable from error
        connection.request("POST", f"/2010-04-01/Accounts/{config['account']}/Messages.json", form,
                           {"Content-Type": "application/x-www-form-urlencoded",
                            "Authorization": "Basic " + auth})
        response = connection.getresponse()
        if response.status != 201:
            raise RuntimeError("Text provider rejected the request.")
    finally:
        connection.close()


def send(config, alert):
    if config["channel"] == "email":
        send_email(config, alert)
    else:
        send_sms(config, alert)
