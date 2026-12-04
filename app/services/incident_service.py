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
        """Any logged-in user can create it; it is registered under their name as the creator.
        If it has a source link, the server visits it to store the page title.
        If it comes with files, ALL of them are checked first and only then saved together with the ticket
        (the only moment files can be attached). Their type comes from the check, never from the browser.

        Args:
            files (list, optional): One (filename, content) pair for each file

        Raises:
            ValueError: If the severity, the title, the description, the source link or one of the files
                is not valid (the message says which one and why). Then nothing is saved.
        """
        severity_id = self._parse_severity(severity)
        title, description = Incident.clean_text(title, description)
        # Checked before the server visits it.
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
        """Checks the optional link of a new incident.

        Raises:
            ValueError: If it is too long or it is not an http:// or https:// link

        Returns:
            str: The link, or None if it was not sent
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
        """Checks every file and creates its Attachment. Nothing is written to disk here.

        Raises:
            ValueError: With the first file that fails and the reason

        Returns:
            list: One Attachment for each file, in the same order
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
        """Checks one file, one rule after another. The first rule that fails stops everything.

        Raises:
            ValueError: With the file and the reason

        Returns:
            Attachment: The attachment of a file that passed every rule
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

        Raises:
            ValueError: If it is not a number or not one of the allowed ids

        Returns:
            None if the filter was not sent, otherwise the id
        """
        if not value:
            return None                     # the filter was not sent
        number = int(value)                 # raises ValueError if it is not a number
        if number not in allowed:
            raise ValueError("Invalid filter")
        return number

    def _parse_date(self, value: str):
        """Turns a date of the url (YYYY-MM-DD) into a date.

        Raises:
            ValueError: If it does not have that format or the date does not exist

        Returns:
            None if the date was not sent, otherwise the date
        """
        if not value:
            return None
        return datetime.strptime(value, "%Y-%m-%d").date()

    def get_attachment(self, user: User, attachment_id: UUID):
        """Loads one file by its id, only if the user can download the files of its incident.

        A file that does not exist and a file of an incident the user may not see give the same
        answer (404), so nobody can find out which files exist.

        Raises:
            LookupError: If the file does not exist
            AccessDeniedError: If the user cannot download it

        Returns:
            attachment (Attachment): The file found
        """
        attachment = self.incident_repo.get_attachment(attachment_id)
        if attachment is None:
            raise LookupError("Attachment not found")
        self.get_incident(user, attachment.incident_id, DOWNLOAD_ATTACHMENT)
        return attachment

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
