"""Synthetic demo test. Not real client code."""


def normalize_username(name):
    return name.strip().lower()


def test_normalize_username():
    assert normalize_username("  Alice ") == "alice"
