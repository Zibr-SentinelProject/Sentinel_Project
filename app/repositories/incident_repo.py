import logging
from datetime import date, timedelta
from uuid import UUID

from pymysql import MySQLError
from pymysql.cursors import DictCursor

from app.repositories.abc_repo import RepositoryABC, RepositoryError
from app.models.attachment import Attachment
from app.models.incident import Incident

logger = logging.getLogger(__name__)

# Whitelists for ORDER BY. The browser sends the key (left); only the column (right) reaches the SQL.
SORT_COLUMNS = {"date": "i.open_date", "severity": "i.severity_id", "title": "i.title"}
SORT_DIRECTIONS = ("ASC", "DESC")
DEFAULT_SORT = "date"
DEFAULT_DIRECTION = "DESC"

# Escape character for LIKE. It is not a backslash, because MariaDB also treats it as an escape in strings.
LIKE_ESCAPE = "!"


def escape_like(text: str) -> str:
    """Makes the characters that have a meaning in LIKE (! % _) be searched as plain text.

    Args:
        text (str): What the user typed

    Returns:
        str: The same text, with each special character preceded by the escape character
    """
    escaped = text.replace(LIKE_ESCAPE, LIKE_ESCAPE + LIKE_ESCAPE)
    escaped = escaped.replace("%", LIKE_ESCAPE + "%")
    escaped = escaped.replace("_", LIKE_ESCAPE + "_")
    return escaped


class IncidentRepository (RepositoryABC):
    """Saves and reads the incidents (and their attachment) in the database.

    Args:
        RepositoryABC (class): It inherits the methods of the parent class
    """

    def _row_to_incident(self,row: dict) -> Incident:
        """Turns a database row into an Incident.

        Args:
            row (dict): The row of the incident table, joined with the names of the user, analyst,
                severity and state

        Returns:
            Incident: The incident built from the row
        """
        # analyst_id is NULL while the ticket has no assigned analyst.
        analyst_id = None
        if row["analyst_id"]:
            analyst_id = UUID(str(row["analyst_id"]))

        return Incident(
            id=UUID(str(row["id"])),
            user_id=UUID(str(row["user_id"])),
            analyst_id=analyst_id,
            user_name=row.get("user_name"),
            analyst_name=row.get("analyst_name"),
            source_url=row.get("source_url"),
            source_title=row.get("source_title"),
            title=row["title"],
            description=row["description"],
            severity=row["severity_id"],
            state=row["state_id"],
            open_date=row["open_date"],
            close_date=row["close_date"],
        )

    def create(self, incident: Incident):
        """Saves an incident in the database. If it has an attachment, it is saved too.

        Args:
            incident (Incident): The incident to save

        Returns:
            incident (Incident): The incident saved
        """
        query = (
            "INSERT INTO incident (id, user_id, title, description, severity_id, state_id, open_date, close_date, "
            "analyst_id, source_url, source_title) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
        )
        try:
            with self.db_connection.cursor() as cursor:
                cursor.execute(query, (
                    incident.id, incident.user_id, incident.title, incident.description,
                    incident.severity, incident.state,
                    incident.open_date, incident.close_date,
                    # analyst_id can be None (not assigned yet), and the database accepts it as NULL.
                    incident.analyst_id,
                    incident.source_url, incident.source_title,
                ))
                # The attachments go in the same transaction: either every row is saved or none.
                for attachment in incident.attachments:
                    cursor.execute(
                        "INSERT INTO attachment (id, incident_id, filename, filetype, filesize, stored_name, "
                        "file_info, uploader_id, uploaded_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                        (attachment.id, incident.id, attachment.filename,
                         attachment.filetype, attachment.filesize, attachment.stored_name,
                         attachment.file_info, attachment.uploader_id, attachment.uploaded_at),
                    )
            self.db_connection.commit()
            return incident
        except MySQLError as e:
            print(f"Error inserting incident: {e}")
            self.db_connection.rollback()
            raise

    def get_all(self):
        """Gets all the incidents from the database.

        Returns:
            incidents (List): All the incidents
        """
        query = (
            "SELECT i.id, i.user_id, i.analyst_id, i.title, i.description, i.severity_id, s.name AS severity_name, "
            "i.state_id, st.name AS state_name, i.open_date, i.close_date, u.name AS user_name, "
            "u.email AS user_email, a.name AS analyst_name, a.email AS analyst_email, "
            "i.source_url, i.source_title "
            "FROM incident i INNER JOIN user u ON u.id = i.user_id LEFT JOIN user a ON a.id = i.analyst_id "
            "INNER JOIN con_severity s ON s.id = i.severity_id INNER JOIN con_state st ON st.id = i.state_id "
            "ORDER BY i.open_date DESC"
        )
        with self.db_connection.cursor(DictCursor) as cursor:
            cursor.execute(query)
            results = cursor.fetchall()
        incidents = []
        for result in results:
            one_incident = self._row_to_incident(result)
            incidents.append(one_incident)
        return incidents

    def search(self, user_id: UUID = None, text: str = None, severity: int = None, state: int = None,
               date_from=None, date_to=None, sort: str = DEFAULT_SORT, direction: str = DEFAULT_DIRECTION):
        """Gets the incidents that match every filter given. A filter that is None is not applied.

        Every value goes in as a parameter (%s). The only pieces of text that are part of the SQL are
        the column and the direction of the ORDER BY, and they come from the whitelists above.

        Args:
            user_id (UUID, optional): Only the incidents created by this user
            text (str, optional): Text searched in the title and in the description
            severity (int, optional): The severity id
            state (int, optional): The state id
            date_from (date, optional): Opened on this day or later
            date_to (date, optional): Opened on this day or earlier
            sort (str, optional): date, severity or title. Anything else becomes date.
            direction (str, optional): ASC or DESC. Anything else becomes DESC.

        Raises:
            RepositoryError: If the query fails (the detail is only written in the log)

        Returns:
            incidents (List): The incidents found
        """
        conditions = []
        params = []

        if user_id is not None:
            conditions.append("i.user_id = %s")
            params.append(user_id)
        if text:
            pattern = "%" + escape_like(text) + "%"
            conditions.append(
                f"(i.title LIKE %s ESCAPE '{LIKE_ESCAPE}' OR i.description LIKE %s ESCAPE '{LIKE_ESCAPE}')"
            )
            params.append(pattern)
            params.append(pattern)
        if severity is not None:
            conditions.append("i.severity_id = %s")
            params.append(severity)
        if state is not None:
            conditions.append("i.state_id = %s")
            params.append(state)
        if date_from is not None:
            conditions.append("i.open_date >= %s")
            params.append(date_from)
        # The last possible date (9999-12-31) has no next day, and as an upper limit it filters nothing.
        if date_to is not None and date_to < date.max:
            # open_date has a time, so "up to that day" means "before the start of the next day".
            conditions.append("i.open_date < %s")
            params.append(date_to + timedelta(days=1))

        sort_column = SORT_COLUMNS.get(sort, SORT_COLUMNS[DEFAULT_SORT])
        sort_direction = direction if direction in SORT_DIRECTIONS else DEFAULT_DIRECTION

        query = (
            "SELECT i.id, i.user_id, i.analyst_id, i.title, i.description, i.severity_id, s.name AS severity_name, "
            "i.state_id, st.name AS state_name, i.open_date, i.close_date, u.name AS user_name, "
            "u.email AS user_email, a.name AS analyst_name, a.email AS analyst_email, "
            "i.source_url, i.source_title "
            "FROM incident i INNER JOIN user u ON u.id = i.user_id LEFT JOIN user a ON a.id = i.analyst_id "
            "INNER JOIN con_severity s ON s.id = i.severity_id INNER JOIN con_state st ON st.id = i.state_id"
        )
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        # Same order every time for equal values, so the list does not jump between requests.
        query += f" ORDER BY {sort_column} {sort_direction}, i.id"

        try:
            with self.db_connection.cursor(DictCursor) as cursor:
                cursor.execute(query, tuple(params))
                results = cursor.fetchall()
        except MySQLError as error:
            # The detail (query, server message) stays in the log; the caller only gets a generic error.
            logger.exception("Error searching incidents")
            raise RepositoryError("The incidents could not be loaded") from error
        return [self._row_to_incident(result) for result in results]

    def get_by_id(self, incident_id: UUID):
        """Gets one incident by its UUID, with its attachment.

        Args:
            incident_id (UUID): The UUID of the incident

        Returns:
            incident (Incident): The incident, or None if it does not exist
        """
        query = (
            "SELECT i.id, i.user_id, i.analyst_id, i.title, i.description, i.severity_id, s.name AS severity_name, "
            "i.state_id, st.name AS state_name, i.open_date, i.close_date, u.name AS user_name, "
            "u.email AS user_email, a.name AS analyst_name, a.email AS analyst_email, "
            "i.source_url, i.source_title "
            "FROM incident i INNER JOIN user u ON u.id = i.user_id LEFT JOIN user a ON a.id = i.analyst_id "
            "INNER JOIN con_severity s ON s.id = i.severity_id INNER JOIN con_state st ON st.id = i.state_id "
            "WHERE i.id = %s"
        )
        with self.db_connection.cursor(DictCursor) as cursor:
            cursor.execute(query, (incident_id,))
            result = cursor.fetchone()
        if result is None:
            return None

        incident = self._row_to_incident(result)
        incident.attachments = self._get_attachments(incident.id)
        return incident

    # --- Attachments ---
    # They live here because they are saved together with their incident (see create).
    # _get_attachments gives ALL the files of one incident (for its page), and
    # get_attachment gives ONE file by its own id (to download it).

    def _get_attachments(self, incident_id: UUID):
        """Gets the files of an incident.

        Args:
            incident_id (UUID): The UUID of the incident

        Returns:
            attachments (List): The files, or [] if the incident has none
        """
        query = (
            "SELECT a.id, a.incident_id, a.filename, a.filetype, a.filesize, a.stored_name, "
            "a.file_info, a.uploader_id, a.uploaded_at, u.name AS uploader_name "
            "FROM attachment a INNER JOIN user u ON u.id = a.uploader_id "
            "WHERE a.incident_id = %s ORDER BY a.uploaded_at, a.filename"
        )
        with self.db_connection.cursor(DictCursor) as cursor:
            cursor.execute(query, (incident_id,))
            rows = cursor.fetchall()
        return [self._row_to_attachment(row) for row in rows]

    def get_attachment(self, attachment_id: UUID):
        """Gets one file by its own id. It does not check permissions: the service does.

        Args:
            attachment_id (UUID): The UUID of the attachment

        Returns:
            attachment (Attachment): The file, or None if it does not exist
        """
        query = (
            "SELECT a.id, a.incident_id, a.filename, a.filetype, a.filesize, a.stored_name, "
            "a.file_info, a.uploader_id, a.uploaded_at, u.name AS uploader_name "
            "FROM attachment a INNER JOIN user u ON u.id = a.uploader_id "
            "WHERE a.id = %s"
        )
        with self.db_connection.cursor(DictCursor) as cursor:
            cursor.execute(query, (attachment_id,))
            row = cursor.fetchone()
        if row is None:
            return None
        return self._row_to_attachment(row)

    def _row_to_attachment(self, row: dict) -> Attachment:
        """Turns a database row into an Attachment."""
        return Attachment(
            id=UUID(str(row["id"])),
            incident_id=UUID(str(row["incident_id"])),
            filename=row["filename"],
            filetype=row["filetype"],
            filesize=row["filesize"],
            stored_name=row["stored_name"],
            uploader_id=UUID(str(row["uploader_id"])),
            uploaded_at=row["uploaded_at"],
            uploader_name=row["uploader_name"],
            file_info=row["file_info"],
        )

    def get_by_user(self, user_id: UUID):
        """Gets all the incidents created by a user.

        Args:
            user_id (UUID): The UUID of the user who created the incidents

        Returns:
            incidents (List): The incidents of that user, from newest to oldest
        """
        query = (
            "SELECT i.id, i.user_id, i.analyst_id, i.title, i.description, i.severity_id, s.name AS severity_name, "
            "i.state_id, st.name AS state_name, i.open_date, i.close_date, u.name AS user_name, "
            "u.email AS user_email, a.name AS analyst_name, a.email AS analyst_email, "
            "i.source_url, i.source_title "
            "FROM incident i INNER JOIN user u ON u.id = i.user_id LEFT JOIN user a ON a.id = i.analyst_id "
            "INNER JOIN con_severity s ON s.id = i.severity_id INNER JOIN con_state st ON st.id = i.state_id "
            "WHERE i.user_id = %s ORDER BY i.open_date DESC"
        )
        with self.db_connection.cursor(DictCursor) as cursor:
            cursor.execute(query, (user_id,))
            results = cursor.fetchall()
        return [self._row_to_incident(result) for result in results]

    def update(self, id: UUID, incident: Incident):
        """Updates the severity, state, analyst and close date of an incident.

        Args:
            id (UUID): The UUID of the incident to update
            incident (Incident): The incident with the new values

        Returns:
            incident (Incident): The incident updated
        """
        query = (
            "UPDATE incident SET severity_id = %s, state_id = %s, analyst_id = %s, close_date = %s WHERE id = %s"
        )
        try:
            with self.db_connection.cursor() as cursor:
                cursor.execute(query, (
                    incident.severity, incident.state,
                    incident.analyst_id, incident.close_date,
                    id,
                ))
            self.db_connection.commit()
            return incident
        except MySQLError as e:
            print(f"Error editing incident: {e}")
            self.db_connection.rollback()
            raise

    def update_details(self, id: UUID, incident: Incident):
        """Saves the title, the description and the severity of an incident (the rest does not change).

        Args:
            id (UUID): The UUID of the incident to update
            incident (Incident): The incident with the new values

        Returns:
            incident (Incident): The incident updated
        """
        query = "UPDATE incident SET title = %s, description = %s, severity_id = %s WHERE id = %s"
        try:
            with self.db_connection.cursor() as cursor:
                cursor.execute(query, (incident.title, incident.description, incident.severity, id))
            self.db_connection.commit()
            return incident
        except MySQLError:
            logger.exception("Error editing incident")
            self.db_connection.rollback()
            raise

    def delete(self, id: UUID):
        """Deletes an incident.

        Args:
            id (UUID): The UUID of the incident to delete

        Returns:
            deleted (bool): True if the incident was deleted, False if it did not exist
        """
        query = "DELETE FROM incident WHERE id = %s"
        try:
            with self.db_connection.cursor() as cursor:
                cursor.execute(query, (id,))
                # rowcount = deleted rows
                deleted = cursor.rowcount > 0
            self.db_connection.commit()
            return deleted
        except MySQLError as e:
            print(f"Error deleting incident: {e}")
            self.db_connection.rollback()
            raise
