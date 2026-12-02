"""Unit tests for the migration of old attachments: files are renamed and checked, never deleted.

The database is replaced by a mock; the files are real, in a temporary folder.
"""
import uuid
from unittest.mock import MagicMock

import pytest

import migrate_attachments
from app.models.attachment import Attachment

PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def folder(monkeypatch):
    # Attachment.folder() already points to a temporary folder (see tests/conftest.py).
    folder = Attachment.folder()
    folder.mkdir(parents=True)
    monkeypatch.setattr(migrate_attachments, "search_folders", lambda: [folder])
    return folder


def old_row(**values):
    row = {"id": uuid.uuid4(), "filename": "foto.png", "filetype": "text/html", "filesize": 1}
    row.update(values)
    return row


@pytest.mark.parametrize("column, template", [("stored_name", "{id}.png"), ("path", "attachments/{id}.png")])
def test_the_file_is_renamed_to_the_id_and_the_type_is_detected_again(folder, column, template):
    row = old_row()
    row[column] = template.format(id=row["id"])
    (folder / f"{row['id']}.png").write_bytes(PNG)

    values, warning = migrate_attachments.migrate_row(row)

    assert warning is None
    assert values == {"filename": "foto.png", "filetype": "image/png", "filesize": len(PNG),
                      "stored_name": str(row["id"])}
    assert (folder / str(row["id"])).read_bytes() == PNG
    assert not (folder / f"{row['id']}.png").exists()


def test_running_it_again_after_the_rename_still_works(folder):
    row = old_row(stored_name="gone.png")
    (folder / str(row["id"])).write_bytes(PNG)

    values, warning = migrate_attachments.migrate_row(row)

    assert warning is None and values["filetype"] == "image/png"


def test_a_file_that_does_not_pass_the_checks_is_kept_and_listed(folder):
    row = old_row(stored_name="malo.png")
    (folder / "malo.png").write_bytes(b"<html></html>")

    values, warning = migrate_attachments.migrate_row(row)

    assert values["filetype"] == "application/octet-stream"
    assert "does not pass" in warning
    assert (folder / str(row["id"])).read_bytes() == b"<html></html>"


def test_a_missing_file_is_listed(folder):
    values, warning = migrate_attachments.migrate_row(old_row(stored_name="no_esta.png"))

    assert "file not found" in warning
    assert values["filetype"] == "application/octet-stream"


def test_a_path_of_the_database_cannot_point_outside_the_known_folders(folder, tmp_path):
    outside = tmp_path / "secreto.txt"
    outside.write_bytes(b"secreto")

    values, warning = migrate_attachments.migrate_row(old_row(path=str(outside)))

    assert "file not found" in warning
    assert outside.read_bytes() == b"secreto"


@pytest.mark.parametrize("old, new", [("../../x.txt", "x.txt"), ("a\r\nb.txt", "ab.txt"), ("..", "attachment")])
def test_old_names_become_valid_names(old, new):
    assert migrate_attachments.safe_display_name(old) == new


def test_migrate_skips_rows_already_migrated(folder):
    row_id = uuid.uuid4()
    cursor = MagicMock()
    cursor.fetchall.side_effect = [[{"name": "id"}], [{"id": row_id, "stored_name": str(row_id)}], []]
    cursor.fetchone.return_value = {"total": 1}
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor

    assert migrate_attachments.migrate(connection) == []
    queries = [call.args[0] for call in cursor.execute.call_args_list]
    assert not any(query.startswith("UPDATE attachment SET") for query in queries)
    assert not any("DROP" in query or "DELETE" in query for query in queries)


def file_info_row(stored_name):
    return {"id": uuid.uuid4(), "incident_id": uuid.uuid4(), "filename": "a.txt", "filetype": "text/plain",
            "filesize": 1, "stored_name": stored_name}


def test_the_file_info_is_filled_for_the_files_that_are_on_disk(folder, monkeypatch):
    monkeypatch.setattr(migrate_attachments, "describe_file", lambda attachment: "ASCII text")
    present, missing = file_info_row("present"), file_info_row("missing")
    (folder / "present").write_bytes(b"x")
    cursor, connection = MagicMock(), MagicMock()
    cursor.fetchall.return_value = [present, missing]

    migrate_attachments.fill_file_info(connection, cursor)

    updates = [call.args for call in cursor.execute.call_args_list if call.args[0].startswith("UPDATE")]
    assert updates == [("UPDATE attachment SET file_info = %s WHERE id = %s", ("ASCII text", present["id"]))]


def test_if_file_cannot_run_the_info_stays_empty_to_try_again(folder, monkeypatch):
    monkeypatch.setattr(migrate_attachments, "describe_file", lambda attachment: "Not available")
    (folder / "present").write_bytes(b"x")
    cursor, connection = MagicMock(), MagicMock()
    cursor.fetchall.return_value = [file_info_row("present")]

    migrate_attachments.fill_file_info(connection, cursor)

    assert cursor.execute.call_count == 1
    connection.commit.assert_not_called()
