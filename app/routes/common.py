from functools import wraps
from urllib.parse import urlparse
from uuid import UUID

from flask import Blueprint, current_app, flash, redirect, render_template, request, session
from pymysql import MySQLError
from werkzeug.exceptions import RequestEntityTooLarge

from app.models.attachment import Attachment
from app.services.authorization import AccessDeniedError, require
from app.services.factory import get_user_service

main_bp = Blueprint("main", __name__)

# Shown to the user for any unexpected error; the detail only goes to the log.
GENERIC_ERROR = "Something went wrong. Please try again later."


@main_bp.get("/")
def index():
    """Shows the home page."""
    return render_template("index.html")


def current_user():
    """Returns the authenticated user of the session, or None."""
    user_id = session.get("user_id")
    if user_id is None:
        return None
    try:
        return get_user_service().get_user(UUID(user_id))
    except LookupError:
        # The session user no longer exists in the database.
        session.clear()
        return None


def requires_permission(action):
    """Decorator for routes not tied to one object: requires login and a permission.

    The route receives the authenticated user as its first argument. Usage:
        @bp.route("/users")
        @requires_permission(MANAGE_USERS)
        def list_users(user): ...

    Args:
        action (str): An action constant of app.services.authorization.

    Returns:
        function: The decorator.
    """
    # decorator receives the route function and returns a protected version of it.
    def decorator(view):
        # wraps keeps the name of the original route; Flask needs a different name for each one.
        @wraps(view)
        # wrapper is that protected version: it runs on every request, before the route.
        def wrapper(*args, **kwargs):
            # 1. Who is logged in? (None if nobody)
            user = current_user()
            if user is None:
                return redirect("/login")
            # 2. Is this user allowed to do the action? Raises AccessDeniedError if not.
            require(user, action)
            # 3. Everything is fine: run the real route, giving it the user.
            return view(user, *args, **kwargs)
        return wrapper
    return decorator


def previous_page():
    """Returns a safe redirect target taken from the Referer header, which is untrusted.

    Returns:
        str: A path of this app with its query string, or "/incidents". Never a full URL.
    """
    try:
        referrer = urlparse(request.referrer or "")
    except ValueError:
        # The header is not a valid address.
        return "/incidents"

    # 1. It must be a page of this app.
    if referrer.netloc != request.host:
        return "/incidents"

    # 2. The path must start with one "/". With "//" or "\" the browser would leave the site.
    if not referrer.path.startswith("/"):
        return "/incidents"
    if referrer.path.startswith("//") or "\\" in referrer.path:
        return "/incidents"

    # 3. Keep the filters of the address, if it had any.
    if referrer.query:
        return referrer.path + "?" + referrer.query
    return referrer.path


def register_error_handlers(app):
    """Registers the error handlers that turn exceptions into HTTP responses."""

    @app.errorhandler(AccessDeniedError)
    def access_denied(error):
        """Renders the error page with the status chosen by require(). It never redirects."""
        if error.status == 404:
            message = "Not found"
        else:
            message = "Forbidden"
        return render_template("error.html", status=error.status, message=message), error.status

    def back_with_error(error):
        """Shows the error message and goes back to the previous page (or to the incidents)."""
        # flash() keeps the message in the session; base.html shows it on the page we go back to.
        flash(str(error), "error")
        return redirect(previous_page())

    # 404: a missing object (LookupError) or a missing page or file (404). Same page as a denied incident.
    @app.errorhandler(404)
    @app.errorhandler(LookupError)
    def not_found(error):
        """Renders the 404 page."""
        return render_template("error.html", status=404, message="Not found"), 404

    @app.errorhandler(MySQLError)
    def database_failed(error):
        """Logs a database error and renders a generic 500 page, also in debug mode."""
        current_app.logger.error("Database error on %s %s", request.method, request.path, exc_info=error)
        return render_template("error.html", status=500, message=GENERIC_ERROR), 500

    @app.errorhandler(500)
    def server_failed(error):
        """Renders the generic 500 page. Flask has already logged the detail."""
        return render_template("error.html", status=500, message=GENERIC_ERROR), 500

    @app.errorhandler(ValueError)
    def bad_request(error):
        """Flashes the message of an invalid input and redirects back."""
        return back_with_error(error)

    @app.errorhandler(RequestEntityTooLarge)
    def file_too_large(error):
        """Handles a request over MAX_CONTENT_LENGTH (413) with a clear message."""
        max_size_mb = Attachment.MAX_FILE_SIZE // (1024 * 1024)
        message = (f"The upload is too large. Each file can be {max_size_mb} MB at most, "
                   f"with {Attachment.MAX_ATTACHMENTS} files per incident.")
        flash(message, "error")
        return redirect(previous_page())
