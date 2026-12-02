from flask import Blueprint, redirect, send_file

from app.routes.common import current_user
from app.services.factory import get_incident_service

attachments_bp = Blueprint("attachments", __name__)


@attachments_bp.get("/attachments/<uuid:attachment_id>")
def download_attachment(attachment_id):
    """Downloads one file, found by its id in the database. If the user is not logged in, it goes to the login.

    Args:
        attachment_id (UUID): The attachment, taken from the url

    Raises:
        LookupError: If the file does not exist (in the database or on disk)

    Returns:
        file: The file, with its original name
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    # The service checks that the user can download the files of the incident this file belongs to.
    attachment = get_incident_service().get_attachment(user, attachment_id)
    if not attachment.path.is_file():
        raise LookupError("Attachment not found")
    # send_file resolves relative paths from the app folder, not from where it was launched; hence resolve().
    response = send_file(
        attachment.path.resolve(),
        as_attachment=True,  # opening the URL downloads the file instead of showing it
        download_name=attachment.filename,
        # Fixed type, not guessed from the user's file name: the browser never renders or runs it.
        mimetype="application/octet-stream",
    )
    # The browser must trust the Content-Type and never guess the type from the content.
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
