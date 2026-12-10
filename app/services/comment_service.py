from uuid import UUID

from app.models.comment import MAX_COMMENT_LENGTH, Comment
from app.models.user import User
from app.services.authorization import COMMENT_INCIDENT


class CommentService:
    """Rules for the comments of an incident."""

    def __init__(self, comment_repo, incident_service):
        """Creates the service.

        Args:
            comment_repo (CommentRepository): Used to save and read the comments
            incident_service (IncidentService): Used to check what the user can do with the incident
        """
        self.comment_repo = comment_repo
        self.incident_service = incident_service

    def add_comment(self, user: User, incident_id: UUID, content: str):
        """Adds a comment to an incident. Requires COMMENT_INCIDENT (creator or assigned analyst).

        Args:
            user (User): The author.
            incident_id (UUID): The incident id.
            content (str): The comment text.

        Raises:
            AccessDeniedError: If denied (404, same response as not found).
            ValueError: If the content is empty or exceeds MAX_COMMENT_LENGTH.

        Returns:
            Comment: The saved comment.
        """
        incident = self.incident_service.get_incident(user, incident_id, COMMENT_INCIDENT)
        if len(content or "") > MAX_COMMENT_LENGTH:
            raise ValueError(f"The comment must be at most {MAX_COMMENT_LENGTH} characters")
        if content.count(" ") == len(content):
            raise ValueError(f"The comment must have text")
        comment = Comment(content, user.id, incident.id)
        created_comment = self.comment_repo.create(comment)
        return created_comment

    def list_comments(self, user: User, incident_id: UUID):
        """Returns the comments of an incident. Requires VIEW_INCIDENT.

        Args:
            user (User): The authenticated user.
            incident_id (UUID): The incident id.

        Returns:
            list: The comments, oldest first.
        """
        # get_incident already checks that the user can view the ticket.
        incident = self.incident_service.get_incident(user, incident_id)
        comments = self.comment_repo.get_all_by_incident(incident.id)
        return comments
