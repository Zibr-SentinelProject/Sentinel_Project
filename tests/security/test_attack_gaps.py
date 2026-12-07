"""Attacks of Phase 3 that had no automated test yet. No database: fake repositories or a recording connection."""
import html
import shutil
from io import BytesIO

import pymysql
import pytest

from app.models.attachment import Attachment
from app.services import factory

USER1 = "user1@example.com"
USER2 = "user2@example.com"
SQL = "' OR 1=1 --"
XSS = '"><script>alert(1)</script>'
# Apostrophe, quotes, accents and emoji.
TEXT = "O'Brien \"quoted\" áéíñü 😀"
PNG = b"\x89PNG\r\n\x1a\n"


def create_incident(client, incidents, title="t", description="d", **extra):
    client.post("/incidents/new", content_type="multipart/form-data",
                data={"title": title, "description": description, "severity": "1", **extra})
    return incidents.incidents[-1]


# R1: search

def test_payloads_in_the_text_and_the_order_at_once_keep_the_owner_filter(logged_sql_client, database):
    logged_sql_client.get("/incidents", query_string={
        "q": SQL, "severity": "1", "state": "1", "date_from": "2026-01-01", "date_to": "2026-12-31",
        "sort": SQL, "dir": SQL})

    query, params = [call for call in database.calls if "FROM incident i" in call[0]][0]
    assert "OR 1=1" not in query
    assert "WHERE i.user_id = %s AND (i.title LIKE %s" in query
    assert "ORDER BY i.open_date DESC" in query
    assert database.user_id in params


def test_payloads_in_every_search_parameter_at_once_run_no_search(logged_sql_client, database):
    names = ("q", "severity", "state", "date_from", "date_to", "sort", "dir")

    response = logged_sql_client.get("/incidents", query_string={name: SQL for name in names})

    assert response.status_code == 200
    assert "OR 1=1" not in database.sql_text()
    assert [call for call in database.calls if "FROM incident i" in call[0]] == []


@pytest.mark.parametrize("field", ["date_from", "date_to"])
def test_a_date_with_html_is_not_reflected_as_html(client, login, field):
    login(USER1)

    page = client.get("/incidents", query_string={field: XSS}).text

    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


def test_a_delay_payload_travels_as_a_parameter(logged_sql_client, database):
    logged_sql_client.get("/incidents", query_string={"q": "' OR SLEEP(5) -- "})

    assert "SLEEP" not in database.sql_text()
    assert "%' OR SLEEP(5) -- %" in database.all_parameters()


# R2: forms

@pytest.mark.parametrize("payload", ["user1@example.com' -- ", "' OR 1=1 LIMIT 1 -- "],
                         ids=["real_email_and_comment", "always_true"])
def test_a_bypass_aimed_at_a_real_account_does_not_log_in(sql_client, database, payload):
    response = sql_client.post("/login", data={"email": payload, "password": "whatever1"})

    assert response.status_code == 401
    query, params = database.calls[0]
    assert payload not in query
    assert params == (payload,)


@pytest.mark.parametrize("repository, method, request_kind", [
    ("comments", "create", "comment"),
    ("users", "create", "register"),
    ("incidents", "get_by_id", "detail"),
    ("incidents", "get_attachment", "download"),
])
def test_a_database_error_on_any_page_shows_a_generic_page(
        client, login, users, incidents, monkeypatch, repository, method, request_kind):
    login(USER1)
    incident = create_incident(client, incidents)

    def broken(*arguments):
        raise pymysql.err.ProgrammingError(1146, "Table 'sentinel.secret' doesn't exist")

    repositories = {"users": users, "incidents": incidents, "comments": factory.CommentRepository(None)}
    monkeypatch.setattr(repositories[repository], method, broken)
    if request_kind == "comment":
        response = client.post(f"/incidents/{incident.id}/comments", data={"content": "hello"})
    elif request_kind == "register":
        response = client.post("/register", data={"name": "n", "email": "n@example.com", "password": "secret123"})
    elif request_kind == "download":
        response = client.get(f"/attachments/{incident.id}")
    else:
        response = client.get(f"/incidents/{incident.id}")

    assert response.status_code == 500
    assert "Something went wrong" in response.text
    for secret in ("1146", "sentinel.secret", "Traceback"):
        assert secret not in response.text


def test_a_source_link_with_sql_travels_as_a_parameter(logged_sql_client, database, monkeypatch):
    monkeypatch.setattr("app.services.incident_service.fetch_page_title", lambda url: "title")
    link = "http://example.com/' OR 1=1 --"

    logged_sql_client.post("/incidents/new", data={"title": "t", "description": "d", "severity": "1",
                                                   "source_url": link})

    assert link not in database.sql_text()
    assert link in database.all_parameters()


def test_quotes_accents_and_emoji_survive_every_form(client, users, incidents):
    account = {"name": TEXT, "email": "o'brien@example.com", "password": "O'Brien \"pass\" ñ😀"}
    # The fake repository has no update: the service already changed the object kept in memory.
    users.update = lambda user_id, user: user

    client.post("/register", data=account)
    client.post("/logout")
    logged = client.post("/login", data={"email": account["email"], "password": account["password"]})
    incident = create_incident(client, incidents, title=TEXT, description=TEXT,
                               files=(BytesIO(b"hola"), "O'Brien áéíñü 😀.txt"))
    client.post(f"/incidents/{incident.id}/comments", data={"content": TEXT})
    created = (incident.title, incident.description)
    client.post(f"/incidents/{incident.id}/edit",
                data={"title": TEXT + " 2", "description": TEXT + " 2", "severity": "2"})
    changed = client.post("/password", data={"current_password": account["password"],
                                             "new_password": "Nueva 'clave' ñ😀"})
    page = html.unescape(client.get(f"/incidents/{incident.id}").text)
    searches = []
    for term in ("O'Brien", "😀", "áéíñü"):
        searches.append(html.unescape(client.get("/incidents", query_string={"q": term}).text))

    assert logged.status_code == 302
    assert users.get_by_email(account["email"]).name == TEXT
    assert created == (TEXT, TEXT)
    assert (incident.title, incident.description) == (TEXT + " 2", TEXT + " 2")
    assert incident.attachments[0].filename == "O'Brien áéíñü 😀.txt"
    assert "Password updated" in changed.text
    for expected in (TEXT + " 2", "O'Brien áéíñü 😀.txt"):
        assert expected in page
    for found in searches:
        assert TEXT + " 2" in found


# R3: attachments

@pytest.mark.parametrize("filename, content", [
    ("shell.php", b"<?php system($_GET['c']); ?>"),
    ("run.sh", b"#!/bin/sh\nid\n"),
    ("code.js", b"alert(1)"),
    ("tool.exe", b"MZ\x90\x00"),
    ("photo.png.php", PNG),
    ("shell.php.png", b"<?php system($_GET['c']); ?>"),
    ("page.html.png", b"<html><script>alert(1)</script></html>"),
    ("drawing.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"),
    ("drawing.png", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"),
], ids=["php", "sh", "js", "exe", "double_php", "php_as_png", "html_as_png", "svg", "svg_as_png"])
def test_a_disguised_file_creates_nothing_and_writes_nothing(client, login, incidents, filename, content):
    login(USER1)

    response = client.post("/incidents/new", content_type="multipart/form-data",
                           data={"title": "t", "description": "d", "severity": "1",
                                 "files": (BytesIO(content), filename)})

    assert response.status_code == 400
    assert incidents.incidents == []
    assert not list(Attachment.folder().glob("*"))


@pytest.mark.parametrize("filename, content", [
    ("page.txt", b"<html><script>alert(1)</script></html>"),
    ("polyglot.png", PNG + b"<script>alert(1)</script>"),
], ids=["html_in_txt", "script_after_png_signature"])
def test_an_accepted_file_with_active_content_is_only_downloaded(client, login, incidents, filename, content):
    """These two are accepted: only the name, the first bytes or the UTF-8 text are checked."""
    login(USER1)
    attachment = create_incident(client, incidents, files=(BytesIO(content), filename)).attachments[0]

    response = client.get(f"/attachments/{attachment.id}")

    assert response.headers["Content-Disposition"].startswith("attachment")
    assert response.headers["Content-Type"] == "application/octet-stream"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_five_files_of_the_maximum_size_are_accepted(client, login, incidents):
    login(USER1)
    files = [(BytesIO(b"a" * Attachment.MAX_FILE_SIZE), f"f{number}.txt") for number in range(5)]

    incident = create_incident(client, incidents, files=files)

    assert len(incident.attachments) == 5


def test_a_file_name_as_long_as_the_column_is_accepted(client, login, incidents):
    login(USER1)
    name = "a" * (Attachment.MAX_FILENAME_LENGTH - 4) + ".txt"

    incident = create_incident(client, incidents, files=(BytesIO(b"x"), name))

    assert incident.attachments[0].filename == name


@pytest.mark.parametrize("address", ["/attachments/../../etc/passwd", "/attachments/{file_id}/../../secret.txt"],
                         ids=["two_levels", "after_a_real_id"])
def test_a_longer_path_in_the_download_address_reads_nothing(client, login, incidents, address):
    login(USER1)
    attachment = create_incident(client, incidents, files=(BytesIO(b"x"), "a.txt")).attachments[0]
    (Attachment.folder().parent / "secret.txt").write_bytes(b"TOP-SECRET-CONTENT")

    response = client.get(address.format(file_id=attachment.id))

    assert response.status_code in (308, 404)
    assert b"TOP-SECRET-CONTENT" not in response.data


def test_an_absolute_stored_name_cannot_be_downloaded(client, login, incidents):
    login(USER1)
    attachment = create_incident(client, incidents, files=(BytesIO(b"x"), "a.txt")).attachments[0]
    secret = Attachment.folder().parent / "secret.txt"
    secret.write_bytes(b"TOP-SECRET-CONTENT")
    # As a row of the database changed by hand.
    attachment.stored_name = str(secret)

    response = client.get(f"/attachments/{attachment.id}")

    assert response.status_code == 404
    assert b"TOP-SECRET-CONTENT" not in response.data


# R4: the output of `file`

@pytest.mark.skipif(shutil.which("file") is None, reason="the file program is not installed")
def test_script_text_that_the_real_file_program_copies_is_shown_as_text(client, login, incidents):
    # A JPEG comment is printed by `file` as part of its description.
    comment = b"<script>alert(1)</script>"
    jpeg = (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
            b"\xff\xfe" + (len(comment) + 2).to_bytes(2, "big") + comment + b"\xff\xd9")
    login(USER1)
    incident = create_incident(client, incidents, files=(BytesIO(jpeg), "photo.jpg"))

    page = client.get(f"/incidents/{incident.id}").text

    assert "<script>" in incident.attachments[0].file_info
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


# Authorization: a third user (neither the creator nor an analyst)

@pytest.mark.parametrize("method, path, expected", [
    ("get", "/incidents", 200),
    ("get", "/incidents?q=secret", 200),
    ("get", "/incidents?q=%27+OR+1%3D1+--", 200),
    ("get", "/incidents/{id}", 404),
    ("get", "/incidents/{id}/edit", 404),
    ("post", "/incidents/{id}/edit", 404),
    ("get", "/attachments/{file_id}", 404),
], ids=["list", "search", "search_with_sql", "detail", "edit_page", "edit_send", "download"])
def test_a_third_user_gets_nothing_of_the_incident(client, login, incidents, method, path, expected):
    login(USER1)
    incident = create_incident(client, incidents, title="secret title", files=(BytesIO(b"secret"), "secret.txt"))
    client.post("/logout")
    login(USER2)
    url = path.format(id=incident.id, file_id=incident.attachments[0].id)
    data = None
    if method == "post":
        data = {"title": "hack", "description": "hack", "severity": "1"}

    response = getattr(client, method)(url, data=data)

    assert response.status_code == expected
    assert "secret title" not in response.text
    assert incident.title == "secret title"
