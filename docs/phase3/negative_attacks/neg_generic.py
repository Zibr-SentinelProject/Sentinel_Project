"""Negative controls: remove ONE defence in a temporary copy of the project and check that the tests notice.

Run one file per requirement from the project root, for example:
    python docs/phase3/negative_attacks/neg_r1_search.py

For each control: it copies the project to a temporary folder, breaks one line there, runs the tests that
should fail, restores the line and runs them again. Your working folder is never changed.
A control whose tests do NOT fail is reported as WEAK TEST.

This file holds the runner and the controls that are not about one requirement.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
COPIED = ["app", "tests", "init.sql", "pyproject.toml", "requirements.txt", "create_user.py",
          "migrate_attachments.py", "run.py"]


def pytest(folder: Path, tests: list):
    """Runs the tests in a folder. Returns (the failed tests, the last line of pytest, the whole output)."""
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=no", "-rf", *tests]
    result = subprocess.run(command, cwd=folder, capture_output=True, text=True,
                            env={"PATH": "/usr/bin:/bin:/usr/local/bin", "PYTHONDONTWRITEBYTECODE": "1"})
    summary = result.stdout.strip().splitlines()[-1]
    failed = [line[7:] for line in result.stdout.splitlines() if line.startswith("FAILED")]
    return failed, summary, result.stdout


def run(controls: list) -> int:
    """controls: (id, what is removed, [(file, old text, new text)], [tests that must fail])."""
    weak = 0
    for number, title, edits, tests in controls:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            for name in COPIED:
                source = REPO / name
                if source.is_dir():
                    shutil.copytree(source, folder / name, ignore=shutil.ignore_patterns("__pycache__"))
                else:
                    shutil.copy(source, folder / name)

            before, summary_before, _ = pytest(folder, tests)
            originals = {}
            for name, old, new in edits:
                path = folder / name
                text = path.read_text(encoding="utf-8")
                # The first text of a file is the one to restore, even if the file is changed twice.
                originals.setdefault(path, text)
                assert text.count(old) == 1, f"{number}: the text to remove is not in {name}"
                path.write_text(text.replace(old, new), encoding="utf-8")
            failed, summary, _ = pytest(folder, tests)
            for path, text in originals.items():
                path.write_text(text, encoding="utf-8")
            after, summary_after, _ = pytest(folder, tests)
            identical = all(path.read_text(encoding="utf-8") == (REPO / path.relative_to(folder)).read_text(
                encoding="utf-8") for path in originals)
        # A test is weak if none of its cases failed without the defence.
        quiet = [test for test in tests if not any(line.startswith(test) for line in failed)]
        verdict = "WEAK TEST: " + ", ".join(quiet) if quiet else "OK, every listed test notices"
        weak += bool(quiet)
        print(f"{number} | {title}")
        print(f"    with the defence:    {summary_before}")
        print(f"    defence removed:     {summary}")
        print(f"    defence restored:    {summary_after}  (source identical to your files: {identical})")
        print(f"    result:              {verdict}")
        for line in failed:
            print("      failed: " + line[:140])
        assert not before and not after, f"{number}: the tests do not pass with the defence in place"
    return 1 if weak else 0


# Controls that are not about one requirement: who may do what.
DOWNLOAD_CHECK = "        self.get_incident(user, attachment.incident_id, DOWNLOAD_ATTACHMENT)\n"
ASSIGNEE_CHECK = ('        if not authorize(assignee, BE_ASSIGNEE):\n'
                  '            raise ValueError("This user cannot be assigned incidents")\n')

CONTROLS = [
    ("NC-G1", "no permission check when a file is downloaded",
     [("app/services/incident_service.py", DOWNLOAD_CHECK, "")],
     ["tests/unit/test_incident_service.py::test_someone_else_cannot_get_a_file_by_its_id",
      "tests/functional/test_access_other_routes.py::test_employee_b_gets_404_on_the_incident_routes_of_employee_a"
      "[attachment]"]),
    ("NC-G2", "an incident can be assigned to anyone, even an employee",
     [("app/services/incident_service.py", ASSIGNEE_CHECK, "")],
     ["tests/functional/test_app.py::test_an_incident_cannot_be_assigned_to_an_employee_sent_by_the_browser",
      "tests/unit/test_incident_service.py::test_an_incident_cannot_be_assigned_to_someone_who_does_not_handle_"
      "incidents"]),
]

if __name__ == "__main__":
    sys.exit(run(CONTROLS))
