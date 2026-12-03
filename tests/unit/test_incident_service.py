"""Unit tests for IncidentService: who sees what, who closes, and the ticket + attachment creation.

The repository is replaced by a mock, so no database is needed.
"""
import os
from datetime import date
from unittest.mock import MagicMock

import pytest

from app.models.attachment import Attachment
from app.models.incident import Incident
from app.models.user import Admin, Analyst, Employee
from app.services.authorization import AccessDeniedError
from app.services.incident_service import IncidentService

# The smallest content that passes the check of a .png: its signature.
PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def repo():
    repo = MagicMock()
    repo.create.side_effect = lambda incident: incident
    return repo


@pytest.fixture
def user_service():
    return MagicMock()


@pytest.fixture
def service(repo, user_service):
    return IncidentService(repo, user_service)


@pytest.fixture
def ana():
    return Employee("Ana", "ana@example.com", "secret")


@pytest.fixture
def eva():
    return Employee("Eva", "eva@example.com", "secret")


@pytest.fixture
def analyst():
    return Analyst("Marta", "marta@example.com", "secret")


def test_employee_only_loads_their_own_incidents_from_the_query(service, repo, ana):
    mine = Incident(ana.id, "mio", "d", 1)
    repo.search.return_value = [mine]

    assert service.list_incidents(ana) == [mine]
    # The scope is part of the query, so the other people's incidents are never loaded.
    assert repo.search.call_args.kwargs["user_id"] == ana.id


@pytest.mark.parametrize("who", ["analyst", "admin"])
def test_who_can_see_everything_searches_without_a_user_scope(service, repo, analyst, who):
    person = analyst if who == "analyst" else Admin("Root", "root@example.com", "secret")
    repo.search.return_value = []

    service.list_incidents(person)

    assert repo.search.call_args.kwargs["user_id"] is None


def test_valid_filters_are_passed_to_the_repository_as_ids_and_dates(service, repo, analyst):
    service.list_incidents(analyst, text="phish", severity="3", state="2",
                           date_from="2026-10-01", date_to="2026-10-31", sort="title", direction="ASC")

    kwargs = repo.search.call_args.kwargs
    assert kwargs["text"] == "phish"
    assert kwargs["severity"] == 3
    assert kwargs["state"] == 2
    assert kwargs["date_from"] == date(2026, 10, 1)
    assert kwargs["date_to"] == date(2026, 10, 31)
    assert kwargs["sort"] == "title"
    assert kwargs["direction"] == "ASC"


@pytest.mark.parametrize("filters", [
    {"severity": "abc"}, {"severity": "0"}, {"severity": "5"}, {"severity": "1 OR 1=1"},
    {"state": "9"}, {"state": "x"},
    {"date_from": "2026-13-45"}, {"date_to": "01/10/2026"},
])
def test_an_invalid_filter_gives_an_empty_list_and_never_reaches_the_repository(service, repo, analyst, filters):
    assert service.list_incidents(analyst, **filters) == []
    repo.search.assert_not_called()


def test_employee_cannot_open_an_incident_of_someone_else(service, repo, ana, eva):
    other = Incident(eva.id, "ajeno", "d", 1)
    repo.get_by_id.return_value = other

    with pytest.raises(AccessDeniedError) as error:
        service.get_incident(ana, other.id)

    assert error.value.status == 404


def test_a_missing_incident_raises_lookup_error(service, repo, ana):
    repo.get_by_id.return_value = None
    with pytest.raises(LookupError):
        service.get_incident(ana, "missing-id")


def test_only_the_assigned_analyst_can_close(service, repo, ana, analyst):
    incident = Incident(ana.id, "t", "d", 1)
    repo.get_by_id.return_value = incident
    other_analyst = Analyst("Luis", "luis@example.com", "secret")
    incident.assign(analyst.id)

    for person in (other_analyst, ana):
        with pytest.raises(AccessDeniedError):
            service.close_incident(person, incident.id)

    service.close_incident(analyst, incident.id)
    assert incident.is_closed()


def test_an_assigned_analyst_who_became_employee_cannot_close(service, repo, ana, analyst):
    incident = Incident(ana.id, "t", "d", 1, analyst_id=analyst.id)
    repo.get_by_id.return_value = incident
    demoted = Employee("Marta", "marta@example.com", "secret", id=analyst.id)

    with pytest.raises(AccessDeniedError):
        service.close_incident(demoted, incident.id)


def test_an_analyst_assigns_a_free_incident_to_another_analyst(service, repo, user_service, ana, analyst):
    incident = Incident(ana.id, "t", "d", 1)
    repo.get_by_id.return_value = incident
    luis = Analyst("Luis", "luis@example.com", "secret")
    user_service.get_user.return_value = luis

    service.assign_incident(analyst, incident.id, luis.id)

    assert incident.analyst_id == luis.id


def test_an_employee_cannot_assign(service, repo, ana, eva):
    repo.get_by_id.return_value = Incident(ana.id, "t", "d", 1)

    with pytest.raises(AccessDeniedError):
        service.assign_incident(eva, "any-id", ana.id)


def test_only_the_assigned_analyst_can_reassign_a_taken_incident(service, repo, ana, analyst):
    incident = Incident(ana.id, "t", "d", 1, analyst_id=analyst.id)
    repo.get_by_id.return_value = incident
    other_analyst = Analyst("Luis", "luis@example.com", "secret")

    with pytest.raises(AccessDeniedError):
        service.assign_incident(other_analyst, incident.id, other_analyst.id)


def test_an_incident_cannot_be_assigned_to_someone_who_does_not_handle_incidents(
        service, repo, user_service, ana, eva, analyst):
    incident = Incident(ana.id, "t", "d", 1)
    repo.get_by_id.return_value = incident
    user_service.get_user.return_value = eva  # an Employee sent as analyst_id by the browser

    with pytest.raises(ValueError):
        service.assign_incident(analyst, incident.id, eva.id)
    assert incident.analyst_id is None


def test_assigning_to_a_user_that_does_not_exist_raises_lookup_error(service, repo, user_service, ana, analyst):
    repo.get_by_id.return_value = Incident(ana.id, "t", "d", 1)
    user_service.get_user.side_effect = LookupError("User not found")

    with pytest.raises(LookupError):
        service.assign_incident(analyst, "any-id", "missing-user")


def test_create_incident_with_file_saves_the_attachment_together_with_the_ticket(service, ana):
    incident = service.create_incident(ana, "t", "d", 1, None, [("foto.png", PNG)])

    assert incident.attachments[0].filename == "foto.png"
    # The type comes from the check of the content, not from the browser.
    assert incident.attachments[0].filetype == "image/png"
    with open(incident.attachments[0].path, "rb") as file:
        assert file.read() == PNG


def test_create_incident_rejects_a_file_whose_content_does_not_match_its_extension(service, repo, ana):
    with pytest.raises(ValueError):
        service.create_incident(ana, "t", "d", 1, None, [("foto.png", b"<html><script>alert(1)</script>")])

    # Checked before saving: nothing reaches the disk or the database.
    repo.create.assert_not_called()
    assert not Attachment.folder().exists() or os.listdir(Attachment.folder()) == []


def test_create_incident_removes_the_file_if_the_ticket_is_not_saved(service, repo, ana):
    repo.create.side_effect = RuntimeError("db caída")

    with pytest.raises(RuntimeError):
        service.create_incident(ana, "t", "d", 1, None, [("foto.png", PNG)])

    assert os.listdir(Attachment.folder()) == []


def test_the_creator_edits_their_incident_and_it_is_saved(service, repo, ana):
    incident = Incident(ana.id, "viejo", "viejo", 1)
    repo.get_by_id.return_value = incident
    repo.update_details.side_effect = lambda incident_id, saved: saved

    service.edit_incident(ana, incident.id, "Nuevo", "Nueva descripción", "4")

    assert (incident.title, incident.description, incident.severity) == ("Nuevo", "Nueva descripción", 4)
    repo.update_details.assert_called_once_with(incident.id, incident)


def test_someone_else_cannot_edit_and_nothing_is_saved(service, repo, ana, eva):
    incident = Incident(ana.id, "viejo", "viejo", 1)
    repo.get_by_id.return_value = incident

    with pytest.raises(AccessDeniedError) as error:
        service.edit_incident(eva, incident.id, "Hack", "Hack", "1")

    assert error.value.status == 404
    assert incident.title == "viejo"
    repo.update_details.assert_not_called()


@pytest.mark.parametrize("severity", ["abc", "", None, "0", "9", "1 OR 1=1"])
def test_edit_with_an_invalid_severity_raises_and_saves_nothing(service, repo, ana, severity):
    incident = Incident(ana.id, "viejo", "viejo", 1)
    repo.get_by_id.return_value = incident

    with pytest.raises(ValueError):
        service.edit_incident(ana, incident.id, "Nuevo", "Nueva", severity)

    assert incident.title == "viejo"
    repo.update_details.assert_not_called()


def test_a_closed_incident_cannot_be_edited_even_by_its_creator(service, repo, ana):
    incident = Incident(ana.id, "viejo", "viejo", 1)
    incident.close()
    repo.get_by_id.return_value = incident

    with pytest.raises(AccessDeniedError):
        service.edit_incident(ana, incident.id, "Nuevo", "Nueva", "1")

    repo.update_details.assert_not_called()


@pytest.mark.parametrize("severity", ["abc", "", None, "0", "5", "1 OR 1=1", 99])
def test_create_with_an_invalid_severity_raises_and_saves_nothing(service, repo, ana, severity):
    with pytest.raises(ValueError, match="Invalid severity"):
        service.create_incident(ana, "t", "d", severity)

    repo.create.assert_not_called()


def test_create_accepts_the_severity_as_text_from_the_form(service, repo, ana):
    incident = service.create_incident(ana, "t", "d", "3")

    assert incident.severity == 3


def test_the_uploader_of_the_attachment_is_the_logged_in_user_and_it_has_a_date(service, ana):
    incident = service.create_incident(ana, "t", "d", 1, None, [("foto.png", PNG)])

    assert incident.attachments[0].uploader_id == ana.id
    assert incident.attachments[0].uploaded_at is not None


def test_several_files_are_saved_with_the_incident(service, ana):
    incident = service.create_incident(ana, "t", "d", 1, None, [("a.png", PNG), ("notas.txt", b"hola")])

    assert [item.filename for item in incident.attachments] == ["a.png", "notas.txt"]
    assert all(item.path.is_file() for item in incident.attachments)


def test_exactly_the_maximum_number_of_files_is_accepted(service, ana):
    files = [(f"{number}.txt", b"x") for number in range(Attachment.MAX_ATTACHMENTS)]

    assert len(service.create_incident(ana, "t", "d", 1, None, files).attachments) == Attachment.MAX_ATTACHMENTS


def test_more_than_the_maximum_number_of_files_is_rejected(service, repo, ana):
    files = [(f"{number}.txt", b"x") for number in range(Attachment.MAX_ATTACHMENTS + 1)]

    with pytest.raises(ValueError, match="at most 5 files"):
        service.create_incident(ana, "t", "d", 1, None, files)

    repo.create.assert_not_called()


@pytest.mark.parametrize("filename, content, reason", [
    ("vacio.txt", b"", '"vacio.txt": the file is empty'),
    ("grande.txt", b"a" * (5 * 1024 * 1024 + 1), '"grande.txt": the file is bigger than 5 MB'),
    ("virus.exe", b"MZ", '"virus.exe": this type of file is not allowed'),
    ("falso.png", b"<html></html>", '"falso.png": the content does not match the extension'),
    ("..", b"x", "File 2: the name is empty"),
    ("a" * 300 + ".txt", b"x", "File 2: the name is empty, too long"),
], ids=["empty", "too_big", "type", "content", "no_name", "long_name"])
def test_one_bad_file_rejects_everything_and_says_which_and_why(service, repo, ana, filename, content, reason):
    with pytest.raises(ValueError) as error:
        service.create_incident(ana, "t", "d", 1, None, [("buena.png", PNG), (filename, content)])

    assert reason in str(error.value)
    repo.create.assert_not_called()
    # Not even the good file was written to disk.
    assert not list(Attachment.folder().glob("*"))


def test_a_file_of_exactly_the_maximum_size_is_accepted(service, ana):
    content = b"a" * Attachment.MAX_FILE_SIZE

    assert service.create_incident(ana, "t", "d", 1, None, [("justo.txt", content)]).attachments


def test_if_the_database_fails_no_file_is_left_on_disk(service, repo, ana):
    repo.create.side_effect = RuntimeError("database down")

    with pytest.raises(RuntimeError):
        service.create_incident(ana, "t", "d", 1, None, [("a.png", PNG), ("b.txt", b"x")])

    assert not list(Attachment.folder().glob("*"))


def test_someone_else_cannot_get_a_file_by_its_id(service, repo, ana, eva):
    incident = Incident(ana.id, "t", "d", 1)
    attachment = Attachment(incident.id, "a.txt", "text/plain", 1)
    repo.get_attachment.return_value = attachment
    repo.get_by_id.return_value = incident

    assert service.get_attachment(ana, attachment.id) is attachment
    with pytest.raises(AccessDeniedError) as error:
        service.get_attachment(eva, attachment.id)
    assert error.value.status == 404


def test_a_file_that_does_not_exist_is_not_found(service, repo, ana):
    repo.get_attachment.return_value = None

    with pytest.raises(LookupError):
        service.get_attachment(ana, Incident(ana.id, "t", "d", 1).id)


def test_each_file_is_described_after_it_is_saved(service, ana, monkeypatch):
    def fake_describe(attachment):
        assert attachment.path.is_file()
        return f"info of {attachment.filename}"
    monkeypatch.setattr("app.services.incident_service.describe_file", fake_describe)

    incident = service.create_incident(ana, "t", "d", 1, None, [("a.txt", b"x"), ("b.txt", b"y")])

    assert [item.file_info for item in incident.attachments] == ["info of a.txt", "info of b.txt"]


def test_a_rejected_upload_never_runs_the_program(service, ana, monkeypatch):
    calls = []
    monkeypatch.setattr("app.services.incident_service.describe_file", calls.append)

    with pytest.raises(ValueError):
        service.create_incident(ana, "t", "d", 1, None, [("a.txt", b"x"), ("virus.exe", b"MZ")])

    assert calls == []
