"""Crowd alerts by email over SMTP (for example Gmail with an App Password).

Without SMTP keys the caller gets a "preview" and nothing is sent. A delivery is only reported as
"sent" when the mail server accepted it, and a failed email never breaks a trip check.
"""
from __future__ import annotations

from email.message import EmailMessage
import logging
import re
import smtplib
import ssl

from app.core.config import Settings

logger = logging.getLogger("commutepulse.email")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MODE_NAMES = {"bus": "Bus", "suburban_train": "Train", "metro": "Metro"}
SMTP_TIMEOUT_S = 12
MAX_OPTIONS_IN_EMAIL = 3


def email_status() -> dict:
    """Read .env fresh each time, so adding the keys does not need a restart."""
    configured = Settings().email_configured
    return {
        "configured": configured,
        "note": "Email is ready to send." if configured
        else "Preview only. Add SMTP_USER and SMTP_PASSWORD to the .env file to send real emails.",
    }


def _service_text(option: dict) -> str:
    """One line a rider can act on, such as "Train 40082, leaves GUINDY 18:36, arrives 18:45, 36% full"."""
    legs = option.get("legs") or []
    name = " then ".join(f"{MODE_NAMES.get(leg['transport_mode'], '')} {leg['route_code']}".strip() for leg in legs) \
        or f"{MODE_NAMES.get(option['transport_mode'], '')} {option['route_code']}".strip()
    return (
        f"{name}, leaves {option.get('origin_stop_name') or 'your stop'} {option['suggested_departure']}, "
        f"arrives {option['estimated_arrival']}, {option['estimated_occupancy_pct']:.0f}% full"
    )


def build_email(result: dict, relief: dict | None) -> tuple[str, str]:
    """Subject and text for one trip. Alternatives are listed only when the usual service is crowded."""
    trip = f"{result['origin']} to {result['destination']}"
    service = relief["crowded_service"] if relief else result["primary_decision"]
    pct = f"{service['estimated_occupancy_pct']:.0f}%"
    lines = [f"CommutePulse {'crowd alert' if relief else 'trip check'}", "", f"Crowd forecast for your trip: {trip}"]
    if result.get("time_note"):
        lines.append(result["time_note"])

    if relief is None:
        subject = f"CommutePulse: {trip} is {pct} full, your current plan is fine"
        lines += ["", "Your current plan is fine. It is not crowded.", f"Take: {_service_text(service)}"]
    else:
        has_choice = bool(relief["calmer_options"] or relief["better_times"])
        subject = f"CommutePulse: {trip} is crowded ({pct} full)" + (", see calmer options" if has_choice else "")
        lines += ["", f"Crowded: {_service_text(service)}", relief["message"]]
        if relief["calmer_options"]:
            lines += ["", "Take one of these instead:"]
            lines += [f"  {n}. {_service_text(o['option'])}"
                      for n, o in enumerate(relief["calmer_options"][:MAX_OPTIONS_IN_EMAIL], 1)]
        if relief["better_times"]:
            lines += ["", "Or travel at a calmer time:"]
            lines += [f"  - {_service_text(t['option'])}" for t in relief["better_times"]]

    lines += ["", "Team WayFinders"]
    return subject, "\n".join(lines)


def _deliver(settings: Settings, to: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = settings.alert_email_from or settings.smtp_user
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=SMTP_TIMEOUT_S) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        # Google shows App Passwords in groups of four; the spaces are not part of the password.
        smtp.login(settings.smtp_user, settings.smtp_password.replace(" ", ""))
        smtp.send_message(msg)


def send_email(to: str, subject: str, body: str) -> dict:
    """Send the email, or return a preview when SMTP is not set up. Never raises."""
    outcome = {"delivered": False, "subject": subject, "message": body}
    if not EMAIL_RE.match(to):
        return {**outcome, "status": "failed", "detail": "That is not a valid email address."}
    settings = Settings()
    if not settings.email_configured:
        return {**outcome, "status": "preview", "detail": email_status()["note"]}
    try:
        _deliver(settings, to, subject, body)
    except smtplib.SMTPAuthenticationError:
        logger.warning("Email sign-in refused by %s", settings.smtp_host)
        return {**outcome, "status": "failed",
                "detail": "The mail server refused the sign-in. Check SMTP_USER and the App Password in .env."}
    except (smtplib.SMTPException, OSError, ValueError) as exc:
        logger.warning("Email send failed: %s", type(exc).__name__)
        return {**outcome, "status": "failed", "detail": "The email could not be sent. Check the internet connection and try again."}
    return {**outcome, "delivered": True, "status": "sent",
            "detail": f"It went to {to}. Check your inbox, and Spam the first time."}
