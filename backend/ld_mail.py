"""Email alerts to the TezHelp team: a new booking, a new Laundry Pro registration.

Two ways to send, set on the server only (backend/.env), never in the code or in chat:

1. Resend over HTTPS (use this on DigitalOcean, which blocks the SMTP ports):
     RESEND_API_KEY=re_...            from resend.com > API Keys
     RESEND_FROM=TezHelp <onboarding@resend.dev>    (optional; this default can only mail the address the Resend account was made with. Verify tezhelp.com in Resend to send from your own address and to others)
2. Plain SMTP (any mailbox that allows it: Gmail, Zoho, Brevo, SES...):
     SMTP_HOST, SMTP_PORT (587 or 465), SMTP_USER, SMTP_PASSWORD, SMTP_FROM (optional)

  NOTIFY_EMAIL=shubh28107@gmail.com   (optional, defaults to this address; several can be separated by commas)

Resend is used when RESEND_API_KEY is set, otherwise SMTP. With neither set, nothing is sent and a line is logged. A failure to send never stops a booking or a sign-up: it is sent in the background and any error is only logged.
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
    return bool(os.environ.get("RESEND_API_KEY") or (os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASSWORD")))


async def _send_resend(subject: str, body: str, to: list) -> None:
    import httpx
    async with httpx.AsyncClient(timeout=20) as cl:
        r = await cl.post("https://api.resend.com/emails", headers={"Authorization": f"Bearer {os.environ['RESEND_API_KEY']}"},
                          json={"from": os.environ.get("RESEND_FROM") or "TezHelp <onboarding@resend.dev>", "to": to, "subject": subject, "text": body})
        if r.status_code >= 300:
            raise RuntimeError(f"Resend said {r.status_code}: {r.text[:300]}")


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
        log.info("email not sent (no RESEND_API_KEY or SMTP settings on this server): %s", subject)
        return False
    try:
        if os.environ.get("RESEND_API_KEY"):
            await _send_resend(subject, body, to)
        else:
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
