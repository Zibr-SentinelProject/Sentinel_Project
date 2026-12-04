from uuid import UUID

from app.models.user import Employee, ROLE_CLASSES, User
from app.services.authorization import BE_ASSIGNEE, MANAGE_USERS, authorize, require
from app.utils.security import MAX_PASSWORD_BYTES, hash_password, verify_password

MIN_PASSWORD_LENGTH = 8
# Same sizes as the columns of the user table (see init.sql).
MAX_NAME_LENGTH = 100
MAX_EMAIL_LENGTH = 255

_DUMMY_HASH = hash_password("potato_team")


class UserService:
    """Business rules for users: registration, authentication, roles and passwords.

    Deletion is not implemented: incidents reference their creator and assignee.
    """

    def __init__(self, user_repo):
        """Creates the service.

        Args:
            user_repo (UserRepository): Used to save and read the users
        """
        self.user_repo = user_repo

    def get_user(self, user_id: UUID):
        """Gets a user by its UUID.

        Args:
            user_id (UUID): The UUID of the user

        Raises:
            LookupError: If the user does not exist

        Returns:
            user (User): The user found
        """
        user = self.user_repo.get_by_id(user_id)
        if user is None:
            raise LookupError("User not found")
        return user

    def list_assignable_users(self):
        """Users a ticket can be assigned to (the ones that can receive an assignment)."""
        assignable = []
        for user in self.user_repo.get_all():
            if authorize(user, BE_ASSIGNEE):
                assignable.append(user)
        return assignable

    def register(self, name: str, email: str, password: str):
        """Registers a new account, always with the Employee role.

        Raises:
            ValueError: If a field is invalid or the email is already registered.
        """
        self._check_name_and_email(name, email)
        self._check_email_is_free(email)
        self._check_password_is_valid(password)
        pass_hashed = hash_password(password)
        new_user = Employee(name, email, pass_hashed)
        return self.user_repo.create(new_user)

    def create_user(self, person: User, name: str, email: str, password: str, role: str):
        """Creates a user with a given role. Requires MANAGE_USERS.

        Not exposed: its route (POST /users/new) is commented out because registration is open.
        """
        require(person, MANAGE_USERS)
        return self.create_from_server(name, email, password, role)

    def create_from_server(self, name: str, email: str, password: str, role: str):
        """Creates a user with any role, without checking permissions.

        Used by the create_user.py command on the server. Never call it from a route.

        Raises:
            ValueError: If a field or the role is invalid, or the email is already registered.

        Returns:
            User: The saved user.
        """
        if role not in ROLE_CLASSES:
            raise ValueError("Invalid role")
        self._check_name_and_email(name, email)
        self._check_email_is_free(email)
        self._check_password_is_valid(password)

        user_class = ROLE_CLASSES[role]
        pass_hashed = hash_password(password)
        new_user = user_class(name, email, pass_hashed)
        return self.user_repo.create(new_user)

    def reset_password_from_server(self, user: User, new_password: str):
        """Replaces the password of a user without asking for the current one.

        Used by the create_user.py command on the server. Never call it from a route.

        Raises:
            ValueError: If the new password is invalid.
        """
        self._check_password_is_valid(new_password)
        user.change_password(hash_password(new_password))
        return self.user_repo.update(user.id, user)

    def list_users(self, person: User):
        """Only whoever manages the users can see the list of users."""
        require(person, MANAGE_USERS)
        return self.user_repo.get_all()

    def change_role(self, person: User, user_id: UUID, role: str):
        """Changes the role of a user. Requires MANAGE_USERS.

        Raises:
            AccessDeniedError: If not authorized. Checked first, so user existence is not disclosed.
            ValueError: If it is the user's own role or the role is not in ROLE_CLASSES.
            LookupError: If the target user does not exist.
        """
        require(person, MANAGE_USERS)
        # Nobody changes their own role: this way there is always at least one admin left.
        if user_id == person.id:
            raise ValueError("You cannot change your own role")
        if role not in ROLE_CLASSES:
            raise ValueError("Invalid role")
        # get_user raises LookupError if the user does not exist.
        self.get_user(user_id)
        self.user_repo.update_role(user_id, role)

    def change_password(self, user: User, current_password: str, new_password: str):
        """Each user changes their own password, confirming the current one first."""
        if not verify_password(current_password, user.password):
            raise ValueError("Current password is incorrect")
        self._check_password_is_valid(new_password)
        pass_hashed = hash_password(new_password)
        user.change_password(pass_hashed)
        return self.user_repo.update(user.id, user)

    def authenticate(self, email: str, password: str):
        """Return the user if the email and password match; otherwise None."""
        user = self.user_repo.get_by_email(email)
        if user is None:
            # Spend the same time as a real check so timing does not reveal
            # which emails are registered.
            verify_password(password, _DUMMY_HASH)
            return None
        if not verify_password(password, user.password):
            return None
        return user

    def _check_password_is_valid(self, password: str):
        """Same password rules for register, create_user and change_password."""
        if not password or len(password) < MIN_PASSWORD_LENGTH:
            raise ValueError(
                f"Password must be at least {MIN_PASSWORD_LENGTH} characters"
            )
        if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
            raise ValueError(
                f"Password must be at most {MAX_PASSWORD_BYTES} bytes"
            )

    def _check_name_and_email(self, name: str, email: str):
        """Validates that the name is present and that name and email fit their columns."""
        if not (name or "").strip():
            raise ValueError("The name is required")
        if len(name) > MAX_NAME_LENGTH:
            raise ValueError(f"The name must be at most {MAX_NAME_LENGTH} characters")
        if len(email or "") > MAX_EMAIL_LENGTH:
            raise ValueError(f"The email must be at most {MAX_EMAIL_LENGTH} characters")

    def _check_email_is_free(self, email: str):
        """Two accounts cannot share an email (used by register and create_user)."""
        if self.user_repo.get_by_email(email) is not None:
            raise ValueError("Email already registered")
