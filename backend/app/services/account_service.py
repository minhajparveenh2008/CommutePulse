"""Finds a commuter's account from the mobile number or email they type, and checks their password.

Only hashes are stored: a plain hash of the contact so it can be looked up, and a salted scrypt hash of the password.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import CommuterProfile
from intelligence.config import settings as cfg

_SCRYPT = {"n": 2**14, "r": 8, "p": 1}   # about 16 MB and 50 ms a try, which slows down guessing
_wrong_tries: dict[str, list[float]] = {}   # user_uid -> times of recent wrong passwords; cleared by a restart


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${hashlib.scrypt(password.encode('utf-8'), salt=salt, **_SCRYPT).hex()}"


def password_matches(password: str, stored: str) -> bool:
    salt, expected = stored.split("$", 1)
    actual = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt), **_SCRYPT).hex()
    return hmac.compare_digest(actual, expected)


def login_paused(user_uid: str) -> bool:
    """True while an account has had too many wrong passwords in the last few minutes."""
    since = time.monotonic() - cfg.LOGIN_PAUSE_MINUTES * 60
    recent = [at for at in _wrong_tries.get(user_uid, []) if at > since]
    if recent:
        _wrong_tries[user_uid] = recent
    else:
        _wrong_tries.pop(user_uid, None)
    return len(recent) >= cfg.LOGIN_MAX_TRIES


def note_wrong_password(user_uid: str) -> None:
    _wrong_tries.setdefault(user_uid, []).append(time.monotonic())


def forget_wrong_passwords(user_uid: str) -> None:
    _wrong_tries.pop(user_uid, None)


def plain_phone(phone: str) -> str:
    """One spelling for "98400 12345", "098400-12345" and "+91 9840012345"."""
    digits = re.sub(r"\D", "", phone)
    return f"+91{digits[-10:]}" if len(digits) == 10 or (len(digits) in (11, 12) and digits.startswith(("0", "91"))) else f"+{digits}"


def phone_hash(phone: str) -> str:
    return _hash(plain_phone(phone))


def email_hash(email: str) -> str:
    return _hash(email.strip().lower())


def masked_email(email: str) -> str:
    local, domain = email.strip().split("@", 1)
    return f"{local[:2]}•••@{domain}"


def reconnect_old_account(db: Session, full_name: str, email: str) -> CommuterProfile | None:
    """An account made before email hashes were kept: same name and same masked email. It gets its hash now."""
    old = db.scalar(select(CommuterProfile).where(
        CommuterProfile.email_hash.is_(None), CommuterProfile.phone_hash.is_(None),
        CommuterProfile.email_masked == masked_email(email), CommuterProfile.full_name == full_name))
    if old:
        old.email_hash = email_hash(email)
    return old


def find_account(db: Session, phone: str | None, email: str | None) -> CommuterProfile | None:
    if phone:
        plain = plain_phone(phone)
        # Accounts made before numbers were tidied up hold the hash of the number exactly as it was typed.
        spellings = {phone.strip(), plain, plain[3:], f"{plain[3:8]} {plain[8:]}", f"{plain[:3]} {plain[3:]}", f"{plain[:3]} {plain[3:8]} {plain[8:]}"}
        found = db.scalar(select(CommuterProfile).where(CommuterProfile.phone_hash.in_([_hash(s) for s in spellings])))
        if found:
            return found
    if email:
        return db.scalar(select(CommuterProfile).where(CommuterProfile.email_hash == email_hash(email)))
    return None
