"""Describes an uploaded file with the `file` program, without a shell.

Security rules:
    - The command is a list of arguments and there is no shell, so nothing is read as a command.
    - Only the internal path of the attachment is passed (folder + id), never the original name.
    - "--" ends the options: whatever comes after it is a file, even if it starts with "-".
    - It has a time limit.
The output can contain text taken from the file itself, so it must be treated as user data
(the templates escape it).
"""
import logging
import subprocess

logger = logging.getLogger(__name__)

FILE_PROGRAM = "file"
TIMEOUT_SECONDS = 5
MAX_INFO_LENGTH = 500
NOT_AVAILABLE = "Not available"


def describe_file(attachment) -> str:
    """Runs `file` on the saved file of an attachment.

    It receives the Attachment and not a path or a name, so only the internal path can be used.
    A failure here is not important enough to reject the upload: it is written in the log.

    Args:
        attachment (Attachment): An attachment whose file is already saved on disk

    Returns:
        str: What `file` says (at most MAX_INFO_LENGTH characters), or NOT_AVAILABLE if it could not run
    """
    path = attachment.path.resolve()
    if not path.is_file():
        logger.warning("No file to describe for attachment %s", attachment.id)
        return NOT_AVAILABLE

    # --brief: only the description, without the path of the server in front of it.
    command = [FILE_PROGRAM, "--brief", "--", str(path)]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            errors="replace",        # bytes that are not valid text do not break the app
            timeout=TIMEOUT_SECONDS,
            check=True,              # an exit code other than 0 is an error
            shell=False,
        )
    except (OSError, subprocess.SubprocessError):
        # OSError: the program is not installed. SubprocessError: time limit or exit code.
        logger.warning("Could not run %s on attachment %s", FILE_PROGRAM, attachment.id, exc_info=True)
        return NOT_AVAILABLE

    return _clean_output(result.stdout)


def _clean_output(output: str) -> str:
    """Leaves one line of printable characters, not longer than MAX_INFO_LENGTH."""
    printable = "".join(character if character.isprintable() else " " for character in output)
    one_line = " ".join(printable.split())
    short = one_line[:MAX_INFO_LENGTH]
    return short or NOT_AVAILABLE
