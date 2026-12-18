"""Invite links: the owner makes a link, and the person who opens it signs up with their own
user name and password (as a proofreader, or an admin if so chosen).

Only a hash of the link's secret is stored. A link works once, until it expires or is
revoked. These are the owner's own workers, not customers (CLAUDE.md: no customer accounts).
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from .users import ROLES

MAX_DAYS = 30


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def new_invite(role: str, created_by: str | None, days: int = 7, note: str = "", now: datetime | None = None) -> tuple[str, dict]:
    if role not in ROLES:
        raise ValueError("תפקיד לא מוכר")
    if not (1 <= days <= MAX_DAYS):
        raise ValueError(f"תוקף: 1 עד {MAX_DAYS} ימים")
    now = now or _now()
    token = secrets.token_urlsafe(24)
    inv = {"id": secrets.token_hex(4), "token_hash": _hash(token), "role": role, "note": note.strip()[:60],
           "created_by": created_by, "created_at": now.isoformat(timespec="seconds"),
           "expires_at": (now + timedelta(days=days)).isoformat(timespec="seconds"),
           "used_by": None, "used_at": None, "revoked": False}
    return token, inv


def state(inv: dict, now: datetime | None = None) -> str:
    """open, used, revoked or expired."""
    if inv.get("revoked"):
        return "revoked"
    if inv.get("used_by"):
        return "used"
    if datetime.fromisoformat(inv["expires_at"]) <= (now or _now()):
        return "expired"
    return "open"


def find(invites: list[dict], token: str) -> dict | None:
    if not isinstance(token, str) or not (20 <= len(token) <= 100):
        return None
    h = _hash(token)
    return next((i for i in invites if secrets.compare_digest(i["token_hash"], h)), None)


def public(inv: dict, now: datetime | None = None) -> dict:
    return {**{k: v for k, v in inv.items() if k != "token_hash"}, "state": state(inv, now)}
