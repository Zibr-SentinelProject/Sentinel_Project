from datetime import datetime
from pathlib import Path
from uuid import UUID

from app.models.attachment import Attachment
from app.models.incident import MAX_SOURCE_URL_LENGTH, Incident
from app.models.user import User
from app.utils.file_info import describe_file
from app.utils.security import ALLOWED_TYPES, is_web_url, validate_attachment
from app.services.authorization import (
    ASSIGN_INCIDENT,
    BE_ASSIGNEE,
    CLOSE_INCIDENT,
    DOWNLOAD_ATTACHMENT,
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

    # Values a form or the url may send. They are the ids of the con_severity and con_state tables.
    ALLOWED_SEVERITIES = (Incident.LOW, Incident.MEDIUM, Incident.HIGH, Incident.CRITICAL)
    ALLOWED_STATES = (Incident.OPEN, Incident.PENDING, Incident.CLOSED)

    def __init__(self, incident_repo, user_service):
        """Creates the service.

        Args:
            incident_repo (IncidentRepository): Used to save and read the incidents
            user_service (UserService): Used to load the user an incident is assigned to
        """
        self.incident_repo = incident_repo
        self.user_service = user_service

    def create_incident(self, user: User, title: str, description: str, severity, source_url: str = None,
                        files: list = None):
        """Creates an incident owned by the user, with an optional source link and attachments.

        All input is validated before anything is saved. Attachments can only be added here.

        Args:
            files (list, optional): (filename, content) tuples.

        Raises:
            ValueError: If a field or a file is invalid.

        Returns:
            Incident: The saved incident.
        """
        severity_id = self._parse_severity(severity)
        title, description = Incident.clean_text(title, description)
        # A bad link stops here: it is never saved or visited.
        source_url = self._parse_source_url(source_url)
        incident = Incident(user.id, title, description, severity_id)
        files = files or []
        incident.attachments = self._build_attachments(user, incident, files)
        if source_url:
            incident.source_url = source_url
            incident.source_title = fetch_page_title(source_url)

        try:
            # The files and the attachments are in the same order: number 0 goes with number 0, and so on.
            for number in range(len(files)):
                attachment = incident.attachments[number]
                content = files[number][1]  # each file is (name, content)
                attachment.save_file(content)
                # Only after saving: `file` reads it from its internal path.
                attachment.file_info = describe_file(attachment)
            return self.incident_repo.create(incident)
        except Exception:
            # If something could not be saved, we don't leave any file orphaned.
            # remove_file does nothing for the files that were never written.
            for attachment in incident.attachments:
                attachment.remove_file()
            raise

    def _parse_source_url(self, value: str):
        """Validates the optional source link.

        Raises:
            ValueError: If it exceeds MAX_SOURCE_URL_LENGTH or is not an http/https URL.

        Returns:
            str: The URL without surrounding spaces, or None if empty.
        """
        url = (value or "").strip()
        if not url:
            return None
        if len(url) > MAX_SOURCE_URL_LENGTH:
            raise ValueError(f"The source link must be at most {MAX_SOURCE_URL_LENGTH} characters")
        if not is_web_url(url):
            raise ValueError("The source link must start with http:// or https://")
        return url

    def _build_attachments(self, user: User, incident: Incident, files: list) -> list:
        """Validates the files and builds their Attachment objects, without writing to disk.

        Raises:
            ValueError: If there are too many files or one of them is invalid.

        Returns:
            list: One Attachment per file, in the same order.
        """
        if len(files) > Attachment.MAX_ATTACHMENTS:
            raise ValueError(f"You can attach at most {Attachment.MAX_ATTACHMENTS} files")

        attachments = []
        # position counts 1, 2, 3... to say which file failed when its name cannot be shown.
        for position, (filename, content) in enumerate(files, start=1):
            attachment = self._check_file(user, incident, position, filename, content)
            attachments.append(attachment)
        return attachments

    def _check_file(self, user: User, incident: Incident, position: int, filename: str, content: bytes):
        """Validates one file: name, size, extension and content.

        Raises:
            ValueError: On the first rule that fails, with the file and the reason.

        Returns:
            Attachment: The attachment of the valid file.
        """
        # 1. The name, without folders
        name = Attachment.clean_filename(filename)
        if not Attachment.is_valid_name(name):
            raise ValueError(f"File {position}: the name is empty, too long or has invalid characters")

        # 2. The size
        if len(content) == 0:
            raise ValueError(f'"{name}": the file is empty')
        if len(content) > Attachment.MAX_FILE_SIZE:
            max_size_mb = Attachment.MAX_FILE_SIZE // (1024 * 1024)
            raise ValueError(f'"{name}": the file is bigger than {max_size_mb} MB')

        # 3. The extension must be in the list of allowed ones
        extension = Path(name).suffix.lower().lstrip(".")
        if extension not in ALLOWED_TYPES:
            allowed = ", ".join(ALLOWED_TYPES)
            raise ValueError(f'"{name}": this type of file is not allowed (allowed: {allowed})')

        # 4. The content must be what the extension says. The type never comes from the browser.
        filetype = validate_attachment(name, content)
        if filetype is None:
            raise ValueError(f'"{name}": the content does not match the extension')

        # The uploader is the logged-in user, never a value sent by the browser.
        return Attachment(incident.id, name, filetype, len(content), uploader_id=user.id)

    def list_incidents(self, user: User, text: str = None, severity: str = None, state: str = None,
                       date_from: str = None, date_to: str = None, sort: str = None, direction: str = None):
        """Searches the incidents the user is allowed to list.

        Users with LIST_ALL_INCIDENTS get all incidents; the rest only their own.
        The repository validates sort and direction.

        Args:
            user (User): The authenticated user.
            text (str, optional): Substring searched in the title and the description.
            severity (str, optional): Severity id from the query string.
            state (str, optional): State id from the query string.
            date_from (str, optional): Start date, inclusive (YYYY-MM-DD).
            date_to (str, optional): End date, inclusive (YYYY-MM-DD).
            sort (str, optional): date, severity or title.
            direction (str, optional): ASC or DESC.

        Returns:
            list: The matching incidents, or an empty list if a filter is invalid.
        """
        require(user, LIST_INCIDENTS)

        # user_id is the filter "created by". It goes in the query, so the tickets of other people
        # are never loaded.
        if authorize(user, LIST_ALL_INCIDENTS):
            user_id = None      # no filter: the tickets of everyone (analysts and admins)
        else:
            user_id = user.id   # only their own tickets (employees)

        try:
            severity_id = self._parse_choice(severity, self.ALLOWED_SEVERITIES)
            state_id = self._parse_choice(state, self.ALLOWED_STATES)
            start_date = self._parse_date(date_from)
            end_date = self._parse_date(date_to)
        except ValueError:
            # A filter that is not valid cannot match anything.
            return []

        return self.incident_repo.search(
            user_id=user_id, text=text or None, severity=severity_id, state=state_id,
            date_from=start_date, date_to=end_date, sort=sort, direction=direction,
        )

    def _parse_severity(self, value) -> int:
        """Validates the severity sent by a form.

        Args:
            value: Raw form value.

        Raises:
            ValueError: If it is missing, not an integer or not an allowed id.

        Returns:
            int: The severity id.
        """
        try:
            severity_id = int(value)
        except (TypeError, ValueError):
            raise ValueError("Invalid severity") from None
        if severity_id not in self.ALLOWED_SEVERITIES:
            raise ValueError("Invalid severity")
        return severity_id

    def _parse_choice(self, value: str, allowed: tuple):
        """Parses an optional filter against the allowed ids.

        Raises:
            ValueError: If it is not an integer or not allowed.

        Returns:
            int: The id, or None if the filter was not sent.
        """
        if not value:
            return None                     # the filter was not sent
        number = int(value)                 # raises ValueError if it is not a number
        if number not in allowed:
            raise ValueError("Invalid filter")
        return number

    def _parse_date(self, value: str):
        """Parses an optional date in YYYY-MM-DD format.

        Raises:
            ValueError: If the format or the date is invalid.

        Returns:
            date: The parsed date, or None if it was not sent.
        """
        if not value:
            return None
        return datetime.strptime(value, "%Y-%m-%d").date()

    def get_attachment(self, user: User, attachment_id: UUID):
        """Returns an attachment if the user is authorized to download it.

        Raises:
            LookupError: If the attachment or its incident does not exist.
            AccessDeniedError: If the download is denied (404, same response as not found).

        Returns:
            Attachment: The attachment.
        """
        attachment = self.incident_repo.get_attachment(attachment_id)
        if attachment is None:
            raise LookupError("Attachment not found")
        self.get_incident(user, attachment.incident_id, DOWNLOAD_ATTACHMENT)
        return attachment

    def get_incident(self, user: User, incident_id: UUID, action: str = VIEW_INCIDENT):
        """Loads an incident and authorizes the action on it. Services load incidents only through here.

        Args:
            user (User): The authenticated user.
            incident_id (UUID): The incident id.
            action (str): An action constant of app.services.authorization.

        Raises:
            LookupError: If the incident does not exist.
            AccessDeniedError: If the action is denied (404, same response as not found).

        Returns:
            Incident: The incident.
        """
        incident = self.incident_repo.get_by_id(incident_id)
        if incident is None:
            raise LookupError("Incident not found")
        require(user, action, incident)
        return incident

    def assign_incident(self, user: User, incident_id: UUID, analyst_id: UUID):
        """Assigns an incident to an analyst, authorizing both the assigner and the assignee.

        Raises:
            AccessDeniedError: If the user may not assign this incident.
            LookupError: If the incident or the assignee does not exist.
            ValueError: If the assignee cannot receive this incident or it is closed.
        """
        incident = self.get_incident(user, incident_id, ASSIGN_INCIDENT)
        assignee = self.user_service.get_user(analyst_id)
        if not authorize(assignee, BE_ASSIGNEE):
            raise ValueError("This user cannot be assigned incidents")
        incident.assign(analyst_id)
        return self.incident_repo.update(incident.id, incident)

    def edit_incident(self, user: User, incident_id: UUID, title: str, description: str, severity: str):
        """Updates title, description and severity. Authorization is checked before the values.

        Raises:
            AccessDeniedError: If the user may not edit it, including closed incidents.
            LookupError: If the incident does not exist.
            ValueError: If a value is invalid.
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
