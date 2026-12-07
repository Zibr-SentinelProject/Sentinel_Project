"""Not tied to one requirement: who may see what, errors of the database, and the weaknesses that are still open.

Lines marked OPEN are risks the project documents as not fixed (README, "Known risks"); they do not fail the script.
Run from the project root (needs Docker):  python docs/phase3/attacks/attack_generic.py
"""
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from common import Client, Report, target

LEAKS = ("Traceback", "pymysql", "SELECT ", "INSERT ", "'sentinel.", "doesn't exist", "/Users/")
visits = []


class Listener(BaseHTTPRequestHandler):
    """A web server of this machine that plays an internal address."""

    def do_GET(self):  # noqa: N802
        visits.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<title>INTERNAL-TITLE</title>")

    def log_message(self, *arguments):
        pass


def main():
    report = Report("Generic")
    listener = ThreadingHTTPServer(("127.0.0.1", 5067), Listener)
    threading.Thread(target=listener.serve_forever, daemon=True).start()
    with target() as t:
        incident = f"/incidents/{t.incident}"
        analyst = str(t.sql("SELECT id FROM user WHERE email = 'analyst@example.com'")[0][0])
        refused = [("detail", "get", incident, None), ("edit form", "get", incident + "/edit", None),
                   ("download", "get", f"/attachments/{t.attachment}", None),
                   ("comment", "post", incident + "/comments", {"content": "intruder"}),
                   ("close", "post", incident + "/close", {}),
                   ("assign", "post", incident + "/assign", {"analyst_id": analyst})]
        for name, method, path, data in refused:
            reply = t.user2.get(path) if method == "get" else t.user2.post(path, data)
            report.check(f"another employee: {name}", reply.status == 404 and "USER1-SECRET" not in reply.text,
                         f"HTTP {reply.status}")
        report.check("nobody logged in is sent to the login", Client().get(incident).status == 302)
        report.check("an employee cannot list the users", t.user1.get("/users").status == 403)

        # The detail of the database error must not reach the page.
        login = {"email": "user1@example.com", "password": "x"}
        for table, client, send in (("incident", t.user1, lambda c: c.get("/incidents")),
                                    ("comment", t.user1, lambda c: c.get(incident)),
                                    ("user", Client(), lambda c: c.post("/login", login))):
            t.sql(f"RENAME TABLE {table} TO {table}_gone")
            try:
                reply = send(client)
            finally:
                t.sql(f"RENAME TABLE {table}_gone TO {table}")
            found = [word for word in LEAKS if word in reply.text]
            report.check(f"database error ({table} table missing) shows a generic page", not found,
                         f"HTTP {reply.status}, detail words in the page: {found}")

        # Open risks.
        t.create(t.user1, "link", source_url="http://127.0.0.1:5067/admin")
        report.known_open("SSRF: the server requests an address of its own machine", "/admin" in visits)
        before = t.count("incident")
        t.user1.post("/incidents/new", {"title": "csrf", "description": "d", "severity": "1"},
                     {"Origin": "http://attacker.example"})
        report.known_open("CSRF: a form from another site is accepted (no token)", t.count("incident") > before)
        statuses = {Client().post("/login", {"email": "user1@example.com", "password": f"wrong{n}"}).status
                    for n in range(30)}
        report.known_open("no limit of login attempts", statuses == {401}, "30 wrong passwords, all answered 401")
        page = Client().get("/login")
        missing = [name for name in ("Content-Security-Policy", "X-Frame-Options", "Strict-Transport-Security")
                   if page.header(name) is None]
        report.known_open("security headers are missing", bool(missing), ", ".join(missing))
        copy = Client()
        copy.post("/login", {"email": "user1@example.com", "password": "secret123"})
        thief = Client()
        thief.cookies = dict(copy.cookies)
        copy.post("/logout")
        report.known_open("a session cookie copied before logout still works", thief.logged_in())
        taken = Client().post("/register", {"name": "n", "email": "user1@example.com", "password": "secret123"})
        report.known_open("register tells if an email already exists", "already registered" in taken.text)
    listener.shutdown()
    return report.finish()


if __name__ == "__main__":
    sys.exit(main())
