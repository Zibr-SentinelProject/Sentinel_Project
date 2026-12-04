from uuid import UUID

from flask import Blueprint, make_response, redirect, render_template, request

from app.models.attachment import Attachment
from app.repositories.abc_repo import RepositoryError
from app.routes.common import current_user
from app.services.authorization import (
    ASSIGN_INCIDENT,
    CLOSE_INCIDENT,
    COMMENT_INCIDENT,
    EDIT_INCIDENT,
    MANAGE_USERS,
    authorize,
)
from app.services.factory import (
    get_comment_service,
    get_incident_service,
    get_user_service,
)
from app.utils.security import ALLOWED_TYPES

# How long the browser remembers the default severity filter (in seconds).
COOKIE_ONE_YEAR = 365 * 24 * 3600

incidents_bp = Blueprint("incidents", __name__)


@incidents_bp.get("/incidents")
def list_incidents():
    """Lists the incidents, filtered and sorted by the query string. Requires login.

    Optional parameters: q, severity, state, date_from, date_to (YYYY-MM-DD), sort and dir.
    The chosen severity is stored in a cookie as the default filter.
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    text = request.args.get("q", "")
    # The severity of the URL wins. Without it, the one saved in the cookie is used.
    if "severity" in request.args:
        severity = request.args["severity"]
    else:
        severity = request.cookies.get("default_severity", "")
    state = request.args.get("state", "")
    date_from = request.args.get("date_from", "")
    date_to = request.args.get("date_to", "")
    sort = request.args.get("sort", "")
    direction = request.args.get("dir", "").upper()
    service = get_incident_service()

    error = None
    try:
        incidents = service.list_incidents(
            user, text=text, severity=severity, state=state,
            date_from=date_from, date_to=date_to, sort=sort, direction=direction,
        )
    except RepositoryError as failure:
        # The detail is already in the log. This message is safe to show.
        incidents = []
        error = str(failure)
    response = make_response(render_template("incidents.html", user=user, incidents=incidents, text=text,
                                             severity=severity, state=state, date_from=date_from,
                                             date_to=date_to, sort=sort, direction=direction, error=error,
                                             can_manage_users=authorize(user, MANAGE_USERS)))
    # The severity chosen in the filter becomes the default for the next visits.
    if "severity" in request.args:
        # The only values that can be saved, as text: "1" to "4".
        allowed_values = [str(number) for number in service.ALLOWED_SEVERITIES]
        if severity == "":
            # "All severities" was chosen: forget the saved one.
            response.delete_cookie("default_severity")
        elif severity in allowed_values:
            # An invalid value is never saved, or the list would stay empty.
            response.set_cookie("default_severity", severity, max_age=COOKIE_ONE_YEAR)
    return response


def show_new_incident_form(user, form, error=None, had_files=False):
    """Renders the form to report an incident.

    Args:
        user (User): The authenticated user.
        form (dict): Values to fill the fields with. Empty for a new form.
        error (str, optional): Why the incident was rejected.
        had_files (bool, optional): True if files were sent, so they must be chosen again.

    Returns:
        str: The HTML of the page.
    """
    # The file window only offers these (".pdf", ".png"...). The server checks them anyway.
    extensions = []
    for extension in ALLOWED_TYPES:
        extensions.append("." + extension)

    return render_template("new_incident.html", user=user, form=form, error=error, had_files=had_files,
                           accepted_files=",".join(extensions), max_files=Attachment.MAX_ATTACHMENTS,
                           max_size_mb=Attachment.MAX_FILE_SIZE // (1024 * 1024))


@incidents_bp.get("/incidents/new")
def new_incident_page():
    """Shows the form to report an incident. Requires login."""
    user = current_user()
    if user is None:
        return redirect("/login")
    return show_new_incident_form(user, form={})


@incidents_bp.post("/incidents/new")
def create_incident():
    """Creates an incident from the form, with its files, and redirects to the list. Requires login.

    If a value or a file is not valid, the form is shown again with the error (400).
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    title = request.form.get("title")
    description = request.form.get("description")
    severity = request.form.get("severity", "")
    source_url = request.form.get("source_url")
    service = get_incident_service()

    # The files are optional and can only be added here, together with the ticket.
    # An empty file field arrives as a file without name: it is skipped.
    files = []
    for file in request.files.getlist("files"):
        if file.filename:
            files.append((file.filename, file.read()))

    try:
        service.create_incident(user, title, description, severity, source_url, files)
    except ValueError as error:
        # The same form again, with what the user wrote.
        had_files = len(files) > 0
        return show_new_incident_form(user, request.form, str(error), had_files), 400
    return redirect("/incidents")


@incidents_bp.get("/incidents/<uuid:incident_id>")
def incident_detail(incident_id):
    """Shows an incident with its comments and the actions the user is authorized for. Requires login.

    Args:
        incident_id (UUID): The incident id, from the URL.
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    service = get_incident_service()
    incident = service.get_incident(user, incident_id)
    comments = get_comment_service().list_comments(user, incident_id)
    # The page only shows what the user can do, with the same rule the services apply when a form is sent.
    can_comment = authorize(user, COMMENT_INCIDENT, incident)
    can_assign = authorize(user, ASSIGN_INCIDENT, incident)
    can_close = authorize(user, CLOSE_INCIDENT, incident)
    can_edit = authorize(user, EDIT_INCIDENT, incident)
    # Only who can assign needs the list of users that can receive the incident.
    analysts = []
    if can_assign:
        analysts = get_user_service().list_assignable_users()
    return render_template("incident.html", user=user, incident=incident, comments=comments, analysts=analysts,
                           can_comment=can_comment, can_assign=can_assign, can_close=can_close,
                           can_edit=can_edit)


@incidents_bp.get("/incidents/<uuid:incident_id>/edit")
def edit_incident_page(incident_id):
    """Shows the edit form. Requires EDIT_INCIDENT (otherwise 404).

    Args:
        incident_id (UUID): The incident id, from the URL.
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    service = get_incident_service()
    incident = service.get_incident(user, incident_id, EDIT_INCIDENT)
    # The fields start with the current values, written as a form would send them.
    form = {"title": incident.title, "description": incident.description, "severity": str(incident.severity)}
    return render_template("edit_incident.html", user=user, incident=incident, form=form)


@incidents_bp.post("/incidents/<uuid:incident_id>/edit")
def edit_incident(incident_id):
    """Saves the edited title, description and severity. The service authorizes the request again.

    If a value is not valid, the form is shown again with the error (400).

    Args:
        incident_id (UUID): The incident id, from the URL.
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    title = request.form.get("title", "")
    description = request.form.get("description", "")
    severity = request.form.get("severity", "")
    service = get_incident_service()
    try:
        service.edit_incident(user, incident_id, title, description, severity)
    except ValueError as error:
        # The same form again, with what the user wrote. Nothing was saved.
        incident = service.get_incident(user, incident_id, EDIT_INCIDENT)
        return render_template("edit_incident.html", user=user, incident=incident, form=request.form,
                               error=str(error)), 400
    return redirect(f"/incidents/{incident_id}")


@incidents_bp.post("/incidents/<uuid:incident_id>/assign")
def assign_incident(incident_id):
    """Assigns the incident to the analyst chosen in the form. Requires login.

    Args:
        incident_id (UUID): The incident id, from the URL.
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    # Without a default, a missing field is None and UUID(None) is a TypeError (a 500); "" is a ValueError.
    try:
        analyst_id = UUID(request.form.get("analyst_id", ""))
    except ValueError:
        # The message of UUID() is internal; the user gets ours.
        raise ValueError("Invalid analyst") from None
    service = get_incident_service()
    service.assign_incident(user, incident_id, analyst_id)
    return redirect(f"/incidents/{incident_id}")


@incidents_bp.post("/incidents/<uuid:incident_id>/close")
def close_incident(incident_id):
    """Closes the incident. Requires login.

    Args:
        incident_id (UUID): The incident id, from the URL.
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    service = get_incident_service()
    service.close_incident(user, incident_id)
    return redirect(f"/incidents/{incident_id}")
