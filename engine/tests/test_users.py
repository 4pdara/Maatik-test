

def test_reserved_usernames_are_refused():
    # "local" is the site's no-login name; as a real account it passed the admin-only checks.
    from maatik_engine.users import validate_new
    assert validate_new("local", "x", "a-long-password", "editor")
    assert validate_new("moti2", "x", "a-long-password", "editor") is None
