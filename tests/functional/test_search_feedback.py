"""What the user sees: the Clear link, the saved severity, a failed search, a missing file and a bad analyst id."""
from io import BytesIO

from app.repositories.abc_repo import RepositoryError


def create(client, title, severity):
    client.post("/incidents/new", data={"title": title, "description": "d", "severity": severity})


def test_clear_also_forgets_the_saved_severity(client, login):
    login("user1@example.com")
    create(client, "LOWTICKET", "1")
    client.get("/incidents?severity=4")

    page = client.get("/incidents?severity=").get_data(as_text=True)

    assert "LOWTICKET" in page
    assert client.get_cookie("default_severity") is None
    assert 'href="/incidents?severity="' in page


def test_an_invalid_severity_is_not_saved(client, login):
    login("user1@example.com")

    client.get("/incidents?severity=zzz")

    assert client.get_cookie("default_severity") is None


def test_a_failed_search_shows_a_generic_message(client, login, incidents, monkeypatch):
    def fail(**filters):
        raise RepositoryError("The incidents could not be loaded")

    monkeypatch.setattr(incidents, "search", fail)
    login("user1@example.com")

    page = client.get("/incidents").get_data(as_text=True)

    assert "The incidents could not be loaded. Please try again later." in page
    assert "No incidents to show" not in page


def test_a_file_missing_on_disk_shows_the_app_404_page(client, login, incidents):
    login("user1@example.com")
    client.post("/incidents/new", content_type="multipart/form-data",
                data={"title": "t", "description": "d", "severity": "1", "files": (BytesIO(b"hola"), "a.txt")})
    attachment = incidents.incidents[-1].attachments[0]
    attachment.remove_file()

    response = client.get(f"/attachments/{attachment.id}")

    assert response.status_code == 404
    assert "Back to incidents" in response.text


def test_an_invalid_analyst_id_gives_our_message(client, login, incidents):
    login("user1@example.com")
    create(client, "t", "1")
    login("marta@example.com")

    client.post(f"/incidents/{incidents.incidents[-1].id}/assign", data={"analyst_id": "abc"})

    with client.session_transaction() as session:
        assert session["_flashes"] == [("error", "Invalid analyst")]
