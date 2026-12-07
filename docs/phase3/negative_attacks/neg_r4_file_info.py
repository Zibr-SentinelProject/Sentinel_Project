"""R4, file info: run `file` through a shell with the original name. Run from the project root."""
import sys

from neg_generic import run

COMMAND_OLD = '    command = [FILE_PROGRAM, "--brief", "--", str(path)]\n'
COMMAND_NEW = '    command = f"{FILE_PROGRAM} --brief -- {path.parent}/{attachment.filename}"\n'
SHELL_OLD = "            shell=False,\n"
SHELL_NEW = "            shell=True,\n"

CONTROLS = [
    ("NC-8", "`file` runs in a shell and receives the original name",
     [("app/utils/file_info.py", COMMAND_OLD, COMMAND_NEW), ("app/utils/file_info.py", SHELL_OLD, SHELL_NEW)],
     ["tests/security/test_r4_file_info.py::test_a_hostile_name_runs_nothing_and_is_not_read_as_an_option",
      "tests/unit/test_file_info.py::test_the_original_name_never_reaches_the_command"]),
]

if __name__ == "__main__":
    sys.exit(run(CONTROLS))
