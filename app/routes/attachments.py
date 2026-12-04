from flask import Blueprint, redirect, send_from_directory

from app.models.attachment import Attachment
from app.routes.common import current_user
from app.services.factory import get_incident_service

attachments_bp = Blueprint("attachments", __name__)


@attachments_bp.get("/attachments/<uuid:attachment_id>")
def download_attachment(attachment_id):
    """Downloads an attachment by its id. Requires login and permission on its incident.

    Args:
        attachment_id (UUID): The attachment id, from the URL.

    Raises:
        LookupError: If the attachment does not exist.
        NotFound: If its file is missing on disk.

    Returns:
        Response: The file, under its original name.
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    # The service checks that the user can download the files of the incident this file belongs to.
    attachment = get_incident_service().get_attachment(user, attachment_id)
    # send_from_directory only serves files inside the folder, and answers 404 if the file is missing.
    # resolve() gives the full path: Flask would look for a relative one inside app/.
    response = send_from_directory(
        Attachment.folder().resolve(),
        attachment.stored_name,
        as_attachment=True,  # opening the URL downloads the file instead of showing it
        download_name=attachment.filename,
        # Fixed type, not guessed from the user's file name: the browser never renders or runs it.
        mimetype="application/octet-stream",
    )
    # The browser must trust the Content-Type and never guess the type from the content.
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
