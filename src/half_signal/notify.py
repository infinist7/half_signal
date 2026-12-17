"""Alert delivery: Slack incoming webhook + SMTP email. Channels without secrets are skipped."""

from __future__ import annotations

import logging
import os
import smtplib
from email.mime.text import MIMEText

import requests

log = logging.getLogger(__name__)


class Notifier:
    """send() returns True if at least one configured channel delivered (or dry-run).

    Partial success counts as delivered so that a broken channel doesn't cause the
    working one to repeat the same alert every run.
    """

    def __init__(self, dry_run: bool = False, env: dict | None = None):
        env = os.environ if env is None else env
        self.dry_run = dry_run
        self.slack_url = env.get("SLACK_WEBHOOK_URL") or None
        self.smtp = None
        if all(env.get(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "ALERT_EMAIL_TO")):
            self.smtp = dict(host=env["SMTP_HOST"], port=int(env.get("SMTP_PORT") or 587),
                             user=env["SMTP_USER"], password=env["SMTP_PASSWORD"],
                             to=[a.strip() for a in env["ALERT_EMAIL_TO"].split(",") if a.strip()])
        self.sent: list[tuple[str, str]] = []

    @property
    def channels(self) -> list[str]:
        return [n for n, on in (("slack", self.slack_url), ("email", self.smtp)) if on]

    def send(self, subject: str, body: str) -> bool:
        self.sent.append((subject, body))
        if self.dry_run or not self.channels:
            log.info("[dry-run] %s\n%s", subject, body)
            print(f"\n[ALERT dry-run] {subject}\n{body}\n")
            return True
        ok = []
        if self.slack_url:
            ok.append(self._slack(subject, body))
        if self.smtp:
            ok.append(self._email(subject, body))
        return any(ok)

    def _slack(self, subject: str, body: str) -> bool:
        try:
            r = requests.post(self.slack_url, json={"text": f"*{subject}*\n{body}"}, timeout=20)
        except Exception as e:  # noqa: BLE001 — never log the exception text: it contains the webhook URL
            log.error("slack failed: %s", type(e).__name__)
            return False
        if r.status_code >= 400:
            log.error("slack failed: HTTP %s", r.status_code)
            return False
        return True

    def _email(self, subject: str, body: str) -> bool:
        s = self.smtp
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = s["user"]
        msg["To"] = ", ".join(s["to"])
        try:
            if s["port"] == 465:
                with smtplib.SMTP_SSL(s["host"], s["port"], timeout=30) as c:
                    c.login(s["user"], s["password"])
                    c.sendmail(s["user"], s["to"], msg.as_string())
            else:
                with smtplib.SMTP(s["host"], s["port"], timeout=30) as c:
                    c.starttls()
                    c.login(s["user"], s["password"])
                    c.sendmail(s["user"], s["to"], msg.as_string())
            return True
        except Exception as e:  # noqa: BLE001
            log.error("email failed: %s", type(e).__name__)  # don't echo server/credential details
            return False
