from datetime import datetime, timedelta, timezone

import pytest

from maatik_engine import invites


def test_link_works_once_and_only_by_its_secret():
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    token, inv = invites.new_invite("editor", "owner", days=7, now=now)
    assert token not in str(inv) and "token_hash" not in invites.public(inv, now)
    assert invites.find([inv], token) is inv
    assert invites.find([inv], token + "x") is None and invites.find([inv], "") is None
    assert invites.state(inv, now) == "open"
    inv["used_by"] = "yosef"
    assert invites.state(inv, now) == "used"


def test_expiry_revoke_and_bad_requests():
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    _, inv = invites.new_invite("admin", "owner", days=1, now=now)
    assert invites.state(inv, now + timedelta(days=2)) == "expired"
    inv["revoked"] = True
    assert invites.state(inv, now) == "revoked"
    with pytest.raises(ValueError):
        invites.new_invite("owner", "owner")
    with pytest.raises(ValueError):
        invites.new_invite("editor", "owner", days=90)
