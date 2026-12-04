"""The only place that decides what a user can do.

Routes and services never ask a role or compare owners themselves: they call authorize().
This is also the only module that reads the role capabilities (view_all_incidents,
handle_incidents, admin_all_users) and compares who created or was assigned to an incident.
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
    """Tells if the user can do the action. Anything not explicitly allowed is denied.

    Args:
        user (User): The user who wants to do the action. None (nobody logged in) is denied.
            Exception: for BE_ASSIGNEE, user is the person who would RECEIVE the assignment
            (load it from the analyst_id of the form), not the logged-in user who assigns.
        action (str): One of the action constants of this module.
        incident (Incident, optional): The incident the action is about, when it has one.

    Returns:
        bool: True if the user can do it, False if not, if the action is unknown,
            or if the action is about an incident and none was given.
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
        # Whether `user` can receive an assignment. ASSIGN_INCIDENT only checks who assigns, not who receives.
        return bool(user.handle_incidents())

    # Every other action is about one incident: without it, deny.
    if incident is None:
        return False

    is_creator = bool(incident.user_id == user.id)
    # Being the assigned analyst only counts while the user still handles incidents (e.g. not demoted).
    is_assigned = bool(user.handle_incidents() and incident.analyst_id == user.id)

    if action in (VIEW_INCIDENT, DOWNLOAD_ATTACHMENT):
        return bool(user.view_all_incidents()) or is_creator
    if action == COMMENT_INCIDENT:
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
        # Otherwise, the creator and the assigned analyst can.
        return is_creator or is_assigned

    # Unknown action: deny. Keep this as the last line.
    return False


class AccessDeniedError(Exception):
    """A logged-in user is not allowed to do the action.

    It is not a PermissionError on purpose: that one belongs to the operating system (e.g. a folder
    that cannot be written). The app answers this one with its own error page (see register_error_handlers).
    Someone who is not logged in never gets here: the login check comes first.

    Attributes:
        status (int): The HTTP code to answer with (404 or 403, see require).
    """

    def __init__(self, status: int):
        super().__init__("Access denied")
        self.status = status


def require(user, action: str, incident=None):
    """Same as authorize(), but raises AccessDeniedError if the answer is no. Routes and services call this one.

    The code is always chosen here, so every denial looks the same:
    404 when the action is about an incident (we do not confirm that it exists),
    403 when there is no object, only the role of the user (e.g. MANAGE_USERS).

    Args:
        user (User): The logged-in user (see authorize for BE_ASSIGNEE).
        action (str): One of the action constants of this module.
        incident (Incident, optional): The incident the action is about, when it has one.

    Raises:
        AccessDeniedError: If authorize says no.
    """
    if not authorize(user, action, incident):
        raise AccessDeniedError(404 if incident is not None else 403)
