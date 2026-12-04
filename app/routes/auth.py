from flask import Blueprint, redirect, render_template, request, session

from app.routes.common import current_user
from app.services.factory import get_user_service

auth_bp = Blueprint("auth", __name__)


def start_session(user):
    """Starts an authenticated session for the user, discarding the previous one.

    Args:
        user (User): The authenticated user.
    """
    # Clearing first means an old session cannot be reused.
    session.clear()
    # permanent: the session expires after the time set in create_app.
    session.permanent = True
    session["user_id"] = str(user.id)
    # The name is stored so the header can show it without asking the database.
    session["user_name"] = user.name


@auth_bp.get("/login")
def login_page():
    """Shows the login form."""
    return render_template("login.html")


@auth_bp.post("/login")
def login():
    """Authenticates the user with the email and password of the form.

    Returns:
        A redirect to the incidents, or the login page with 400 (missing field) or 401 (wrong credentials).
    """
    email = request.form.get("email")
    password = request.form.get("password")
    if not email or not password:
        return render_template("login.html", error="Email and password are required"), 400

    service = get_user_service()
    user = service.authenticate(email, password)
    if user is None:
        return render_template("login.html", error="Invalid email or password"), 401

    start_session(user)
    return redirect("/incidents")


@auth_bp.get("/register")
def register_page():
    """Shows the form to create an account."""
    return render_template("register.html")


@auth_bp.post("/register")
def register():
    """Registers an Employee account and logs it in.

    Returns:
        A redirect to the incidents, or the register page with an error (400).
    """
    name = request.form.get("name")
    email = request.form.get("email")
    password = request.form.get("password")
    if not name or not email or not password:
        return render_template("register.html", error="Name, email and password are required"), 400

    service = get_user_service()
    try:
        user = service.register(name, email, password)
    except ValueError as error:
        return render_template("register.html", error=str(error)), 400

    # The new employee is logged in right away.
    start_session(user)
    return redirect("/incidents")


@auth_bp.get("/password")
def password_page():
    """Shows the form to change the password. Requires login."""
    user = current_user()
    if user is None:
        return redirect("/login")
    return render_template("edit_user.html", user=user)


@auth_bp.post("/password")
def change_password():
    """Changes the password of the authenticated user.

    Returns:
        The form with a success message, or with an error (400) if a password is not valid.
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    current_password = request.form.get("current_password")
    new_password = request.form.get("new_password")
    try:
        get_user_service().change_password(user, current_password, new_password)
    except ValueError as error:
        # Shown in the same form, like the login error.
        return render_template("edit_user.html", user=user, error=str(error)), 400
    return render_template("edit_user.html", user=user, success="Password updated")


@auth_bp.post("/logout")
def logout():
    """Logs the user out and redirects to the login."""
    # It is a POST, so another site cannot log you out with a simple link or image.
    session.clear()
    return redirect("/login")
