"""Passwords and session tokens."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.auth import (
    AuthError,
    Principal,
    authenticate,
    create_token,
    hash_password,
    read_token,
    register_user,
    verify_password,
)
from app.db.provision import create_company
from app.db.session import database_ready

needs_db = pytest.mark.skipif(
    not database_ready(), reason="no database reachable; see README to start one"
)


def test_password_roundtrip():
    stored = hash_password("correct horse battery")
    assert verify_password("correct horse battery", stored)
    assert not verify_password("Correct horse battery", stored)
    assert not verify_password("", stored)


def test_the_same_password_hashes_differently_every_time():
    """A per-password salt: two people with the same password are not obvious."""
    assert hash_password("same password") != hash_password("same password")


def test_the_stored_hash_does_not_contain_the_password():
    assert "hunter2hunter2" not in hash_password("hunter2hunter2")


def test_short_passwords_are_refused():
    with pytest.raises(ValueError):
        hash_password("short")


def test_a_corrupt_hash_fails_closed():
    assert not verify_password("anything", "not-a-real-hash")
    assert not verify_password("anything", "md5$aaa$bbb")


def _principal():
    import uuid

    return Principal(user_id=uuid.uuid4(), company_id=uuid.uuid4(), email="a@b.in", name="Ananya")


def test_token_roundtrip():
    p = _principal()
    back = read_token(create_token(p))
    assert back.user_id == p.user_id
    assert back.company_id == p.company_id


def test_an_expired_token_is_refused():
    token = create_token(_principal(), expires_in=timedelta(seconds=-1))
    with pytest.raises(AuthError):
        read_token(token)


def test_a_tampered_token_is_refused():
    token = create_token(_principal())
    head, payload, signature = token.split(".")
    with pytest.raises(AuthError):
        read_token(f"{head}.{payload}.{signature[:-3]}abc")


def test_a_token_signed_with_another_key_is_refused():
    import jwt

    forged = jwt.encode(
        {"sub": "x", "company_id": "y", "exp": 9999999999}, "attacker-key", algorithm="HS256"
    )
    with pytest.raises(AuthError):
        read_token(forged)


@needs_db
def test_register_then_sign_in():
    company_id = create_company("Shreeji Developers (auth)")
    register_user(
        company_id, name="Ananya Rao", email="Ananya@Shreeji.in", password="site-office-2026"
    )
    # Email is case-insensitive, as people type it.
    principal = authenticate("ananya@shreeji.in", "site-office-2026")
    assert principal.company_id == company_id
    assert principal.name == "Ananya Rao"


@needs_db
def test_wrong_password_and_unknown_email_look_identical():
    """Sign-in must not reveal which accounts exist."""
    company_id = create_company("Shreeji Developers (auth2)")
    register_user(company_id, name="Vikram", email="vikram@shreeji.in", password="site-office-2026")

    with pytest.raises(AuthError) as wrong_password:
        authenticate("vikram@shreeji.in", "not-the-password")
    with pytest.raises(AuthError) as unknown_email:
        authenticate("nobody@shreeji.in", "not-the-password")

    assert str(wrong_password.value) == str(unknown_email.value)


@needs_db
def test_the_token_carries_the_company_so_the_client_cannot_choose_it():
    company_id = create_company("Shreeji Developers (auth3)")
    register_user(company_id, name="Store", email="store@shreeji.in", password="site-office-2026")
    token = create_token(authenticate("store@shreeji.in", "site-office-2026"))
    assert read_token(token).company_id == company_id
