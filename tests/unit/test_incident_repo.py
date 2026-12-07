"""Pruebas unitarias de IncidentRepository.

La conexión a la base se sustituye por un mock, así que no hace falta
MariaDB ni el archivo .env para ejecutarlas.
"""
import uuid
from datetime import date, datetime
from unittest.mock import MagicMock

import pymysql
import pytest

from app.models.attachment import Attachment
from app.models.incident import Incident
from app.repositories.abc_repo import RepositoryError
from app.repositories.incident_repo import IncidentRepository, escape_like


@pytest.fixture
def cursor():
    return MagicMock()


@pytest.fixture
def connection(cursor):
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor
    return conn


@pytest.fixture
def repo(connection):
    return IncidentRepository(connection)


def make_row(incident_id, user_id, analyst_id=None, state_id=1):
    """Fila tal como la devuelve la consulta SELECT del repositorio."""
    return {
        "id": str(incident_id),
        "user_id": str(user_id),
        "analyst_id": str(analyst_id) if analyst_id else None,
        "title": "Phishing",
        "description": "Correo sospechoso",
        "severity_id": 3,
        "severity_name": "HIGH",
        "state_id": state_id,
        "state_name": "OPEN",
        "open_date": datetime(2026, 10, 1, 9, 0, 0),
        "close_date": None,
        "user_name": "User1",
        "user_email": "user1@example.com",
        "analyst_name": None,
        "analyst_email": None,
    }


def test_create_executes_insert_with_schema_columns_and_commits(repo, connection, cursor):
    user = uuid.uuid4()
    new = Incident(user, "Phishing", "Correo sospechoso", 3)

    result = repo.create(new)

    query, params = cursor.execute.call_args.args
    assert query.startswith("INSERT INTO incident")
    assert "severity_id" in query and "state_id" in query
    assert params[0] == new.id
    assert params[4] == 3
    assert params[5] == Incident.OPEN
    assert params[8] is None
    connection.commit.assert_called_once()
    assert result is new


def test_create_rolls_back_and_reraises_on_db_error(repo, connection, cursor):
    cursor.execute.side_effect = pymysql.MySQLError("fallo simulado")

    with pytest.raises(pymysql.MySQLError):
        repo.create(Incident(uuid.uuid4(), "t", "d", 1))

    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_get_by_id_returns_incident_from_row(repo, cursor):
    incident_id = uuid.uuid4()
    user = uuid.uuid4()
    analyst = uuid.uuid4()
    # First SELECT: the incident. Second SELECT: its attachment (none here).
    cursor.fetchone.side_effect = [make_row(incident_id, user, analyst_id=analyst, state_id=2), None]

    incident = repo.get_by_id(incident_id)

    assert isinstance(incident, Incident)
    assert incident.id == incident_id
    assert incident.user_id == user
    assert incident.analyst_id == analyst
    assert incident.severity == 3
    assert incident.state == 2


def test_get_by_id_accepts_unassigned_incident(repo, cursor):
    incident_id = uuid.uuid4()
    cursor.fetchone.side_effect = [make_row(incident_id, uuid.uuid4(), analyst_id=None), None]

    assert repo.get_by_id(incident_id).analyst_id is None


def test_get_by_id_returns_none_when_missing(repo, cursor):
    cursor.fetchone.return_value = None

    assert repo.get_by_id(uuid.uuid4()) is None


def test_get_all_returns_every_row_as_incident(repo, cursor):
    cursor.fetchall.return_value = [
        make_row(uuid.uuid4(), uuid.uuid4()),
        make_row(uuid.uuid4(), uuid.uuid4()),
    ]

    incidents = repo.get_all()

    assert len(incidents) == 2
    assert all(isinstance(i, Incident) for i in incidents)


def test_get_by_user_filters_by_user_id(repo, cursor):
    user = uuid.uuid4()
    cursor.fetchall.return_value = [make_row(uuid.uuid4(), user)]

    incidents = repo.get_by_user(user)

    query, params = cursor.execute.call_args.args
    assert "WHERE i.user_id = %s" in query
    assert params == (user,)
    assert len(incidents) == 1
    assert incidents[0].user_id == user


def test_get_by_user_returns_empty_list_when_none(repo, cursor):
    cursor.fetchall.return_value = []

    assert repo.get_by_user(uuid.uuid4()) == []


def test_update_writes_state_analyst_and_close_date_then_commits(repo, connection, cursor):
    incident = Incident(uuid.uuid4(), "t", "d", 2)
    incident.close()

    result = repo.update(incident.id, incident)

    query, params = cursor.execute.call_args.args
    assert "severity_id = %s" in query and "state_id = %s" in query and "close_date = %s" in query
    assert params[1] == Incident.CLOSED
    assert params[3] == incident.close_date
    assert params[4] == incident.id
    connection.commit.assert_called_once()
    assert result is incident


def test_delete_returns_true_when_row_removed(repo, cursor):
    cursor.rowcount = 1

    assert repo.delete(uuid.uuid4()) is True


def test_delete_returns_false_when_nothing_removed(repo, cursor):
    cursor.rowcount = 0

    assert repo.delete(uuid.uuid4()) is False


def test_escape_like_makes_wildcards_plain_text():
    assert escape_like("100%_done!") == "100!%!_done!!"


def test_search_without_filters_has_no_where_and_default_order(repo, cursor):
    cursor.fetchall.return_value = []

    repo.search()

    query, params = cursor.execute.call_args.args
    assert "WHERE" not in query
    assert "ORDER BY i.open_date DESC, i.id" in query
    assert params == ()


def test_search_text_is_a_parameter_with_the_wildcards_escaped(repo, cursor):
    cursor.fetchall.return_value = []

    repo.search(text="50%_'; DROP TABLE incident;--")

    query, params = cursor.execute.call_args.args
    assert "DROP" not in query
    assert "i.title LIKE %s ESCAPE '!'" in query
    assert "i.description LIKE %s ESCAPE '!'" in query
    assert params == ("%50!%!_'; DROP TABLE incident;--%",) * 2


def test_search_combines_every_filter_with_and(repo, cursor):
    cursor.fetchall.return_value = []
    user = uuid.uuid4()

    repo.search(user_id=user, severity=3, state=2, date_from=date(2026, 10, 1), date_to=date(2026, 10, 31))

    query, params = cursor.execute.call_args.args
    assert query.count(" AND ") == 4
    # date_to is inclusive: the query stops at the start of the next day.
    assert params == (user, 3, 2, date(2026, 10, 1), date(2026, 11, 1))


@pytest.mark.parametrize("sort, column", [("date", "i.open_date"), ("severity", "i.severity_id"),
                                          ("title", "i.title")])
def test_search_sorts_only_by_the_whitelisted_columns(repo, cursor, sort, column):
    cursor.fetchall.return_value = []

    repo.search(sort=sort, direction="ASC")

    query = cursor.execute.call_args.args[0]
    assert f"ORDER BY {column} ASC" in query


def test_search_falls_back_to_the_default_order_for_anything_else(repo, cursor):
    cursor.fetchall.return_value = []

    repo.search(sort="password; DROP TABLE user", direction="ASC; DROP TABLE user")

    query = cursor.execute.call_args.args[0]
    assert "DROP" not in query
    assert "ORDER BY i.open_date DESC" in query


def test_search_hides_the_database_error_from_the_caller_and_logs_it(repo, cursor, caplog):
    cursor.execute.side_effect = pymysql.err.OperationalError(2003, "secret host details")

    with pytest.raises(RepositoryError) as error:
        repo.search()

    assert "secret" not in str(error.value)
    assert "secret host details" in caplog.text


def test_update_details_changes_only_title_description_and_severity_and_commits(repo, connection, cursor):
    incident = Incident(uuid.uuid4(), "Nuevo", "Nueva", 4)

    result = repo.update_details(incident.id, incident)

    query, params = cursor.execute.call_args.args
    assert query == "UPDATE incident SET title = %s, description = %s, severity_id = %s WHERE id = %s"
    assert params == ("Nuevo", "Nueva", 4, incident.id)
    connection.commit.assert_called_once()
    assert result is incident


def test_update_details_rolls_back_and_raises_when_the_database_fails(repo, connection, cursor):
    cursor.execute.side_effect = pymysql.err.OperationalError(2013, "lost connection")

    with pytest.raises(pymysql.MySQLError):
        repo.update_details(uuid.uuid4(), Incident(uuid.uuid4(), "t", "d", 1))

    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_create_saves_the_uploader_and_the_date_of_the_attachment(repo, cursor):
    incident = Incident(uuid.uuid4(), "t", "d", 1)
    incident.attachments = [Attachment(incident.id, "a.txt", "text/plain", 3, uploader_id=incident.user_id,
                                       uploaded_at=datetime(2026, 12, 2, 10, 0, 0), file_info="ASCII text")]

    repo.create(incident)

    query, params = cursor.execute.call_args.args
    assert "INSERT INTO attachment" in query and "file_info, uploader_id, uploaded_at" in query
    assert params[-3] == "ASCII text"
    assert params[-2:] == (incident.user_id, datetime(2026, 12, 2, 10, 0, 0))


def test_get_by_id_reads_the_uploader_and_the_date_of_the_attachment(repo, cursor):
    incident_id, uploader = uuid.uuid4(), uuid.uuid4()
    attachment_row = {
        "id": str(uuid.uuid4()), "incident_id": str(incident_id), "filename": "a.txt",
        "filetype": "text/plain", "filesize": 3, "stored_name": "x", "uploader_id": str(uploader),
        "uploaded_at": datetime(2026, 12, 2, 10, 0, 0), "uploader_name": "User1", "file_info": "ASCII text",
    }
    cursor.fetchone.return_value = make_row(incident_id, uploader)
    cursor.fetchall.return_value = [attachment_row]

    attachment = repo.get_by_id(incident_id).attachments[0]

    assert (attachment.uploader_id, attachment.uploader_name) == (uploader, "User1")
    assert attachment.uploaded_at == datetime(2026, 12, 2, 10, 0, 0)
    assert attachment.file_info == "ASCII text"


def test_get_attachment_looks_for_it_by_its_own_id_with_a_parameter(repo, cursor):
    cursor.fetchone.return_value = None
    attachment_id = uuid.uuid4()

    assert repo.get_attachment(attachment_id) is None
    query, params = cursor.execute.call_args.args
    assert "WHERE a.id = %s" in query
    assert params == (attachment_id,)
