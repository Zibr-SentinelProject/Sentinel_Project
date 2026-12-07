"""R4: hostile file names through the whole upload, with the REAL `file` program (nothing mocked)."""
import shutil
from io import BytesIO

import pytest

pytestmark = pytest.mark.skipif(shutil.which("file") is None, reason="the file program is not installed")

# Names that would run a command in a shell, or be read as an option of `file`. None has a slash.
HOSTILE_NAMES = [
    "a; touch pwned.txt",
    "a && touch pwned.txt",
    "a | touch pwned.txt",
    "$(touch pwned).txt",
    "`touch pwned`.txt",
    "-v.txt",
    "--help.txt",
]


@pytest.mark.parametrize("filename", HOSTILE_NAMES)
def test_a_hostile_name_runs_nothing_and_is_not_read_as_an_option(
        client, login, incidents, tmp_path, monkeypatch, filename):
    # If a command ran, "pwned" would appear here.
    monkeypatch.chdir(tmp_path)
    login("user1@example.com")

    client.post("/incidents/new", content_type="multipart/form-data",
                data={"title": "t", "description": "d", "severity": "1", "files": (BytesIO(b"hola\n"), filename)})
    attachment = incidents.incidents[-1].attachments[0]

    assert list(tmp_path.rglob("pwned*")) == []
    assert attachment.filename == filename
    # A real description of the content: not the help or the version of the program.
    assert "ASCII text" in attachment.file_info
