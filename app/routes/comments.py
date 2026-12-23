from flask import Blueprint, make_response, redirect, render_template, request

from app.routes.common import current_user
from app.services.factory import get_comment_service
from app.utils.rate_limit import limiter

comments_bp = Blueprint("comments", __name__)


@comments_bp.post("/incidents/<uuid:incident_id>/comments")
def add_comment(incident_id):
    """Adds a comment to an incident using the form. If the user is not logged in, it goes to the login.

    Args:
        incident_id (UUID): The incident, taken from the url

    Returns:
        redirect: Goes back to the page of the incident
    """
    user = current_user()
    if user is None:
        return redirect("/login")

    retry_after = limiter.check(f"comment-user:{user.id}", 10, 60)
    if retry_after:
        response = make_response(render_template(
            "error.html", title="Posting temporarily limited",
            message=f"You have posted several comments recently. Try again in about {retry_after} seconds.",
        ), 429)
        response.headers["Retry-After"] = str(retry_after)
        return response

    content = request.form.get("content")
    get_comment_service().add_comment(user, incident_id, content)
    return redirect(f"/incidents/{incident_id}")
