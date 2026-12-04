"""There are no default accounts: users with a role are created by hand on the server (create_user.py)."""
from pathlib import Path

import pytest

import create_user
from app.models.user import Admin, Analyst
from app.utils.security import verify_password

PASSWORD = "a-long-password"


def answer(monkeypatch, typed, passwords):
    """Simulates what the person types in the terminal."""
    typed, passwords = iter(typed), iter(passwords)
    monkeypatch.setattr("builtins.input", lambda question: next(typed))
    monkeypatch.setattr(create_user, "getpass", lambda question: next(passwords))


def test_the_database_script_creates_no_users():
    sql = (Path(__file__).resolve().parents[2] / "init.sql").read_text(encoding="utf-8")

    assert "INTO user" not in sql


def test_it_creates_an_admin_with_a_hashed_password(monkeypatch, users):
    answer(monkeypatch, ["boss@example.com", "Boss", "admin"], [PASSWORD, PASSWORD])

    create_user.run(users)

    boss = users.get_by_email("boss@example.com")
    assert isinstance(boss, Admin)
    assert boss.password != PASSWORD
    assert verify_password(PASSWORD, boss.password)


@pytest.mark.parametrize("typed, passwords", [
    (["no-email"], []),
    (["x@example.com", "X", "ROOT"], [PASSWORD, PASSWORD]),
    (["x@example.com", "X", "ADMIN"], [PASSWORD, "something-else"]),
    (["x@example.com", "X", "ADMIN"], ["short", "short"]),
], ids=["not_an_email", "unknown_role", "passwords_differ", "short_password"])
def test_a_wrong_answer_creates_nothing(monkeypatch, users, typed, passwords):
    before = len(users.get_all())
    answer(monkeypatch, typed, passwords)

    with pytest.raises(ValueError):
        create_user.run(users)

    assert len(users.get_all()) == before


@pytest.mark.parametrize("confirmation, changed", [("y", True), ("", False)])
def test_an_existing_account_gets_a_new_password_only_if_confirmed(monkeypatch, users, confirmation, changed):
    users.update = lambda user_id, user: user
    answer(monkeypatch, ["marta@example.com", confirmation], [PASSWORD, PASSWORD])

    create_user.run(users)

    marta = users.get_by_email("marta@example.com")
    assert isinstance(marta, Analyst)
    assert verify_password(PASSWORD, marta.password) is changed
