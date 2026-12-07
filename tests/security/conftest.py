"""Setup for the security tests (Phase 3).

Two ways of running the real app without a database:
    - client / users / incidents: the in-memory repositories of the functional tests.
    - sql_client: the REAL repositories on a fake connection that records every query and its
      parameters. It shows what would be sent to the database when an attack is typed.
"""
from datetime import datetime
from uuid import uuid4

import pytest

from app import create_app
from app.services import factory

# The fixtures of the functional tests are reused here.
from tests.functional.conftest import PASSWORD_HASH, client, incidents, login, users  # noqa: F401


class RecordingCursor:
    """Stores each query. It only "finds" the rows the test prepared."""

    rowcount = 1

    def __init__(self, database):
        self.database = database
        self.rows = []

    def __enter__(self):
        return self

    def __exit__(self, *error):
        return False

    def execute(self, query, params=()):
        self.database.calls.append((query, params))
        self.rows = []
        if "FROM user WHERE id" in query:
            self.rows = [self.database.user_row]
        elif "FROM incident i" in query and "WHERE i.id" in query:
            self.rows = [self.database.incident_row]

    def fetchone(self):
        if self.rows:
            return self.rows[0]
        return None

    def fetchall(self):
        return self.rows


class RecordingDatabase:
    """A connection with one employee and one incident of theirs."""

    def __init__(self):
        self.calls = []
        self.user_id = uuid4()
        self.incident_id = uuid4()
        self.user_row = {"id": self.user_id, "name": "User1", "email": "user1@example.com",
                         "password": PASSWORD_HASH, "role": "EMPLOYEE"}
        self.incident_row = {"id": self.incident_id, "user_id": self.user_id, "analyst_id": None,
                             "title": "t", "description": "d", "severity_id": 1, "state_id": 1,
                             "open_date": datetime(2026, 12, 1), "close_date": None, "user_name": "User1",
                             "analyst_name": None, "source_url": None, "source_title": None}

    def cursor(self, *kind):
        return RecordingCursor(self)

    def commit(self):
        pass

    def rollback(self):
        pass

    def sql_text(self):
        """All the SQL text sent, without the parameters."""
        return "\n".join(query for query, _ in self.calls)

    def all_parameters(self):
        """All the values sent as parameters."""
        return [value for _, params in self.calls for value in params]


@pytest.fixture
def database():
    return RecordingDatabase()


@pytest.fixture
def sql_client(database, monkeypatch):
    """The app with its real repositories, on the recording database."""
    monkeypatch.setenv("SECRET_KEY", "test")
    monkeypatch.setattr(factory, "get_db", lambda: database)
    app = create_app()
    app.testing = True
    return app.test_client()


@pytest.fixture
def logged_sql_client(sql_client, database):
    """sql_client with the employee already logged in."""
    with sql_client.session_transaction() as session:
        session["user_id"] = str(database.user_id)
    return sql_client
