"""Unit tests for the Attachment model: the file name saved in the DB and the full path built from it."""
import uuid
from pathlib import Path

import pytest

from app.models.attachment import Attachment


def test_the_stored_name_is_only_the_id_without_the_original_name_or_extension():
    attachment = Attachment(uuid.uuid4(), "informe.pdf", "application/pdf", 10)

    assert attachment.stored_name == str(attachment.id)


@pytest.mark.parametrize("filename", ["", "a" * 256, "x\r\nSet-Cookie: a=b.txt", "x\x00.txt", "x\ty.txt"],
                         ids=["empty", "too_long", "crlf", "null_byte", "tab"])
def test_an_invalid_file_name_is_rejected(filename):
    with pytest.raises(ValueError):
        Attachment(uuid.uuid4(), filename, "text/plain", 10)


@pytest.mark.parametrize("filename", ["café ñ.txt", "x%0D%0A.txt", "informe final (v2).pdf"],
                         ids=["accents", "encoded_text", "spaces_and_brackets"])
def test_a_printable_file_name_is_accepted(filename):
    assert Attachment(uuid.uuid4(), filename, "text/plain", 10).filename == filename


def test_the_full_path_is_built_from_the_folder_and_the_stored_name():
    attachment = Attachment(uuid.uuid4(), "foto.png", "image/png", 10)

    assert attachment.path == Attachment.folder() / attachment.stored_name


def test_changing_the_folder_changes_the_path_of_every_attachment(monkeypatch):
    attachment = Attachment(uuid.uuid4(), "foto.png", "image/png", 10, stored_name="abc.png")

    monkeypatch.setattr(Attachment, "PATHFILE", Path("otra_carpeta"))

    assert attachment.path == Path("otra_carpeta") / "abc.png"


@pytest.mark.parametrize("sent, shown", [
    ("../../etc/passwd", "passwd"),
    ("C:\\Users\\user1\\foto.png", "foto.png"),
    ("/var/www/x.txt", "x.txt"),
    ("  informe.pdf  ", "informe.pdf"),
], ids=["parent_folders", "windows_path", "absolute_path", "spaces"])
def test_the_folders_are_removed_from_the_name_to_show(sent, shown):
    attachment = Attachment(uuid.uuid4(), sent, "text/plain", 1)

    assert attachment.filename == shown
    # The name never takes part in the path on disk.
    assert attachment.path == Attachment.folder() / str(attachment.id)


@pytest.mark.parametrize("filename", ["..", ".", "folder/", "../.."])
def test_a_name_that_is_only_folders_is_rejected(filename):
    with pytest.raises(ValueError):
        Attachment(uuid.uuid4(), filename, "text/plain", 1)


@pytest.mark.parametrize("size, text", [
    (0, "0 B"), (1023, "1023 B"), (1024, "1.0 KB"), (1536, "1.5 KB"), (5 * 1024 * 1024, "5.0 MB"),
])
def test_the_size_is_written_for_people(size, text):
    assert Attachment(uuid.uuid4(), "a.txt", "text/plain", size).size_text == text
