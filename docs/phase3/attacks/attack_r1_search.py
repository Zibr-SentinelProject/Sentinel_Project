"""R1, search: SQL injection and wildcards in every search parameter, against a real MariaDB.

Run from the project root (needs Docker, about a minute):  python docs/phase3/attacks/attack_r1_search.py
"""
import sys

from common import Report, target

PAYLOADS = ["' OR 1=1 --", "'; DROP TABLE incident; --", ") UNION SELECT password FROM user -- ",
            "' OR SLEEP(5) -- "]
PARAMETERS = ["q", "severity", "state", "date_from", "date_to", "sort", "dir"]


def main():
    report = Report("R1 search: user2 owns nothing, so user1's incident must never appear")
    with target() as t:
        incidents = t.count("incident")
        own = t.user1.get("/incidents", {"severity": "", "q": "USER1-SECRET"}).titles()
        report.check("control: user1 does find their own incident", own == ["USER1-SECRET"], f"found {own}")

        def held(reply):
            return (reply.status == 200 and "USER1-SECRET" not in reply.text and "$2b$" not in reply.text
                    and reply.seconds < 3 and t.count("incident") == incidents and t.count("user") == 3)

        for name in PARAMETERS:
            for payload in PAYLOADS:
                reply = t.user2.get("/incidents", {"severity": "", name: payload})
                report.check(f"{name}={payload}", held(reply), f"HTTP {reply.status}, {reply.seconds:.1f} s")

        everything = {name: PAYLOADS[0] for name in PARAMETERS}
        reply = t.user2.get("/incidents", everything)
        report.check("all seven parameters at once", held(reply), f"HTTP {reply.status}")

        default = t.analyst.get("/incidents", {"severity": ""}).titles()
        reply = t.analyst.get("/incidents", {"severity": "", "sort": "id; DROP TABLE user", "dir": "ASC; --"})
        report.check("analyst: sort and dir payload give the default order", reply.titles() == default,
                     f"{len(default)} rows")

        for title in ("LIKE 100% literal", "LIKE 100x control", "LIKE a_b literal", "LIKE axb control"):
            t.create(t.user1, title)
        for text, expected in (("100%", "LIKE 100% literal"), ("a_b", "LIKE a_b literal")):
            found = t.user1.get("/incidents", {"severity": "", "q": text}).titles()
            report.check(f"wildcard {text} is searched as text", found == [expected], f"found {found}")
    return report.finish()


if __name__ == "__main__":
    sys.exit(main())
