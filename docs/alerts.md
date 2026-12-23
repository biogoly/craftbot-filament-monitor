# Email or text alerts

[Project home](../README.md) · [Monitor setup](setup.md) · [Printing and recovery](operation.md)

This optional service reads the existing `cb2-watchdog.service` journal on the Pi. It never opens the printer port, changes monitor mode or sends G-code. It can be added to an installed monitor without reinstalling or restarting it.

> **Stay with the printer.** Messages can be delayed or missed. A pause acknowledgment means the firmware accepted the command. Confirm that the printer actually parked. Recover and resume at the touchscreen.

## What triggers a message

| Monitor event | Message |
| --- | --- |
| Automatic runout request | Filament runout |
| Automatic jam request | Possible filament jam |
| Manual pause alone | None. [Wait for tracking to disarm before unloading](operation.md#when-the-head-parks). An immediate unload can still trigger runout. |
| `observe` mode, or a jam in `runout` mode | None. The monitor only logs the event. |

Each alert includes your printer label, UTC time and whether the pause was acknowledged, cleared before transmission or unconfirmed. A lost connection or a missing reply after 13 seconds gives an unconfirmed alert. Check the printer immediately. The listener ignores ordinary switch changes, boot messages and old events from before it started.

## Choose one delivery method

### Gmail

The **sender** is the account the Pi uses to send alerts. The **recipient** is the inbox you check. You can use a dedicated sender for the printers and your usual email as the recipient, or use one account for both.

1. Sign into the **sending account** in a browser and turn on [2-Step Verification](https://myaccount.google.com/signinoptions/two-step-verification).
2. Open [App passwords](https://myaccount.google.com/apppasswords). Check the account icon, enter `CraftBot` as the app name and select **Create**. If this option is unavailable, check [Google’s eligibility requirements](https://support.google.com/accounts/answer/185833).
3. Google shows a **16-character code**, usually in four groups. Keep it private. At the Pi’s hidden password prompt, enter this code. Spaces are fine. Nothing appears as you type. **Never enter your regular Google sign-in password.**
4. Use `smtp.gmail.com` and port `465`. The login is the full sending address. If you change your Google account password, generate a replacement app password and [update the Pi](#change-or-disable-alerts).

### Other email providers

Use an account that supports password-based SMTP over TLS. Use an app-specific password where available and the provider’s server on port 465 (TLS) or 587 (STARTTLS). This add-on cannot sign in to an OAuth-only provider.

### SMS

Text alerts use a [Twilio messaging account](https://www.twilio.com/docs/messaging/api/message-resource) and can incur charges, including for a test. Have the Account SID, [API key SID and secret](https://www.twilio.com/docs/usage/requests-to-twilio), SMS-capable sender number and a permitted recipient ready. Enter numbers with their country code, starting with `+`. Provider restrictions still apply.

### Private settings

Keep the app password or API key secret out of chat, shell arguments, screenshots and Git. Enter it only at the hidden prompt. The Pi stores it in plain text in `~/.config/cb2-alerts/delivery.json`, accessible to that account and system administrators. The directory is mode 700 and the file mode 600. Use a dedicated credential you can revoke. The provider receives your delivery addresses and message. The listener sends no printer serial number or raw journal lines.

## Install alongside the monitor

Use the Pi account that runs the existing monitor. The watchdog should already be installed, active and logging. No extra Python packages are required. From the repository root on the Pi, or from the extracted alerts package, run the following.

```bash
cd monitor
python3 -B alerts.py check
```

Continue only if it reports that the watchdog journal is readable. If the check fails, confirm `systemctl --user status cb2-watchdog.service` and `journalctl --user -b -u cb2-watchdog.service -n 5` show the correct service under this account. Keep any diagnostic output private.

Copy the four alert files and enter the settings. This leaves the existing monitor alone.

```bash
dest="$HOME/.local/share/cb2-alerts"
install -d -m 700 "$dest"
mkdir -p "$HOME/.config/systemd/user"
install -m 600 alert_events.py alert_delivery.py alerts.py "$dest/"
install -m 644 cb2-alerts.service "$HOME/.config/systemd/user/"
python3 -B "$dest/alerts.py" configure
```

Pick `email` or `sms`, set a short printer name and enter the account details in the terminal. A test sends **one real message** to the configured recipient without touching the machine.

```bash
python3 -B ~/.local/share/cb2-alerts/alerts.py test
```

Look for the test message on your phone or in your inbox. Provider acceptance does not guarantee delivery. If the alert is missing, check spam, account restrictions, the destination, network connectivity and the Pi clock before enabling the service.

```bash
systemctl --user daemon-reload
systemctl --user enable --now cb2-alerts.service
systemctl --user status cb2-alerts.service --no-pager
journalctl --user -u cb2-alerts.service -n 10 --no-pager
```

The service uses the same account’s boot settings as the monitor. See [startup without login](setup.md#6-start-in-observation-mode). It begins watching new decisions immediately. No need to create a real jam.

## Change or disable alerts

To change the account, label or destination, run the installed `configure` and `test` commands again. After confirming the test arrives, run `systemctl --user restart cb2-alerts.service` to load the changes. The original settings stay active in memory until the restart.

To stop just the alerts, run `systemctl --user disable --now cb2-alerts.service`. To retire them, revoke the provider credential and remove the private settings file, the `~/.local/share/cb2-alerts` directory and the `cb2-alerts.service` unit. Leave the separate watchdog files in place.

## Limits and tests

- Only new decisions made while the listener is running produce alerts. Jobs that never arm, physical problems the sensor misses and a Pi losing power cannot generate a reliable alert.
- Up to 32 messages wait in memory. A shutdown or journal failure can lose queued alerts. Events over five minutes old are skipped. A failed connection before submission gets up to two more attempts after 10 and 30 seconds. A test has one attempt. The service avoids retries after an uncertain submission to reduce duplicate messages.
- The listener recognizes the message format of the included watchdog. Retest it if you change the log strings, the service name or where logs are written.
- The alert tests use simulated providers, with no real email, SMS, serial traffic or GPIO. Run `python3 -B -m unittest discover -s ../tests -p 'test_alert*.py'` from the `monitor` directory. Test delivery on your own Pi before depending on it.
