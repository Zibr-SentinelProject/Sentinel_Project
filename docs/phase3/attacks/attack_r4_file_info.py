"""R4, file info: hostile names must not run commands or be read as options; the output of `file` is shown as text.

Run from the project root (needs Docker and the `file` program):  python docs/phase3/attacks/attack_r4_file_info.py
"""
import sys

from common import Report, target

NAMES = ["a; touch pwned.txt", "a && touch pwned.txt", "a | touch pwned.txt", "$(touch pwned).txt",
         "`touch pwned`.txt", "-v.txt", "--help.txt"]
# `file` prints the comment of a JPEG, so this text reaches the page through the info line.
COMMENT = b"<script>window.__xss=1</script>"
JPEG = (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        b"\xff\xfe" + (len(COMMENT) + 2).to_bytes(2, "big") + COMMENT + b"\xff\xd9")


def main():
    report = Report("R4 file info")
    with target() as t:
        for name in NAMES:
            _, incident = t.create(t.user1, "name", files=[(name, b"hola\n")])
            stored, info = t.sql("SELECT filename, file_info FROM attachment WHERE incident_id = %s", (incident,))[0]
            ran = list(t.work.rglob("pwned*"))
            report.check(f"file name {name}", not ran and stored == name and "ASCII text" in info,
                         f"file said: {info!r}, files created: {len(ran)}")

        _, incident = t.create(t.user1, "jpeg", files=[("photo.jpg", JPEG)])
        info = t.sql("SELECT file_info FROM attachment WHERE incident_id = %s", (incident,))[0][0]
        page = t.user1.get(f"/incidents/{incident}").text
        report.check("script text copied by `file` is shown as text", "<script>" in info and
                     "<script>window" not in page and "&lt;script&gt;" in page, f"file said: {info!r}")
    return report.finish()


if __name__ == "__main__":
    sys.exit(main())
