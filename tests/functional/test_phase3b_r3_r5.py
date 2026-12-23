from uuid import UUID

from app.models.incident import Incident
from app.utils.rate_limit import limiter


def test_share_view_controls_and_external_script_are_present(client, login):
    login("ana@example.com")
    response = client.get("/incidents")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'id="copy-view-link"' in html
    assert 'data-tab="pending"' in html
    assert "/static/js/incidents-view.js" in html
    assert "onclick=" not in html


def test_share_view_script_validates_fragment_and_avoids_html_sinks(client):
    response = client.get("/static/js/incidents-view.js")
    script = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'tabs.has(tab)' in script
    assert 'quickFilters.has(quick)' in script
    assert "textContent" in script
    assert "innerHTML" not in script


def test_login_rate_limit_returns_recoverable_429(client):
    for _ in range(5):
        response = client.post("/login", data={"email": "ana@example.com", "password": "wrong-pass"})
        assert response.status_code == 401

    response = client.post("/login", data={"email": "ana@example.com", "password": "wrong-pass"})
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0
    assert b"Too many login attempts" in response.data


def test_registration_rate_limit_returns_recoverable_429(client):
    for index in range(5):
        response = client.post("/register", data={
            "name": f"Test {index}", "email": f"test{index}@example.com", "password": "secret123"
        })
        assert response.status_code == 302

    response = client.post("/register", data={
        "name": "Test blocked", "email": "blocked@example.com", "password": "secret123"
    })
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_comment_spam_rate_limit_stops_eleventh_comment(client, login, users, incidents):
    login("ana@example.com")
    incident = Incident(users.get_by_email("ana@example.com").id, "Test", "Body", 1)
    incidents.create(incident)
    incident_id = UUID(str(incident.id))

    for index in range(10):
        response = client.post(f"/incidents/{incident_id}/comments", data={"content": f"Comment {index}"})
        assert response.status_code == 302

    response = client.post(f"/incidents/{incident_id}/comments", data={"content": "Spam"})
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_rate_limit_has_a_negative_control():
    limiter.clear()
    for _ in range(5):
        assert limiter.check("negative-control", 5, 60) == 0
    assert limiter.check("negative-control", 5, 60) > 0
