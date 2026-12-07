"""R3: what reaches the disk on upload and what can be read on download."""
from io import BytesIO

import pytest

from app.models.attachment import Attachment

USER1 = "user1@example.com"
SECRET = b"TOP-SECRET-CONTENT"


def upload(client, incidents, filename="nota.txt", content=b"hola"):
    client.post("/incidents/new", content_type="multipart/form-data",
                data={"title": "t", "description": "d", "severity": "1", "files": (BytesIO(content), filename)})
    return incidents.incidents[-1].attachments[0]


def write_secret_outside_the_folder():
    """A file next to the attachments folder, that no request must be able to read."""
    secret = Attachment.folder().parent / "secret.txt"
    secret.write_bytes(SECRET)
    return secret


@pytest.mark.parametrize("filename", ["../secret.txt", "../../etc/passwd", "..\\..\\windows.txt", "/etc/hosts.txt"])
def test_a_path_in_the_upload_name_writes_only_inside_the_folder(client, login, incidents, filename):
    secret = write_secret_outside_the_folder()
    login(USER1)
    attachment = upload(client, incidents, filename if filename.endswith(".txt") else filename + ".txt")

    assert [path.name for path in Attachment.folder().iterdir()] == [str(attachment.id)]
    assert "/" not in attachment.filename and "\\" not in attachment.filename
    assert secret.read_bytes() == SECRET


@pytest.mark.parametrize("address", [
    "/attachments/../secret.txt",
    "/attachments/..%2fsecret.txt",
    "/attachments/%2e%2e%2fsecret.txt",
    "/attachments/%252e%252e%252fsecret.txt",
    "/attachments//etc/passwd",
])
def test_a_path_in_the_download_address_reads_nothing(client, login, address):
    write_secret_outside_the_folder()
    login(USER1)

    response = client.get(address)

    assert response.status_code in (308, 404)
    assert SECRET not in response.data


def test_a_tampered_stored_name_cannot_leave_the_folder(client, login, incidents):
    write_secret_outside_the_folder()
    login(USER1)
    attachment = upload(client, incidents)
    # As a row of the database changed by hand.
    attachment.stored_name = "../secret.txt"

    response = client.get(f"/attachments/{attachment.id}")

    assert response.status_code == 404
    assert SECRET not in response.data


def test_a_download_without_login_goes_to_the_login(client, login, incidents):
    login(USER1)
    attachment = upload(client, incidents, content=SECRET)
    client.post("/logout")

    response = client.get(f"/attachments/{attachment.id}")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    assert SECRET not in response.data


def test_the_stored_file_is_not_served_as_a_static_file(client, login, incidents):
    login(USER1)
    attachment = upload(client, incidents, content=SECRET)

    response = client.get(f"/static/{attachment.stored_name}")

    assert response.status_code == 404
    assert SECRET not in response.data
