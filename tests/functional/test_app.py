"""Functional tests: the main flows of the app, from the browser's point of view."""
from io import BytesIO

import pymysql

USER1 = "user1@example.com"
USER2 = "user2@example.com"
MARTA = "marta@example.com"

# Starts with the PDF signature, so it passes the check of the content.
PDF = b"%PDF-1.4 datos"


def create_incident(client, incidents, title="Phishing", severity="3", **extra):
    """Creates a ticket through the form and returns it."""
    data = {"title": title, "description": "Correo sospechoso", "severity": severity, **extra}
    client.post("/incidents/new", data=data, content_type="multipart/form-data")
    return incidents.incidents[-1]


def test_login_with_a_wrong_password_shows_an_error(client):
    response = client.post("/login", data={"email": USER1, "password": "mal"})

    assert response.status_code == 401
    assert "Invalid email or password" in response.text


def test_a_database_error_in_the_login_shows_a_generic_page_and_only_logs_the_detail(
        client, users, monkeypatch, caplog):
    def broken(email):
        raise pymysql.err.OperationalError(1045, "Access denied for user 'sentinel'@'10.0.0.5' SELECT secret")
    monkeypatch.setattr(users, "get_by_email", broken)

    response = client.post("/login", data={"email": USER1, "password": "whatever1"})

    assert response.status_code == 500
    assert "Something went wrong" in response.text
    # Nothing of the SQL error reaches the user...
    for secret in ("Access denied", "10.0.0.5", "SELECT secret", "Traceback", "1045"):
        assert secret not in response.text
    # ...and it is in the log.
    assert "Access denied for user" in caplog.text


def test_the_list_needs_a_login(client):
    response = client.get("/incidents")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_create_a_ticket_and_see_it_in_the_list_and_the_detail(client, login, incidents):
    login(USER1)

    incident = create_incident(client, incidents, source_url="http://ejemplo.com")

    assert "Phishing" in client.get("/incidents").text
    detail = client.get(f"/incidents/{incident.id}").text
    assert "Correo sospechoso" in detail
    assert "Titulo de la pagina" in detail


def test_a_comment_appears_in_the_detail(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents)

    client.post(f"/incidents/{incident.id}/comments", data={"content": "Gracias por avisar"})

    assert "Gracias por avisar" in client.get(f"/incidents/{incident.id}").text


def test_a_comment_with_html_is_shown_as_text_and_never_runs(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents)
    payload = '<script>alert(1)</script><img src=x onerror=alert(2)>'

    client.post(f"/incidents/{incident.id}/comments", data={"content": payload})
    page = client.get(f"/incidents/{incident.id}").text

    # The raw tags are not in the page; their escaped version is.
    assert "<script>alert(1)</script>" not in page
    assert "<img src=x" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_a_comment_keeps_accents_and_emoji(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents)

    client.post(f"/incidents/{incident.id}/comments", data={"content": "Revisión urgente ñandú 🚨"})

    assert "Revisión urgente ñandú 🚨" in client.get(f"/incidents/{incident.id}").text


def test_search_filters_the_list_by_title(client, login, incidents):
    login(USER1)
    create_incident(client, incidents, title="Phishing")
    create_incident(client, incidents, title="Ransomware")

    page = client.get("/incidents?q=phish").text

    assert "Phishing" in page
    assert "Ransomware" not in page


def test_an_invalid_filter_shows_an_empty_list_without_an_error(client, login, incidents):
    login(USER1)
    create_incident(client, incidents, title="Phishing")

    for url in ("/incidents?severity=abc", "/incidents?severity=99", "/incidents?state=7",
                "/incidents?date_from=not-a-date"):
        response = client.get(url)
        assert response.status_code == 200
        assert "No incidents to show" in response.text


def test_an_unknown_sort_does_not_break_the_page(client, login, incidents):
    login(USER1)
    create_incident(client, incidents, title="Phishing")

    response = client.get("/incidents?sort=password;DROP&dir=sideways")

    assert response.status_code == 200
    assert "Phishing" in response.text


def test_the_filters_can_be_combined_in_the_url(client, login, incidents):
    login(USER1)
    create_incident(client, incidents, title="Phishing leve", severity="1")
    create_incident(client, incidents, title="Phishing grave", severity="4")

    page = client.get("/incidents?q=phishing&severity=4").text

    assert "Phishing grave" in page
    assert "Phishing leve" not in page


def test_the_severity_filter_is_remembered_in_a_cookie(client, login, incidents):
    login(USER1)
    create_incident(client, incidents, title="Leve", severity="1")
    create_incident(client, incidents, title="Critico", severity="4")

    client.get("/incidents?severity=4")
    page = client.get("/incidents").text

    assert "Critico" in page
    assert "Leve" not in page


def test_an_employee_cannot_open_the_ticket_of_someone_else(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents)
    client.post("/logout")

    login(USER2)
    response = client.get(f"/incidents/{incident.id}", headers={"Referer": "https://evil.example/"})

    # Same 404 page as an incident that does not exist, and never a redirect.
    assert response.status_code == 404
    assert "Location" not in response.headers
    assert "Not found" in response.text


def test_an_analyst_assigns_and_closes_a_ticket(client, login, users, incidents):
    login(USER1)
    incident = create_incident(client, incidents)
    client.post("/logout")

    login(MARTA)
    marta = users.get_by_email(MARTA)
    client.post(f"/incidents/{incident.id}/assign", data={"analyst_id": str(marta.id)})
    client.post(f"/incidents/{incident.id}/close")

    assert incident.is_closed()
    assert "CLOSED" in client.get(f"/incidents/{incident.id}").text


def test_a_missing_incident_and_a_forbidden_one_look_exactly_the_same(client, login, incidents):
    from uuid import uuid4

    login(USER1)
    incident = create_incident(client, incidents)
    client.post("/logout")
    login(USER2)

    forbidden = client.get(f"/incidents/{incident.id}")
    missing = client.get(f"/incidents/{uuid4()}")

    assert (forbidden.status_code, forbidden.text) == (missing.status_code, missing.text)


def test_an_incident_cannot_be_assigned_to_an_employee_sent_by_the_browser(client, login, users, incidents):
    login(USER1)
    incident = create_incident(client, incidents)
    client.post("/logout")
    login(MARTA)
    user2 = users.get_by_email(USER2)

    client.post(f"/incidents/{incident.id}/assign", data={"analyst_id": str(user2.id)})

    assert incident.analyst_id is None


def test_assign_with_a_missing_or_invalid_analyst_id_is_not_a_500(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents)
    client.post("/logout")
    login(MARTA)

    no_field = client.post(f"/incidents/{incident.id}/assign", data={})
    not_a_uuid = client.post(f"/incidents/{incident.id}/assign", data={"analyst_id": "xyz"})

    assert no_field.status_code < 500 and not_a_uuid.status_code < 500
    assert incident.analyst_id is None


def test_only_the_buttons_the_user_can_use_are_shown(client, login, incidents, users):
    login(USER1)
    incident = create_incident(client, incidents)
    assert "Assign analyst" not in client.get(f"/incidents/{incident.id}").text
    client.post("/logout")

    login(MARTA)
    page = client.get(f"/incidents/{incident.id}").text
    assert "Assign analyst" in page
    assert "Close incident" not in page


def test_the_creator_edits_the_title_description_and_severity(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents, title="Viejo", severity="1")

    page = client.get(f"/incidents/{incident.id}/edit").text
    response = client.post(f"/incidents/{incident.id}/edit",
                           data={"title": "Nuevo título 🚨", "description": "Nueva descripción", "severity": "4"})

    assert 'value="Viejo"' in page
    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/incidents/{incident.id}")
    assert (incident.title, incident.description, incident.severity) == ("Nuevo título 🚨", "Nueva descripción", 4)
    assert "Nuevo título 🚨" in client.get(f"/incidents/{incident.id}").text


def test_the_edit_form_escapes_what_comes_from_the_database(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents, title='"><script>alert(1)</script>')

    page = client.get(f"/incidents/{incident.id}/edit").text

    assert "<script>alert(1)</script>" not in page


def test_someone_else_cannot_see_or_send_the_edit_form(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents, title="Mio")
    client.post("/logout")
    login(USER2)

    get_response = client.get(f"/incidents/{incident.id}/edit")
    post_response = client.post(f"/incidents/{incident.id}/edit",
                                data={"title": "Hack", "description": "Hack", "severity": "1"})

    assert (get_response.status_code, post_response.status_code) == (404, 404)
    assert incident.title == "Mio"


def test_the_edit_needs_a_login(client, incidents):
    response = client.post("/incidents/00000000-0000-0000-0000-000000000000/edit", data={"title": "x"})

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_an_invalid_edit_shows_an_error_and_changes_nothing(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents, title="Viejo", severity="2")

    for data in ({"title": "", "description": "d", "severity": "1"},
                 {"title": "t", "description": "d", "severity": "abc"},
                 {"title": "t", "description": "d"},
                 {"title": "a" * 201, "description": "d", "severity": "1"}):
        response = client.post(f"/incidents/{incident.id}/edit", data=data)
        assert response.status_code == 400
        assert "The changes were not saved" in response.text

    assert (incident.title, incident.severity) == ("Viejo", 2)


def test_a_rejected_edit_keeps_what_the_user_wrote(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents, title="Viejo", severity="2")

    response = client.post(f"/incidents/{incident.id}/edit",
                           data={"title": "   ", "description": "Texto nuevo", "severity": "4"})

    assert response.status_code == 400
    for expected in ("The title is required", ">Texto nuevo</textarea>", 'value="4" checked'):
        assert expected in response.text


def test_a_closed_incident_cannot_be_edited(client, login, users, incidents):
    login(USER1)
    incident = create_incident(client, incidents, title="Viejo")
    incident.assign(users.get_by_email(MARTA).id)
    incident.close()

    response = client.post(f"/incidents/{incident.id}/edit",
                           data={"title": "Nuevo", "description": "d", "severity": "1"})

    assert response.status_code == 404
    assert incident.title == "Viejo"


def test_the_edit_button_is_only_for_the_creator(client, login, users, incidents):
    login(USER1)
    incident = create_incident(client, incidents)
    owner_page = client.get(f"/incidents/{incident.id}").text
    client.post("/logout")
    login(MARTA)
    free_analyst_page = client.get(f"/incidents/{incident.id}").text
    client.post(f"/incidents/{incident.id}/assign", data={"analyst_id": str(users.get_by_email(MARTA).id)})
    assigned_page = client.get(f"/incidents/{incident.id}").text

    assert f"/incidents/{incident.id}/edit" in owner_page
    assert f"/incidents/{incident.id}/edit" not in free_analyst_page
    # Even assigned to it, the analyst manages the ticket but does not edit it: only the creator does.
    assert f"/incidents/{incident.id}/edit" not in assigned_page


def test_creating_with_an_invalid_severity_shows_an_error_and_creates_nothing(client, login, incidents):
    login(USER1)

    for severity in ("abc", "", "9"):
        response = client.post("/incidents/new", content_type="multipart/form-data",
                               data={"title": "t", "description": "d", "severity": severity},
                               headers={"Referer": "http://localhost/incidents/new"}, follow_redirects=True)
        assert response.status_code == 400
        assert "Invalid severity" in response.text

    # A form without the field at all (a hand-made request) is the same case.
    response = client.post("/incidents/new", content_type="multipart/form-data",
                           data={"title": "t", "description": "d"}, follow_redirects=True)
    assert "Invalid severity" in response.text
    assert incidents.incidents == []


def test_several_files_are_uploaded_listed_and_downloaded_one_by_one(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents, files=[(BytesIO(PDF), "informe.pdf"),
                                                         (BytesIO(b"linea 1"), "../../app.log")])

    page = client.get(f"/incidents/{incident.id}").text
    assert [item.filename for item in incident.attachments] == ["informe.pdf", "app.log"]
    for attachment, content in zip(incident.attachments, (PDF, b"linea 1")):
        assert f"/attachments/{attachment.id}" in page
        response = client.get(f"/attachments/{attachment.id}")
        assert response.data == content
        assert response.headers["Content-Type"] == "application/octet-stream"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Content-Disposition"].startswith("attachment")


def test_a_bad_file_shows_which_one_failed_and_creates_nothing(client, login, incidents):
    login(USER1)

    response = client.post("/incidents/new", content_type="multipart/form-data", follow_redirects=True,
                           data={"title": "t", "description": "d", "severity": "1",
                                 "files": [(BytesIO(PDF), "bueno.pdf"), (BytesIO(b"<html>"), "falso.png")]})

    assert "falso.png" in response.text
    assert "does not match the extension" in response.text
    assert incidents.incidents == []


def test_a_rejected_incident_keeps_what_the_user_wrote(client, login, incidents):
    login(USER1)

    response = client.post("/incidents/new", content_type="multipart/form-data",
                           data={"title": "Mi titulo", "description": "Mi descripcion", "severity": "4",
                                 "source_url": "https://example.com",
                                 "files": (BytesIO(b"<html>"), "quiz.html")})

    assert response.status_code == 400
    for expected in ("The incident was not created", "quiz.html", 'value="Mi titulo"', ">Mi descripcion</textarea>",
                     'value="https://example.com"', 'value="4" checked', "Please choose the files again"):
        assert expected in response.text
    assert incidents.incidents == []


def test_an_empty_file_field_creates_the_incident_without_files(client, login, incidents):
    login(USER1)

    incident = create_incident(client, incidents, files=(BytesIO(b""), ""))

    assert incident.attachments == []


def test_a_request_bigger_than_the_total_limit_is_cut(client, login, incidents):
    login(USER1)
    too_much = b"a" * (26 * 1024 * 1024 + 1)

    response = client.post("/incidents/new", content_type="multipart/form-data", follow_redirects=True,
                           data={"title": "t", "description": "d", "severity": "1",
                                 "files": (BytesIO(too_much), "enorme.txt")})

    assert "The upload is too large" in response.text
    assert incidents.incidents == []


def test_a_file_id_that_does_not_exist_is_a_404(client, login):
    login(USER1)

    assert client.get("/attachments/00000000-0000-0000-0000-000000000000").status_code == 404


def test_the_detail_lists_name_size_type_uploader_date_and_link(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents, files=(BytesIO(PDF), "informe.pdf"))
    attachment = incident.attachments[0]

    page = client.get(f"/incidents/{incident.id}").text
    section = page[page.index("<h2>Attachments</h2>"):page.index("<h2>Comments")]

    for expected in (f'href="/attachments/{attachment.id}"', "informe.pdf", f"{len(PDF)} B", "application/pdf",
                     "<dd>User1</dd>", str(attachment.uploaded_at)):
        assert expected in section


def test_a_file_name_with_html_is_shown_as_text(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents, files=(BytesIO(PDF), "<img src=x onerror=alert(1)>.pdf"))

    page = client.get(f"/incidents/{incident.id}").text

    assert "<img src=x" not in page
    assert "&lt;img src=x" in page


def test_the_file_info_is_shown_escaped(client, login, incidents, monkeypatch):
    monkeypatch.setattr("app.services.incident_service.describe_file",
                        lambda attachment: "PDF <script>alert(1)</script>")
    login(USER1)
    incident = create_incident(client, incidents, files=(BytesIO(PDF), "informe.pdf"))

    page = client.get(f"/incidents/{incident.id}").text

    assert "<script>alert(1)</script>" not in page
    assert "PDF &lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_the_upload_works_when_the_file_program_is_not_installed(client, login, incidents, monkeypatch):
    monkeypatch.setattr("app.utils.file_info.FILE_PROGRAM", "program-that-does-not-exist")
    login(USER1)

    incident = create_incident(client, incidents, files=(BytesIO(PDF), "informe.pdf"))

    assert incident.attachments[0].file_info == "Not available"
    assert "Not available" in client.get(f"/incidents/{incident.id}").text
