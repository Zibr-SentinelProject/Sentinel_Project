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

# How long the browser remembers the default severity filter (in seconds).
COOKIE_ONE_YEAR = 365 * 24 * 3600

incidents_bp = Blueprint("incidents", __name__)


@incidents_bp.get("/incidents")
def list_incidents():
    """Shows the list of incidents, filtered and sorted with the parameters of the url.

    The parameters (all optional, and they can be combined, so the search can be bookmarked or shared):
    q (text in the title or description), severity, state, date_from, date_to (YYYY-MM-DD),
    sort (date, severity or title) and dir (ASC or DESC).

    Analysts see all of them and employees only their own. The service checks every value,
    so the route passes them as they come. If the database fails, a generic message is shown.
    The severity chosen is saved in a cookie as the default filter.
    If the user is not logged in, it goes to the login.
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    text = request.args.get("q", "")
    # Without a severity in the URL, the default filter saved in the cookie is applied.
    severity = request.args.get("severity", request.cookies.get("default_severity", ""))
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
        # The repository already wrote the detail in the log; the message of this error is safe to show.
        incidents = []
        error = str(failure)
    response = make_response(render_template("incidents.html", user=user, incidents=incidents, text=text,
                                             severity=severity, state=state, date_from=date_from,
                                             date_to=date_to, sort=sort, direction=direction, error=error,
                                             can_manage_users=authorize(user, MANAGE_USERS)))
    # The severity chosen in the filter becomes the default for the next visits.
    if "severity" in request.args:
        if not severity:
            response.delete_cookie("default_severity")
        elif severity in [str(allowed) for allowed in service.ALLOWED_SEVERITIES]:
            # Only a valid value is remembered, so a crafted link cannot leave the list empty for a year.
            response.set_cookie("default_severity", severity, max_age=COOKIE_ONE_YEAR)
    return response


@incidents_bp.get("/incidents/new")
def new_incident_page():
    """Shows the form to report an incident. If the user is not logged in, it goes to the login."""
    user = current_user()
    if user is None:
        return redirect("/login")
    return render_template("new_incident.html", user=user, max_files=Attachment.MAX_ATTACHMENTS,
                           max_size_mb=Attachment.MAX_FILE_SIZE // (1024 * 1024))


@incidents_bp.post("/incidents/new")
def create_incident():
    """Creates an incident with the data of the form (and the files, if there are any).

    If the user is not logged in, it goes to the login. When it works, it goes to the list of incidents.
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

    service.create_incident(user, title, description, severity, source_url, files)
    return redirect("/incidents")


@incidents_bp.get("/incidents/<uuid:incident_id>")
def incident_detail(incident_id):
    """Shows one incident with its comments.

    Analysts also get the list of analysts to assign it. If the user is not logged in, it goes to the login.

    Args:
        incident_id (UUID): The incident, taken from the url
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
    # Only who can assign needs the list of users that can receive it.
    analysts = get_user_service().list_assignable_users() if can_assign else []
    return render_template("incident.html", user=user, incident=incident, comments=comments, analysts=analysts,
                           can_comment=can_comment, can_assign=can_assign, can_close=can_close,
                           can_edit=can_edit)


@incidents_bp.get("/incidents/<uuid:incident_id>/edit")
def edit_incident_page(incident_id):
    """Shows the form to edit an incident. Only who can edit it gets it (the others get a 404).

    Args:
        incident_id (UUID): The incident, taken from the url
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    service = get_incident_service()
    incident = service.get_incident(user, incident_id, EDIT_INCIDENT)
    return render_template("edit_incident.html", user=user, incident=incident)


@incidents_bp.post("/incidents/<uuid:incident_id>/edit")
def edit_incident(incident_id):
    """Saves the new title, description and severity, then goes back to the incident.

    The permission is checked again here (the service does it), not only when the form is shown.
    If a value is not valid, the error is shown and the user goes back to the form.

    Args:
        incident_id (UUID): The incident, taken from the url
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    title = request.form.get("title", "")
    description = request.form.get("description", "")
    severity = request.form.get("severity", "")
    service = get_incident_service()
    service.edit_incident(user, incident_id, title, description, severity)
    return redirect(f"/incidents/{incident_id}")


@incidents_bp.post("/incidents/<uuid:incident_id>/assign")
def assign_incident(incident_id):
    """Assigns the incident to the analyst chosen in the form, then goes back to the incident.

    If the user is not logged in, it goes to the login.

    Args:
        incident_id (UUID): The incident, taken from the url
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
    """Closes the incident, then goes back to the incident. If the user is not logged in, it goes to the login.

    Args:
        incident_id (UUID): The incident, taken from the url
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    service = get_incident_service()
    service.close_incident(user, incident_id)
    return redirect(f"/incidents/{incident_id}")
