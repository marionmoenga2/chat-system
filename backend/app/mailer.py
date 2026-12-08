"""
Sends emails through Brevo's HTTPS API (Render's free plan blocks normal SMTP).
Settings come from environment variables. If they are missing, nothing is sent
and nothing breaks.
"""
import html
import os
import time
from collections import deque
from datetime import datetime

import httpx

BREVO_URL = "https://api.brevo.com/v3/smtp/email"

# Protection against someone flooding your inbox with fake sign-ups
MAX_ALERTS_PER_HOUR = 20
_recent_alerts = deque()


def mail_configured() -> bool:
    return all(
        os.getenv(name, "").strip()
        for name in ("BREVO_API_KEY", "MAIL_SENDER_EMAIL", "ADMIN_NOTIFY_EMAIL")
    )


def recipients() -> list:
    raw = os.getenv("ADMIN_NOTIFY_EMAIL", "")
    return [e.strip() for e in raw.replace(";", ",").split(",") if e.strip()]


def send_email(to_emails: list, subject: str, html_content: str):
    """Returns (ok, detail). Never raises."""
    key = os.getenv("BREVO_API_KEY", "").strip()
    sender_email = os.getenv("MAIL_SENDER_EMAIL", "").strip()
    if not key:
        return False, "BREVO_API_KEY is not set"
    if not sender_email:
        return False, "MAIL_SENDER_EMAIL is not set"
    if not to_emails:
        return False, "ADMIN_NOTIFY_EMAIL is not set"

    payload = {
        "sender": {"name": os.getenv("MAIL_SENDER_NAME", "ChatWave").strip() or "ChatWave", "email": sender_email},
        "to": [{"email": e} for e in to_emails],
        "subject": " ".join(subject.split())[:150],
        "htmlContent": html_content,
    }
    headers = {"api-key": key, "accept": "application/json", "content-type": "application/json"}

    try:
        response = httpx.post(BREVO_URL, headers=headers, json=payload, timeout=20)
    except httpx.HTTPError as exc:
        print("Email request failed:", repr(exc))
        return False, "Could not reach the email service"

    if response.status_code in (200, 201, 202):
        return True, "The email service accepted the message"

    message = ""
    try:
        message = (response.json() or {}).get("message", "")
    except ValueError:
        pass
    print("Email API error:", response.status_code, response.text[:300])
    return False, "The email service refused the request (HTTP %s): %s" % (response.status_code, message or "no details")


def _wrap(inner: str) -> str:
    return (
        '<div style="font-family:Arial,Helvetica,sans-serif;max-width:480px;margin:0 auto;'
        'padding:24px;color:#111827;line-height:1.5">' + inner + "</div>"
    )


def send_test():
    to = recipients()
    body = _wrap(
        "<h2 style='margin:0 0 12px'>Test email from ChatWave</h2>"
        "<p>If you can read this, email alerts for new sign-ups are working.</p>"
    )
    return send_email(to, "ChatWave test email", body)


def notify_new_signup(username: str, email: str):
    """Tells the administrator that someone is waiting for approval. Runs after the sign-up response."""
    to = recipients()
    if not to or not mail_configured():
        return

    # Skip if a flood of sign-ups is happening
    now = time.time()
    while _recent_alerts and now - _recent_alerts[0] > 3600:
        _recent_alerts.popleft()
    if len(_recent_alerts) >= MAX_ALERTS_PER_HOUR:
        print("New sign-up email skipped (hourly limit reached)")
        return
    _recent_alerts.append(now)

    link = os.getenv("ADMIN_APPROVALS_URL", "").strip()
    if link.startswith(("http://", "https://")):
        action = (
            '<p style="margin:20px 0"><a href="%s" style="background:#111827;color:#ffffff;'
            'padding:12px 20px;border-radius:8px;text-decoration:none;font-weight:bold">'
            "Review and approve</a></p>"
            '<p style="color:#6b7280;font-size:13px">Sign in to your admin panel first if it asks you to.</p>'
        ) % html.escape(link, quote=True)
    else:
        action = "<p>Sign in to your admin panel and open Approvals to review it.</p>"

    when = datetime.utcnow().strftime("%d %b %Y, %H:%M UTC")
    body = _wrap(
        "<h2 style='margin:0 0 12px'>A new account is waiting for approval</h2>"
        "<table style='border-collapse:collapse;margin:8px 0'>"
        "<tr><td style='padding:4px 16px 4px 0;color:#6b7280'>Username</td><td><b>%s</b></td></tr>"
        "<tr><td style='padding:4px 16px 4px 0;color:#6b7280'>Email</td><td>%s</td></tr>"
        "<tr><td style='padding:4px 16px 4px 0;color:#6b7280'>Requested</td><td>%s</td></tr>"
        "</table>%s"
        % (html.escape(username or ""), html.escape(email or ""), when, action)
    )

    ok, detail = send_email(to, "New sign-up waiting for approval: %s" % (username or ""), body)
    print("New sign-up email:", "sent" if ok else "NOT sent - " + detail)
