"""R2, forms: remove the defences of login and of the output of the pages. Run from the project root."""
import sys

from neg_generic import run

LOGIN_OLD = '''        query = "SELECT id, name, email, password, role FROM user WHERE email = %s"
        with self.db_connection.cursor(DictCursor) as cursor:
            cursor.execute(query, (email,))
'''
LOGIN_NEW = '''        query = f"SELECT id, name, email, password, role FROM user WHERE email = '{email}'"
        with self.db_connection.cursor(DictCursor) as cursor:
            cursor.execute(query)
'''

CONTROLS = [
    ("NC-3", "the login query is built with the email",
     [("app/repositories/user_repo.py", LOGIN_OLD, LOGIN_NEW)],
     ["tests/security/test_r2_forms.py::test_a_login_bypass_in_the_email_does_not_log_in",
      "tests/security/test_attack_gaps.py::test_a_bypass_aimed_at_a_real_account_does_not_log_in"]),
    ("NC-4", "comments are shown as HTML (the safe filter)",
     [("app/templates/incident.html", "<p>{{ comment.content }}</p>", "<p>{{ comment.content|safe }}</p>")],
     ["tests/functional/test_app.py::test_a_comment_with_html_is_shown_as_text_and_never_runs"]),
]

if __name__ == "__main__":
    sys.exit(run(CONTROLS))
