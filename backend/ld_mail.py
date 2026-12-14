"""Email alerts to the TezHelp team: a new booking, a new Laundry Pro registration.

Plain SMTP from the Python standard library, so there is nothing to install and no mail service to sign up for. It works with any mailbox that offers SMTP (Gmail, Zoho, Google Workspace,
Brevo, Amazon SES...). The login is set on the server only, in backend/.env, never in the code or in chat:

  SMTP_HOST=smtp.gmail.com          SMTP_PORT=587  (465 also works)
  SMTP_USER=you@gmail.com           SMTP_PASSWORD=<a Gmail "app password", not the normal password>
  SMTP_FROM=TezHelp <you@gmail.com>   (optional, defaults to SMTP_USER)
  NOTIFY_EMAIL=shubh28107@gmail.com   (optional, defaults to this address; several can be separated by commas)

Without SMTP_HOST, SMTP_USER and SMTP_PASSWORD nothing is sent and a line is logged. A failure to send never stops a booking or a sign-up: it is sent in the background and any error is only logged.
"""
import asyncio
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

log = logging.getLogger("tezhelp.mail")
DEFAULT_TO = "shubh28107@gmail.com"
_tasks: set = set()                  # keeps background sends alive until they finish


def recipients() -> list:
    return [a.strip() for a in os.environ.get("NOTIFY_EMAIL", DEFAULT_TO).split(",") if a.strip()] or [DEFAULT_TO]


def configured() -> bool:
    return bool(os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASSWORD"))


def _send_now(subject: str, body: str, to: list) -> None:
    host, user, pw = os.environ["SMTP_HOST"], os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"]
    port = int(os.environ.get("SMTP_PORT") or 587)
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, os.environ.get("SMTP_FROM") or user, ", ".join(to)
    msg.set_content(body)
    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=20, context=ctx) as s:
            s.login(user, pw)
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=20) as s:
            s.starttls(context=ctx)
            s.login(user, pw)
            s.send_message(msg)


async def send(subject: str, body: str, to: list | None = None) -> bool:
    to = to or recipients()
    if not configured():
        log.info("email not sent (SMTP is not set up on this server): %s", subject)
        return False
    try:
        await asyncio.to_thread(_send_now, subject, body, to)
        return True
    except Exception as e:           # a mail problem must never break the booking or sign-up
        log.warning("email failed (%s): %s", subject, e)
        return False


def fire(subject: str, body: str) -> None:
    """Send in the background and return at once. Never raises."""
    try:
        t = asyncio.get_running_loop().create_task(send(subject, body))
        _tasks.add(t)
        t.add_done_callback(_tasks.discard)
    except Exception as e:
        log.warning("email not queued (%s): %s", subject, e)
