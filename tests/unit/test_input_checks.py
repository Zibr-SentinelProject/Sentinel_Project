"""Unit tests of the input checks: passwords, links, form limits, date limit and charset migration."""
from datetime import date
from unittest.mock import MagicMock

import pytest

import migrate_attachments
from app.models.incident import Incident
from app.models.user import Employee
from app.repositories.incident_repo import IncidentRepository
from app.services.comment_service import CommentService
from app.services.incident_service import IncidentService
from app.services.link_service import DEFAULT_TITLE, fetch_page_title
from app.services.user_service import UserService
from app.utils.security import hash_password, is_web_url, verify_password


@pytest.fixture
def user1():
    return Employee("User1", "user1@example.com", "x")


@pytest.mark.parametrize("password", [None, "", "a" * 73], ids=["missing", "empty", "too_long"])
def test_a_password_bcrypt_cannot_take_is_just_wrong(password):
    assert verify_password(password, hash_password("secret123")) is False


def test_a_stored_value_that_is_not_a_hash_never_matches():
    assert verify_password("analyst123", "analyst123") is False


@pytest.mark.parametrize("url, expected", [
    ("http://example.com", True),
    ("HTTPS://example.com/a?b=1", True),
    ("javascript:alert(1)", False),
    ("file:///etc/passwd", False),
    ("data:text/html,x", False),
    ("//example.com", False),
    ("http://[", False),
    ("https://:80", False),
    (None, False),
])
def test_only_web_links_are_accepted(url, expected):
    assert is_web_url(url) is expected


def test_the_server_never_reads_a_file_url(tmp_path):
    page = tmp_path / "page.html"
    page.write_text("<title>from disk</title>")

    assert fetch_page_title(page.as_uri()) == DEFAULT_TITLE


def test_an_old_unsafe_link_is_not_offered_as_a_link(user1):
    incident = Incident(user1.id, "t", "d", 1, source_url="javascript:alert(1)")

    assert incident.source_link is None


@pytest.mark.parametrize("title, description, url", [
    ("   ", "d", None),
    (None, "d", None),
    ("x" * 201, "d", None),
    ("t", "  ", None),
    ("t", "x" * 10001, None),
    ("t", "d", "javascript:alert(1)"),
    ("t", "d", "http://a/" + "x" * 500),
], ids=["blank_title", "no_title", "long_title", "blank_description", "long_description", "unsafe_link",
        "long_link"])
def test_a_new_incident_with_invalid_text_is_not_saved(user1, title, description, url):
    repo = MagicMock()

    with pytest.raises(ValueError):
        IncidentService(repo, MagicMock()).create_incident(user1, title, description, "1", url)

    repo.create.assert_not_called()


def test_a_too_long_comment_is_not_saved(user1):
    repo = MagicMock()

    with pytest.raises(ValueError):
        CommentService(repo, MagicMock()).add_comment(user1, user1.id, "x" * 10001)

    repo.create.assert_not_called()


@pytest.mark.parametrize("name, email", [
    ("  ", "a@example.com"),
    ("n" * 101, "a@example.com"),
    ("User1", "a" * 250 + "@example.com"),
], ids=["blank_name", "long_name", "long_email"])
def test_a_registration_that_does_not_fit_is_not_saved(name, email):
    repo = MagicMock()

    with pytest.raises(ValueError):
        UserService(repo).register(name, email, "secret123")

    repo.create.assert_not_called()


def test_the_last_possible_date_does_not_break_the_search():
    connection = MagicMock()

    IncidentRepository(connection).search(date_to=date.max)

    cursor = connection.cursor.return_value.__enter__.return_value
    assert "i.open_date <" not in cursor.execute.call_args.args[0]


def test_the_migration_converts_every_table_to_utf8mb4():
    cursor = MagicMock()

    migrate_attachments.convert_to_utf8mb4(cursor)

    queries = [call.args[0] for call in cursor.execute.call_args_list]
    assert len(queries) == len(migrate_attachments.TABLES)
    assert all("CONVERT TO CHARACTER SET utf8mb4" in query for query in queries)
