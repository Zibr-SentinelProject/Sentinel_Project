"""R2: login bypass, SQL injection in the forms and XSS in what the pages show."""
import pytest

LOGIN_BYPASS = ["admin'--", "' OR '1'='1", "admin' #"]
SQL = "x'); DROP TABLE user; --"
XSS = '"><script>alert(1)</script>'
USER1 = "user1@example.com"


# Login bypass and SQL injection (real repositories)

@pytest.mark.parametrize("payload", LOGIN_BYPASS)
def test_a_login_bypass_in_the_email_does_not_log_in(sql_client, database, payload):
    response = sql_client.post("/login", data={"email": payload, "password": "whatever1"})

    assert response.status_code == 401
    query, params = database.calls[0]
    assert payload not in query
    assert params == (payload,)
    with sql_client.session_transaction() as session:
        assert "user_id" not in session


@pytest.mark.parametrize("payload", LOGIN_BYPASS)
def test_a_login_bypass_in_the_password_does_not_log_in(client, payload):
    response = client.post("/login", data={"email": USER1, "password": payload})

    assert response.status_code == 401


def test_register_sends_the_values_as_parameters(sql_client, database):
    sql_client.post("/register", data={"name": SQL, "email": "new@example.com", "password": "secret123"})

    assert SQL not in database.sql_text()
    assert SQL in database.all_parameters()


@pytest.mark.parametrize("url, data", [
    ("/incidents/new", {"title": SQL, "description": SQL, "severity": "1"}),
    ("/incidents/{id}/edit", {"title": SQL, "description": SQL, "severity": "1"}),
    ("/incidents/{id}/comments", {"content": SQL}),
], ids=["create", "edit", "comment"])
def test_the_incident_forms_send_the_values_as_parameters(logged_sql_client, database, url, data):
    response = logged_sql_client.post(url.format(id=database.incident_id), data=data)

    assert response.status_code == 302
    assert SQL not in database.sql_text()
    assert SQL in database.all_parameters()


# XSS (the pages)

def create_incident(client, incidents, title="t", description="d", **extra):
    client.post("/incidents/new", data={"title": title, "description": description, "severity": "1", **extra})
    return incidents.incidents[-1]


@pytest.mark.parametrize("page", ["/incidents", "/incidents/{id}", "/incidents/{id}/edit"])
def test_the_title_and_description_are_shown_as_text(client, login, incidents, page):
    login(USER1)
    incident = create_incident(client, incidents, title=XSS, description=XSS)

    html = client.get(page.format(id=incident.id)).text

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_a_user_name_with_html_is_shown_as_text(client, login, incidents):
    client.post("/register", data={"name": XSS, "email": "x@example.com", "password": "secret123"})
    incident = create_incident(client, incidents)

    for page in ("/incidents", f"/incidents/{incident.id}"):
        assert "<script>alert(1)</script>" not in client.get(page).text


def test_the_search_text_is_not_reflected_as_html(client, login):
    login(USER1)

    html = client.get("/incidents", query_string={"q": XSS}).text

    assert "<script>alert(1)</script>" not in html


def test_the_title_of_the_external_page_is_shown_as_text(client, login, incidents, monkeypatch):
    monkeypatch.setattr("app.services.incident_service.fetch_page_title", lambda url: XSS)
    login(USER1)
    incident = create_incident(client, incidents, source_url="http://example.com")

    html = client.get(f"/incidents/{incident.id}").text

    assert "<script>alert(1)</script>" not in html


def test_a_rejected_form_shows_what_was_typed_as_text(client, login):
    login(USER1)

    # The severity is not valid, so the form comes back with everything that was typed.
    html = client.post("/incidents/new", data={"title": XSS, "description": XSS, "severity": "9",
                                               "source_url": XSS}).text

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_a_rejected_edit_shows_what_was_typed_as_text(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents)

    html = client.post(f"/incidents/{incident.id}/edit",
                       data={"title": XSS, "description": XSS, "severity": "9"}).text

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_an_old_javascript_link_is_not_clickable(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents)
    # As a row saved before links were validated.
    incident.source_url = "javascript:alert(1)"

    html = client.get(f"/incidents/{incident.id}").text

    assert 'href="javascript:' not in html


def test_an_assignment_with_a_payload_instead_of_an_id_changes_nothing(client, login, incidents):
    login(USER1)
    incident = create_incident(client, incidents)
    login("marta@example.com")

    client.post(f"/incidents/{incident.id}/assign", data={"analyst_id": SQL})

    assert incident.analyst_id is None
