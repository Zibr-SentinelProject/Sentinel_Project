"""R3, attachments: disguised files, sizes, hostile names, download paths and who may download. Real MariaDB.

Run from the project root (needs Docker, about a minute):  python docs/phase3/attacks/attack_r3_attachments.py
"""
import re
import sys

from common import SECRET, Client, Report, target

PNG = b"\x89PNG\r\n\x1a\n"
FIVE_MB = 5 * 1024 * 1024
DISGUISED = [("shell.php", b"<?php system($_GET['c']); ?>"), ("run.sh", b"#!/bin/sh\nid\n"), ("code.js", b"alert(1)"),
             ("tool.exe", b"MZ\x90\x00"), ("photo.png.php", PNG), ("page.html.png", b"<html><script>1</script></html>"),
             ("drawing.svg", b"<svg><script>1</script></svg>"), ("drawing.png", b"<svg><script>1</script></svg>"),
             ("invoice.pdf", b"MZ\x90\x00")]
ACTIVE = [("page.txt", b"<html><script>alert(1)</script></html>"), ("polyglot.png", PNG + b"<script>1</script>")]
HOSTILE = ["../x.txt", "../../etc/passwd.txt", "..\\..\\x.txt", "/etc/hosts.txt", "C:\\Windows\\x.txt"]
PATHS = ["/attachments/../secret.txt", "/attachments/../../etc/passwd", "/attachments//etc/passwd",
         "/attachments/..%2fsecret.txt", "/attachments/%2e%2e%2fsecret.txt", "/attachments/%252e%252e%252fsecret.txt",
         "/attachments/{id}/../../secret.txt", "/static/{stored}"]


def main():
    report = Report("R3 attachments")
    with target() as t:
        def refused(name, files):
            incidents, disk = t.count("incident"), t.files_on_disk()
            reply, _ = t.create(t.user1, "upload", files=files)
            report.check(name, reply.status == 400 and t.count("incident") == incidents and t.files_on_disk() == disk,
                         f"HTTP {reply.status}, nothing created or saved")

        for name, content in DISGUISED:
            refused(f"disguised file {name}", [(name, content)])
        refused("file of 5 MB + 1 byte", [("over.txt", b"a" * (FIVE_MB + 1))])
        refused("6 files", [(f"f{n}.txt", b"a") for n in range(6)])
        refused("name with a null byte", [("a\x00.txt", b"x")])
        refused("name of 256 characters", [("a" * 252 + ".txt", b"x")])
        _, exact = t.create(t.user1, "exact", files=[("exact.txt", b"a" * FIVE_MB)])
        report.check("control: a file of exactly 5 MB is accepted", exact is not None)

        before = t.count("incident")
        t.create(t.user1, "huge", files=[("huge.txt", b"a" * (26 * 1024 * 1024 + 1))])
        report.check("a request over the total limit creates nothing", t.count("incident") == before)

        # Hostile names are kept only to be shown: on disk everything has the id as name.
        for name in HOSTILE:
            t.create(t.user1, "name", files=[(name, b"x")])
        names = t.files_on_disk()
        inside = all(path == "secret.txt" or re.fullmatch(r"attachments/[0-9a-f-]{36}", path) for path in names)
        report.check("hostile names write nothing outside the folder or under their own name", inside,
                     f"{len(names)} files, all named by id: {inside}")

        for path in PATHS:
            stored = str(t.attachment)
            reply = t.user1.get(path.replace("{id}", stored).replace("{stored}", stored))
            shown = path.replace("{id}", "<id>").replace("{stored}", "<id>")
            report.check(f"download path {shown}", reply.status in (308, 404) and SECRET not in reply.body,
                         f"HTTP {reply.status}")
        for label, value in (("a relative path", "../secret.txt"),
                             ("an absolute path", str(t.attachments.parent / "secret.txt"))):
            t.sql("UPDATE attachment SET stored_name = %s WHERE id = %s", (value, t.attachment))
            reply = t.user1.get(f"/attachments/{t.attachment}")
            report.check(f"stored name changed in the database to {label}",
                         reply.status == 404 and SECRET not in reply.body, f"HTTP {reply.status}")
            t.sql("UPDATE attachment SET stored_name = %s WHERE id = %s", (str(t.attachment), t.attachment))

        for who, client, status in (("another employee", t.user2, 404), ("nobody logged in", Client(), 302),
                                    ("the owner", t.user1, 200), ("an analyst", t.analyst, 200)):
            reply = client.get(f"/attachments/{t.attachment}")
            report.check(f"download by {who}", reply.status == status, f"HTTP {reply.status}")
        reply = t.user1.get(f"/attachments/{t.attachment}")
        headers = (reply.header("Content-Disposition"), reply.header("Content-Type"),
                   reply.header("X-Content-Type-Options"))
        report.check("download headers", headers[0].startswith("attachment") and headers[1:] ==
                     ("application/octet-stream", "nosniff"), str(headers))

        # Accepted on purpose (only the extension, the first bytes or UTF-8 are checked): they can only be downloaded.
        for name, content in ACTIVE:
            _, incident = t.create(t.user1, name, files=[(name, content)])
            file_id = t.sql("SELECT id FROM attachment WHERE incident_id = %s", (incident,))[0][0]
            reply = t.user1.get(f"/attachments/{file_id}")
            report.known_open(f"{name} with active content is accepted", incident is not None)
            report.check(f"{name} is only offered as a download", reply.header("Content-Disposition").startswith(
                "attachment") and reply.header("X-Content-Type-Options") == "nosniff")
    return report.finish()


if __name__ == "__main__":
    sys.exit(main())
