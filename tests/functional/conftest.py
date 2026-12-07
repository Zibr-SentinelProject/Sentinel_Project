"""Setup for the functional tests: the real Flask app, with repositories that keep everything in memory.

Only the repository classes are replaced (in app/services/factory.py), so the routes, services and
templates are the real ones and no database is needed.
"""
import pytest

from app import create_app
from app.models.user import Admin, Analyst, Employee, ROLE_CLASSES
from app.services import factory
from app.utils.security import hash_password

# Valid password (8+ characters). It is hashed once here because bcrypt is slow on purpose
# and doing it for every user of every test would make the tests take much longer.
PASSWORD = "secret123"
PASSWORD_HASH = hash_password(PASSWORD)


class FakeUserRepo:
    def __init__(self):
        self.users = []

    def create(self, user):
        self.users.append(user)
        return user

    def get_all(self):
        return self.users

    def get_by_id(self, user_id):
        return next((user for user in self.users if user.id == user_id), None)

    def get_by_email(self, email):
        return next((user for user in self.users if user.email == email), None)

    def update_role(self, user_id, role):
        # The real repository only changes the column; reading it back builds the user with the new class.
        user = self.get_by_id(user_id)
        self.users[self.users.index(user)] = ROLE_CLASSES[role](user.name, user.email, user.password, id=user.id)


class FakeIncidentRepo:
    def __init__(self, users):
        self.users = users
        self.incidents = []

    def create(self, incident):
        self.incidents.append(incident)
        return incident

    def get_all(self):
        # Most recent first, like the real repository.
        return [self._with_names(incident) for incident in reversed(self.incidents)]

    def search(self, user_id=None, text=None, severity=None, state=None, **ignored):
        # Same filters as the real query (sort and dates are not needed by these tests).
        found = self.get_all()
        if user_id is not None:
            found = [item for item in found if item.user_id == user_id]
        if text:
            found = [item for item in found if text.lower() in (item.title + item.description).lower()]
        if severity is not None:
            found = [item for item in found if item.severity == severity]
        if state is not None:
            found = [item for item in found if item.state == state]
        return found

    def get_by_user(self, user_id):
        return [incident for incident in self.get_all() if incident.user_id == user_id]

    def get_by_id(self, incident_id):
        incident = next((item for item in self.incidents if item.id == incident_id), None)
        return self._with_names(incident) if incident else None

    def get_attachment(self, attachment_id):
        every_file = (file for incident in self.incidents for file in incident.attachments)
        return next((file for file in every_file if file.id == attachment_id), None)

    def update(self, incident_id, incident):
        return incident

    def update_details(self, incident_id, incident):
        # The service already changed the object in memory, which is the "saved" data of this fake.
        return incident

    def _with_names(self, incident):
        # The real repository fills these two with a JOIN.
        incident.user_name = self.users.get_by_id(incident.user_id).name
        analyst = self.users.get_by_id(incident.analyst_id) if incident.analyst_id else None
        incident.analyst_name = analyst.name if analyst else None
        for attachment in incident.attachments:
            attachment.uploader_name = self.users.get_by_id(attachment.uploader_id).name
        return incident


class FakeCommentRepo:
    def __init__(self, users):
        self.users = users
        self.comments = []

    def create(self, comment):
        self.comments.append(comment)
        return comment

    def get_all_by_incident(self, incident_id):
        found = [comment for comment in self.comments if comment.incident_id == incident_id]
        for comment in found:
            comment.author_name = self.users.get_by_id(comment.author_id).name
        return found


@pytest.fixture
def users():
    repo = FakeUserRepo()
    for user in (Employee("User1", "user1@example.com", PASSWORD_HASH),
                 Employee("User2", "user2@example.com", PASSWORD_HASH),
                 Analyst("Marta", "marta@example.com", PASSWORD_HASH),
                 Admin("Root", "root@example.com", PASSWORD_HASH)):
        repo.create(user)
    return repo


@pytest.fixture
def incidents(users):
    return FakeIncidentRepo(users)


@pytest.fixture
def client(monkeypatch, users, incidents):
    monkeypatch.setenv("SECRET_KEY", "test")
    comments = FakeCommentRepo(users)
    monkeypatch.setattr(factory, "get_db", lambda: None)
    monkeypatch.setattr(factory, "UserRepository", lambda db: users)
    monkeypatch.setattr(factory, "IncidentRepository", lambda db: incidents)
    monkeypatch.setattr(factory, "CommentRepository", lambda db: comments)
    # The server would visit the link; here the title is fixed.
    monkeypatch.setattr("app.services.incident_service.fetch_page_title", lambda url: "Titulo de la pagina")

    app = create_app()
    app.testing = True
    return app.test_client()


@pytest.fixture
def login(client):
    def login_as(email):
        return client.post("/login", data={"email": email, "password": PASSWORD})
    return login_as
