"""Creates a user, or sets a new password, from a terminal on the server.

There are no default accounts: run it once to create the first admin.

Usage, from the project root (it reads the database settings of the .env file):
    python create_user.py
    docker compose exec web python create_user.py      # development

The password is asked on screen. It is never given as an argument, so it does not stay in the
history of the terminal or in the list of processes.
"""
import sys
from getpass import getpass

from pymysql import MySQLError

from app.db.database import create_connection
from app.repositories.user_repo import UserRepository
from app.services.user_service import UserService


def ask_password() -> str:
    """Asks for the password twice, without showing it.

    Raises:
        ValueError: If the two passwords are different.

    Returns:
        str: The password.
    """
    password = getpass("Password: ")
    repeated = getpass("Repeat the password: ")
    if password != repeated:
        raise ValueError("The passwords do not match")
    return password


def run(user_repo):
    """Asks for the data and creates the user, or changes the password if the email already exists.

    Args:
        user_repo (UserRepository): Used to save and read the users.

    Raises:
        ValueError: If something typed is not valid.
    """
    service = UserService(user_repo)
    email = input("Email: ").strip()
    if "@" not in email:
        raise ValueError("That is not an email address")

    # An account that already exists can only get a new password.
    user = user_repo.get_by_email(email)
    if user is not None:
        print(f"That account already exists, with the role {user.get_role()}.")
        answer = input("Set a new password? (y/N): ").strip().lower()
        if answer != "y":
            print("Nothing changed.")
            return
        service.reset_password_from_server(user, ask_password())
        print("Password updated.")
        return

    name = input("Name: ").strip()
    role = input("Role (ADMIN, ANALYST or EMPLOYEE): ").strip().upper()
    service.create_from_server(name, email, ask_password(), role)
    print("User created.")


def main() -> int:
    """Connects to the database and runs the questions.

    Returns:
        int: 0 if it worked, 1 if there was an error.
    """
    try:
        connection = create_connection()
        try:
            run(UserRepository(connection))
        finally:
            connection.close()
    except (ValueError, RuntimeError, MySQLError) as error:
        # Only whoever manages the server sees this, so the detail is useful.
        print(f"Error: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
