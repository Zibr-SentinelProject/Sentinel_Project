from datetime import datetime
from uuid import UUID

from app.models.attachment import Attachment
from app.models.incident import Incident
from app.models.user import User
from app.utils.security import validate_attachment
from app.services.authorization import (
    ASSIGN_INCIDENT,
    BE_ASSIGNEE,
    CLOSE_INCIDENT,
    EDIT_INCIDENT,
    LIST_ALL_INCIDENTS,
    LIST_INCIDENTS,
    VIEW_INCIDENT,
    authorize,
    require,
)
from app.services.link_service import fetch_page_title


class IncidentService:
    """Rules for the incidents: who can create, see, assign and close them."""

    def __init__(self, incident_repo, user_service):
        """Creates the service.

        Args:
            incident_repo (IncidentRepository): Used to save and read the incidents
            user_service (UserService): Used to load the user an incident is assigned to
        """
        self.incident_repo = incident_repo
        self.user_service = user_service

    def create_incident(self, user: User, title: str, description: str, severity, source_url: str = None,
                        filename: str = None, content: bytes = None):
        """Any logged-in user can create it; it is registered under their name as the creator.
        If it has a source link, the server visits it to store the page title.
        If it comes with a file, it is checked first and only then saved together with the ticket
        (the only moment a file can be attached). Its type comes from the check, never from the browser."""
        severity_id = self._parse_severity(severity)
        incident = Incident(user.id, title, description, severity_id)
        if source_url:
            incident.source_url = source_url
            incident.source_title = fetch_page_title(source_url)
        if filename:
            filetype = validate_attachment(filename, content)
            if filetype is None:
                raise ValueError("Unsupported or invalid attachment")
            # The uploader is the logged-in user, never a value sent by the browser.
            incident.attachment = Attachment(incident.id, filename, filetype, len(content), uploader_id=user.id)
            incident.attachment.save_file(content)

        try:
            return self.incident_repo.create(incident)
        except Exception:
            # If the ticket could not be saved, we don't leave the file orphaned.
            if incident.attachment:
                incident.attachment.remove_file()
            raise

    def list_incidents(self, user: User, text: str = None, severity: str = None, state: str = None,
                       date_from: str = None, date_to: str = None, sort: str = None, direction: str = None):
        """Who can see every ticket gets all of them; the rest only the ones they created.

        The filters come from the url, so they are text and cannot be trusted. Each one is checked here:
        severity and state against the allowed ids, the dates against the format YYYY-MM-DD.
        If a filter is not valid, nothing can match it, so the answer is an empty list (no error).
        The sort and the direction are checked by the repository, which falls back to its defaults.

        Args:
            user (User): The user who asks
            text (str, optional): Text searched in the title and in the description
            severity (str, optional): The severity id, as it comes from the url
            state (str, optional): The state id, as it comes from the url
            date_from (str, optional): Opened on this day or later (YYYY-MM-DD)
            date_to (str, optional): Opened on this day or earlier (YYYY-MM-DD)
            sort (str, optional): date, severity or title
            direction (str, optional): ASC or DESC

        Returns:
            incidents (List): The incidents found, or [] if a filter is not valid
        """
        require(user, LIST_INCIDENTS)

        # The scope is chosen in the query, so the tickets of other people are never loaded.
        user_id = None
        if not authorize(user, LIST_ALL_INCIDENTS):
            user_id = user.id

        severity_id = self._parse_choice(severity, self.ALLOWED_SEVERITIES)
        state_id = self._parse_choice(state, self.ALLOWED_STATES)
        start_date = self._parse_date(date_from)
        end_date = self._parse_date(date_to)

        # None means "no filter"; INVALID means "the user sent something that cannot match".
        parsed = [severity_id, state_id, start_date, end_date]
        if self.INVALID in parsed:
            return []

        return self.incident_repo.search(
            user_id=user_id, text=text or None, severity=severity_id, state=state_id,
            date_from=start_date, date_to=end_date, sort=sort, direction=direction,
        )

    # Values the url may send. They are the ids of the con_severity and con_state tables.
    ALLOWED_SEVERITIES = (Incident.LOW, Incident.MEDIUM, Incident.HIGH, Incident.CRITICAL)
    ALLOWED_STATES = (Incident.OPEN, Incident.PENDING, Incident.CLOSED)
    # Marker for a filter that was sent but is not valid (different from None, which is "not sent").
    INVALID = object()

    def _parse_severity(self, value) -> int:
        """Turns the severity that comes from a form into an id, only if it is one of the allowed ones.

        Args:
            value: The severity as it comes from the browser (text, usually "1" to "4")

        Raises:
            ValueError: "Invalid severity" if it is missing, not a number or not allowed

        Returns:
            int: The severity id
        """
        try:
            severity_id = int(value)
        except (TypeError, ValueError):
            raise ValueError("Invalid severity") from None
        if severity_id not in self.ALLOWED_SEVERITIES:
            raise ValueError("Invalid severity")
        return severity_id

    def _parse_choice(self, value: str, allowed: tuple):
        """Turns a filter of the url into an id, only if it is one of the allowed ones.

        Returns:
            None if the filter was not sent, the id if it is allowed, INVALID otherwise
        """
        if not value:
            return None
        try:
            number = int(value)
        except ValueError:
            return self.INVALID
        if number not in allowed:
            return self.INVALID
        return number

    def _parse_date(self, value: str):
        """Turns a date of the url (YYYY-MM-DD) into a date.

        Returns:
            None if the date was not sent, the date if the format is right, INVALID otherwise
        """
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return self.INVALID

    def get_incident(self, user: User, incident_id: UUID, action: str = VIEW_INCIDENT):
        """The only way to load an incident for a user: it loads it and checks that the user can do the action.

        A missing incident and an incident the user may not use give the same answer (404), so nobody
        can find out which incidents exist.

        Args:
            user (User): The user who asks
            incident_id (UUID): The UUID of the incident
            action (str): What the user wants to do with it (a constant of app.services.authorization)

        Raises:
            LookupError: If the incident does not exist
            AccessDeniedError: If the user cannot do the action with this incident

        Returns:
            incident (Incident): The incident found
        """
        incident = self.incident_repo.get_by_id(incident_id)
        if incident is None:
            raise LookupError("Incident not found")
        require(user, action, incident)
        return incident

    def assign_incident(self, user: User, incident_id: UUID, analyst_id: UUID):
        """With no analyst, any analyst can claim it or assign it to another.
        If it already has an analyst, only that analyst can change it.

        authorize(ASSIGN_INCIDENT) only says who may assign; who RECEIVES it is checked here,
        with BE_ASSIGNEE, because analyst_id comes from the browser and cannot be trusted.

        Raises:
            AccessDeniedError: If the user cannot assign this incident
            LookupError: If the incident or the analyst do not exist
            ValueError: If the analyst cannot be assigned incidents
        """
        incident = self.get_incident(user, incident_id, ASSIGN_INCIDENT)
        assignee = self.user_service.get_user(analyst_id)
        if not authorize(assignee, BE_ASSIGNEE):
            raise ValueError("This user cannot be assigned incidents")
        incident.assign(analyst_id)
        return self.incident_repo.update(incident.id, incident)

    def edit_incident(self, user: User, incident_id: UUID, title: str, description: str, severity: str):
        """The creator and the assigned analyst can change the title, the description and the severity.

        The permission is checked first (404 if the user cannot edit it), and only then the values.
        Everything comes from the browser, so the severity is checked here and the rest in Incident.edit.

        Raises:
            AccessDeniedError: If the user cannot edit this incident (also when it is closed)
            LookupError: If the incident does not exist
            ValueError: If a value is not valid
        """
        incident = self.get_incident(user, incident_id, EDIT_INCIDENT)

        severity_id = self._parse_severity(severity)
        incident.edit(title, description, severity_id)
        return self.incident_repo.update_details(incident.id, incident)

    def close_incident(self, user: User, incident_id: UUID):
        """Only the assigned analyst can close the ticket."""
        incident = self.get_incident(user, incident_id, CLOSE_INCIDENT)
        incident.close()
        return self.incident_repo.update(incident.id, incident)
