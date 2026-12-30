from datetime import datetime, timezone
import hashlib
import logging
from urllib.parse import quote
import requests
from app.core.config import BASE_DIR, get_settings
from app.models.entities import NotificationPreference
from intelligence.config import settings as cp_settings

logger = logging.getLogger("commutepulse.notifications")


class WhatsAppNotifier:
    """
    Modular WhatsApp Business Platform (Cloud API) / Twilio notifier.
    Enforces:
      - Stored opt-in consent check (never sends without consent)
      - Daily per-user limit (ALERT_MAX_PER_DAY = 3)
      - Minimum occupancy change margin (ALERT_MIN_DELTA = 0.10)
      - Approved template structure
      - Never fakes successful delivery when credentials are absent.
    """

    @staticmethod
    def status() -> dict:
        settings = get_settings()
        if settings.whatsapp_configured:
            return {
                "configured": True,
                "status": f"Configured ({settings.whatsapp_provider})",
                "note": "WhatsApp adapter credentials loaded from environment variables.",
            }
        return {
            "configured": False,
            "status": "Not Configured",
            "note": (
                "WhatsApp Cloud API / Twilio credentials are not set in .env. "
                "Opt-in consent, daily limits, and approved templates are enforced; external delivery is NOT faked."
            ),
        }

    @staticmethod
    def hash_phone(phone: str) -> str:
        return hashlib.sha256(phone.strip().encode("utf-8")).hexdigest()

    @staticmethod
    def can_send_alert(
        prefs: NotificationPreference,
        occupancy_delta: float,
        inside_lock_window: bool = False,
        severe_event: bool = False,
    ) -> tuple[bool, str]:
        if not prefs.whatsapp_opt_in or prefs.whatsapp_consent_ts is None:
            return False, "Blocked: User has not granted stored WhatsApp opt-in consent."

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        sent_today = prefs.alerts_sent_today if prefs.last_alert_date == today else 0
        if sent_today >= cp_settings.ALERT_MAX_PER_DAY:
            return False, f"Blocked: Daily limit reached ({sent_today}/{cp_settings.ALERT_MAX_PER_DAY})."

        if abs(occupancy_delta) < cp_settings.ALERT_MIN_DELTA:
            return False, f"Skipped: Occupancy delta {occupancy_delta:.2f} < ALERT_MIN_DELTA ({cp_settings.ALERT_MIN_DELTA:.2f})."

        if inside_lock_window and not severe_event:
            return False, "Skipped: Inside 10-min pre-departure lock window (non-severe)."

        return True, "Eligible for approved template dispatch."

    @staticmethod
    def build_template_payload(trip_label: str, level: str, alternative: str) -> dict:
        return {
            "template_name": "commutepulse_crowd_alert_v1",
            "language": "en",
            "rendered_preview": f"Your {trip_label} is predicted {level} full. Better option: {alternative}.",
        }

    @staticmethod
    def _normalize_phone(phone: str | None) -> str:
        raw = "".join(ch for ch in (phone or "") if ch.isdigit() or ch == "+")
        if not raw:
            return "+919840000000"
        if not raw.startswith("+"):
            raw = "+91" + raw.lstrip("0")
        return raw

    @staticmethod
    def build_wa_me_url(phone: str | None, preview_text: str) -> str:
        digits = WhatsAppNotifier._normalize_phone(phone).lstrip("+")
        return f"https://wa.me/{digits}?text={quote('[CommutePulse Alert] ' + preview_text)}"

    @staticmethod
    def persist_env_config(
        provider: str,
        meta_access_token: str = "",
        meta_phone_number_id: str = "",
        twilio_account_sid: str = "",
        twilio_auth_token: str = "",
        twilio_whatsapp_from: str = "",
        whatsapp_verify_token: str = "commutepulse-verify-token",
    ) -> None:
        """Persists WhatsApp provider keys cleanly into project .env without altering app code."""
        env_path = BASE_DIR / ".env"
        example_path = BASE_DIR / ".env.example"
        if env_path.exists():
            lines = env_path.read_text(encoding="utf-8").splitlines()
        elif example_path.exists():
            lines = example_path.read_text(encoding="utf-8").splitlines()
        else:
            lines = []

        updates = {
            "WHATSAPP_PROVIDER": provider,
            "WHATSAPP_CLOUD_ACCESS_TOKEN": meta_access_token.strip(),
            "WHATSAPP_CLOUD_PHONE_NUMBER_ID": meta_phone_number_id.strip(),
            "TWILIO_ACCOUNT_SID": twilio_account_sid.strip(),
            "TWILIO_AUTH_TOKEN": twilio_auth_token.strip(),
            "TWILIO_WHATSAPP_FROM": twilio_whatsapp_from.strip(),
            "WHATSAPP_VERIFY_TOKEN": whatsapp_verify_token.strip() or "commutepulse-verify-token",
        }
        seen = set()
        new_lines = []
        for line in lines:
            stripped = line.strip()
            if "=" in stripped and not stripped.startswith("#"):
                key = stripped.split("=", 1)[0].strip()
                if key in updates:
                    new_lines.append(f"{key}={updates[key]}")
                    seen.add(key)
                    continue
            new_lines.append(line)
        for key, val in updates.items():
            if key not in seen:
                new_lines.append(f"{key}={val}")

        env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        get_settings.cache_clear()

    @staticmethod
    def send_verification_code(phone_number: str, otp: str) -> dict:
        settings = get_settings()
        to_num = WhatsAppNotifier._normalize_phone(phone_number)
        if not settings.whatsapp_configured:
            return {
                "delivered": False,
                "configured": False,
                "status": "Not Configured",
                "detail": "WhatsApp provider credentials are missing.",
                "provider_message_id": None,
            }
        if settings.whatsapp_provider == "meta":
            try:
                url = f"https://graph.facebook.com/v20.0/{settings.whatsapp_cloud_phone_number_id}/messages"
                r = requests.post(
                    url,
                    headers={"Authorization": f"Bearer {settings.whatsapp_cloud_access_token}", "Content-Type": "application/json"},
                    json={
                        "messaging_product": "whatsapp",
                        "to": to_num.lstrip("+"),
                        "type": "text",
                        "text": {"preview_url": False, "body": f"Your CommutePulse verification code is {otp}. It expires in 10 minutes."},
                    },
                    timeout=8.0,
                )
                if not r.ok:
                    return {"delivered": False, "configured": True, "status": f"Meta API Error ({r.status_code})",
                            "detail": r.text[:260], "provider_message_id": None}
                data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
                message_id = (data.get("messages") or [{}])[0].get("id")
                return {"delivered": True, "configured": True, "status": "Sent (meta)", "detail": "Verification code submitted.",
                        "provider_message_id": message_id}
            except Exception as exc:
                return {"delivered": False, "configured": True, "status": "Meta API Request Failed",
                        "detail": str(exc), "provider_message_id": None}
        if settings.whatsapp_provider == "twilio":
            try:
                url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_account_sid}/Messages.json"
                r = requests.post(
                    url,
                    auth=(settings.twilio_account_sid, settings.twilio_auth_token),
                    data={
                        "From": settings.twilio_whatsapp_from if settings.twilio_whatsapp_from.startswith("whatsapp:")
                        else f"whatsapp:{settings.twilio_whatsapp_from}",
                        "To": f"whatsapp:{to_num}",
                        "Body": f"Your CommutePulse verification code is {otp}. It expires in 10 minutes.",
                    },
                    timeout=8.0,
                )
                if not r.ok:
                    return {"delivered": False, "configured": True, "status": f"Twilio API Error ({r.status_code})",
                            "detail": r.text[:260], "provider_message_id": None}
                data = r.json() if "json" in r.headers.get("content-type", "") else {}
                return {"delivered": True, "configured": True, "status": "Sent (twilio)", "detail": "Verification code submitted.",
                        "provider_message_id": data.get("sid")}
            except Exception as exc:
                return {"delivered": False, "configured": True, "status": "Twilio API Request Failed",
                        "detail": str(exc), "provider_message_id": None}
        return {"delivered": False, "configured": False, "status": "Not Configured",
                "detail": "No supported WhatsApp provider is configured.", "provider_message_id": None}

    @staticmethod
    def send_pre_trip_nudge(
        prefs: NotificationPreference,
        trip_label: str,
        level: str,
        alternative: str,
        occupancy_delta: float = 0.20,
        inside_lock_window: bool = False,
        severe_event: bool = False,
        phone_number: str | None = None,
        override_creds: dict | None = None,
        use_template: bool = False,
        template_name: str = "hello_world",
    ) -> dict:
        ok, reason = WhatsAppNotifier.can_send_alert(prefs, occupancy_delta, inside_lock_window, severe_event)
        tpl = WhatsAppNotifier.build_template_payload(trip_label, level, alternative)
        wa_me_url = WhatsAppNotifier.build_wa_me_url(phone_number, tpl["rendered_preview"])
        if not ok:
            return {
                "delivered": False,
                "status": "Policy Blocked",
                "detail": reason,
                "template": tpl,
                "configured": get_settings().whatsapp_configured,
                "wa_me_url": wa_me_url,
                "provider_message_id": None,
            }

        settings = get_settings()
        oc = override_creds or {}
        provider = oc.get("provider") if oc.get("provider") in ("meta", "twilio") else settings.whatsapp_provider

        meta_token = (oc.get("meta_access_token") or settings.whatsapp_cloud_access_token or "").strip()
        meta_phone_id = (oc.get("meta_phone_number_id") or settings.whatsapp_cloud_phone_number_id or "").strip()
        tw_sid = (oc.get("twilio_account_sid") or settings.twilio_account_sid or "").strip()
        tw_tok = (oc.get("twilio_auth_token") or settings.twilio_auth_token or "").strip()
        tw_from = (oc.get("twilio_whatsapp_from") or settings.twilio_whatsapp_from or "").strip()

        if provider == "auto":
            provider = "meta" if (meta_token and meta_phone_id) else "twilio" if (tw_sid and tw_tok and tw_from) else "none"

        has_meta = provider == "meta" and bool(meta_token and meta_phone_id)
        has_twilio = provider == "twilio" and bool(tw_sid and tw_tok and tw_from)

        if not (has_meta or has_twilio):
            return {
                "delivered": False,
                "configured": False,
                "status": "Simulated Preview (Credentials Not Set)",
                "detail": (
                    "Opt-in, daily cap (<=3/day), delta (>=10%), and lock-window checks PASSED. "
                    "External WhatsApp Cloud API / Twilio keys are unset — use 'Open in WhatsApp (wa.me)' below or save Meta/Twilio keys."
                ),
                "template": tpl,
                "wa_me_url": wa_me_url,
                "provider_message_id": None,
            }

        to_num = WhatsAppNotifier._normalize_phone(phone_number)
        provider_msg_id = None

        # Real WhatsApp dispatch via Meta Cloud API or Twilio
        if has_meta:
            try:
                url = f"https://graph.facebook.com/v20.0/{meta_phone_id}/messages"
                headers = {"Authorization": f"Bearer {meta_token}", "Content-Type": "application/json"}
                if use_template:
                    payload = {
                        "messaging_product": "whatsapp",
                        "to": to_num.lstrip("+"),
                        "type": "template",
                        "template": {"name": template_name or "hello_world", "language": {"code": "en_US"}},
                    }
                else:
                    payload = {
                        "messaging_product": "whatsapp",
                        "to": to_num.lstrip("+"),
                        "type": "text",
                        "text": {"preview_url": False, "body": f"[CommutePulse Alert] {tpl['rendered_preview']}"},
                    }
                r = requests.post(url, headers=headers, json=payload, timeout=8.0)
                if not r.ok and not use_template and ("131047" in r.text or "131026" in r.text):
                    # First-contact outside 24h session window -> retry using approved template
                    payload = {
                        "messaging_product": "whatsapp",
                        "to": to_num.lstrip("+"),
                        "type": "template",
                        "template": {"name": template_name or "hello_world", "language": {"code": "en_US"}},
                    }
                    r = requests.post(url, headers=headers, json=payload, timeout=8.0)

                if not r.ok:
                    return {
                        "delivered": False,
                        "configured": True,
                        "status": f"Meta API Error ({r.status_code})",
                        "detail": r.text[:260],
                        "template": tpl,
                        "wa_me_url": wa_me_url,
                        "provider_message_id": None,
                    }
                resp_json = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
                msgs = resp_json.get("messages") or []
                if msgs and isinstance(msgs[0], dict):
                    provider_msg_id = msgs[0].get("id")
            except Exception as exc:
                return {
                    "delivered": False,
                    "configured": True,
                    "status": "Meta API Request Failed",
                    "detail": str(exc),
                    "template": tpl,
                    "wa_me_url": wa_me_url,
                    "provider_message_id": None,
                }
        elif has_twilio:
            try:
                url = f"https://api.twilio.com/2010-04-01/Accounts/{tw_sid}/Messages.json"
                r = requests.post(
                    url,
                    auth=(tw_sid, tw_tok),
                    data={
                        "From": tw_from if tw_from.startswith("whatsapp:") else f"whatsapp:{tw_from}",
                        "To": f"whatsapp:{to_num}",
                        "Body": f"[CommutePulse Alert] {tpl['rendered_preview']}",
                    },
                    timeout=8.0,
                )
                if not r.ok:
                    return {
                        "delivered": False,
                        "configured": True,
                        "status": f"Twilio API Error ({r.status_code})",
                        "detail": r.text[:260],
                        "template": tpl,
                        "wa_me_url": wa_me_url,
                        "provider_message_id": None,
                    }
                resp_json = r.json() if "json" in r.headers.get("content-type", "") else {}
                provider_msg_id = resp_json.get("sid")
            except Exception as exc:
                return {
                    "delivered": False,
                    "configured": True,
                    "status": "Twilio API Request Failed",
                    "detail": str(exc),
                    "template": tpl,
                    "wa_me_url": wa_me_url,
                    "provider_message_id": None,
                }

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if prefs.last_alert_date != today:
            prefs.alerts_sent_today = 0
            prefs.last_alert_date = today
        prefs.alerts_sent_today += 1
        return {
            "delivered": True,
            "configured": True,
            "status": f"Sent ({provider})",
            "detail": (
                f"Real WhatsApp message dispatched via {provider} "
                f"({prefs.alerts_sent_today}/{cp_settings.ALERT_MAX_PER_DAY} today)"
                + (f" · ID: {provider_msg_id}" if provider_msg_id else "")
            ),
            "template": tpl,
            "wa_me_url": wa_me_url,
            "provider_message_id": provider_msg_id,
        }
