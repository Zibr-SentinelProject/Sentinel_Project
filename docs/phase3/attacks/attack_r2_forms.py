"""R2, forms: login bypass, SQL stored as text, XSS, quotes and emoji, and who may edit. Real MariaDB.

Run from the project root (needs Docker):  python docs/phase3/attacks/attack_r2_forms.py
"""
import sys

from common import Client, Report, target

BYPASS = ["admin'--", "' OR '1'='1", "admin' #", "analyst@example.com' -- ", "' OR 1=1 LIMIT 1 -- "]
SQL = "x'); DROP TABLE user; --"
XSS = '"><script>window.__xss=1</script><img src=x onerror="window.__xss=1">'
TEXT = "O'Brien \"quoted\" áéíñü 😀"


def main():
    report = Report("R2 forms")
    with target() as t:
        for payload in BYPASS:
            client = Client()
            reply = client.post("/login", {"email": payload, "password": "whatever1"})
            report.check(f"login bypass in the email: {payload}", reply.status == 401 and not client.logged_in(),
                         f"HTTP {reply.status}")
        client = Client()
        reply = client.post("/login", {"email": "user1@example.com", "password": "' OR '1'='1"})
        report.check("login bypass in the password", reply.status == 401 and not client.logged_in(),
                     f"HTTP {reply.status}")

        # SQL in the fields is saved as plain text and no table is touched.
        t.register(SQL, "x'--@example.com")
        _, incident = t.create(t.user1, SQL, SQL)
        t.user1.post(f"/incidents/{incident}/comments", {"content": SQL})
        t.user1.post(f"/incidents/{incident}/edit", {"title": SQL + "2", "description": SQL, "severity": "3"})
        saved = (t.sql("SELECT name FROM user WHERE email = 'x''--@example.com'")[0][0],
                 t.sql("SELECT title, description FROM incident WHERE id = %s", (incident,))[0],
                 t.sql("SELECT content FROM comment WHERE incident_id = %s", (incident,))[0][0])
        report.check("SQL in register, create, edit and comment is saved as text",
                     saved == (SQL, (SQL + "2", SQL), SQL) and t.count("user") == 4,
                     f"user table rows: {t.count('user')}")

        # XSS: the payload is shown as text on every page that prints it.
        _, hostile = t.create(t.user1, XSS, XSS)
        t.user1.post(f"/incidents/{hostile}/comments", {"content": XSS})
        pages = [("list", t.analyst, "/incidents", {"severity": ""}),
                 ("detail", t.analyst, f"/incidents/{hostile}", None),
                 ("edit form", t.user1, f"/incidents/{hostile}/edit", None),
                 ("search box", t.user1, "/incidents", {"q": XSS}),
                 ("date field", t.user1, "/incidents", {"date_from": XSS})]
        for name, client, path, params in pages:
            text = client.get(path, params).text
            report.check(f"XSS in the {name} is escaped", "<script>window" not in text and "<img src=x" not in text
                         and "&lt;script&gt;" in text)

        # Quotes, accents and emoji come back as they were sent.
        _, round_trip = t.create(t.user1, TEXT, TEXT)
        found = t.user1.get("/incidents", {"severity": "", "q": "O'Brien"}).titles()
        report.check("quotes, accents and emoji round trip", found == [TEXT] and
                     t.sql("SELECT title FROM incident WHERE id = %s", (round_trip,))[0][0] == TEXT, f"found {found}")

        # Who may edit user1's incident.
        for who, client in (("another employee", t.user2), ("an analyst who is not assigned", t.analyst),
                            ("nobody logged in", Client())):
            reply = client.post(f"/incidents/{t.incident}/edit",
                                {"title": "hacked", "description": "d", "severity": "1"})
            title = t.sql("SELECT title FROM incident WHERE id = %s", (t.incident,))[0][0]
            report.check(f"edit by {who} is refused", reply.status in (302, 404) and title == "USER1-SECRET",
                         f"HTTP {reply.status}")
        reply = t.user1.post(f"/incidents/{t.incident}/edit",
                             {"title": "USER1-SECRET", "description": "d", "severity": "2"})
        report.check("control: the owner can edit", reply.status == 302, f"HTTP {reply.status}")
    return report.finish()


if __name__ == "__main__":
    sys.exit(main())
