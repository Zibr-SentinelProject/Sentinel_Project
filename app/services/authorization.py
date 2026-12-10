"""Authorization: the single decision point for permissions.

Routes and services call authorize() or require() instead of checking roles or ownership themselves.
"""

VIEW_INCIDENT = "view_incident"
LIST_INCIDENTS = "list_incidents"
LIST_ALL_INCIDENTS = "list_all_incidents"
BE_ASSIGNEE = "be_assignee"
DOWNLOAD_ATTACHMENT = "download_attachment"
COMMENT_INCIDENT = "comment_incident"
ASSIGN_INCIDENT = "assign_incident"
CLOSE_INCIDENT = "close_incident"
EDIT_INCIDENT = "edit_incident"
MANAGE_USERS = "manage_users"


def authorize(user, action: str, incident=None) -> bool:
    """Decides whether a user is authorized to perform an action. Denies by default.

    Args:
        user (User): The user performing the action, or None if not authenticated.
            For BE_ASSIGNEE, the candidate assignee instead of the logged-in user.
        action (str): One of the action constants of this module.
        incident (Incident, optional): The target incident, for incident actions.

    Returns:
        bool: True if allowed. False if denied, unknown action or missing incident.
    """
    if user is None:
        return False

    # Actions that are not about one incident.
    if action == MANAGE_USERS:
        return bool(user.admin_all_users())
    if action == LIST_INCIDENTS:
        # Any user can ask for the list; LIST_ALL_INCIDENTS decides what is inside it.
        return True
    if action == LIST_ALL_INCIDENTS:
        return bool(user.view_all_incidents())
    if action == BE_ASSIGNEE:
        # Can this person receive an incident? Here "user" is the one chosen in the form.
        return bool(user.handle_incidents())

    # Every other action is about one incident: without it, deny.
    if incident is None:
        return False

    is_creator = bool(incident.user_id == user.id)
    # Being the assigned analyst only counts while the user is still an analyst.
    is_assigned = bool(user.handle_incidents() and incident.analyst_id == user.id)

    if action == VIEW_INCIDENT:
        return bool(user.view_all_incidents()) or is_creator
    if action == DOWNLOAD_ATTACHMENT:
        # The files are only for the creator and the assigned analyst, not for every analyst or admin.
        return is_creator or is_assigned
    if action == COMMENT_INCIDENT:
        # A closed incident stays as a record: no new comments.
        if incident.is_closed():
            return False
        return is_creator or is_assigned
    if action == ASSIGN_INCIDENT:
        if not user.handle_incidents():
            return False
        # Free incident: any analyst can take it. Taken: only its analyst can pass it on.
        return incident.analyst_id is None or is_assigned
    if action == CLOSE_INCIDENT:
        return is_assigned
    if action == EDIT_INCIDENT:
        # Nobody can edit a closed incident: it stays as a record.
        if incident.is_closed():
            return False
        # Only the creator can edit the ticket; the analyst manages it but does not rewrite it.
        return is_creator

    # Unknown action: deny. Keep this as the last line.
    return False


class AccessDeniedError(Exception):
    """Raised when an authenticated user is not authorized to perform an action.

    It does not extend PermissionError, which is an OSError raised by the operating system.

    Attributes:
        status (int): HTTP status code of the response (404 or 403).
    """

    def __init__(self, status: int):
        super().__init__("Access denied")
        self.status = status


def require(user, action: str, incident=None):
    """Like authorize(), but raises an exception when the action is denied.

    Args:
        user (User): The authenticated user.
        action (str): One of the action constants of this module.
        incident (Incident, optional): The target incident, for incident actions.

    Raises:
        AccessDeniedError: With status 404 for incident actions, so the existence of the
            incident is not disclosed, and 403 otherwise.
    """
    if not authorize(user, action, incident):
        raise AccessDeniedError(404 if incident is not None else 403)
