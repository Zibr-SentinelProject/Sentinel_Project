"""Describes uploaded files with the `file` program.

Security rules:
    - Argument list without a shell.
    - Only the internal path (folder + id), never the original name.
    - "--" ends the options.
    - Timeout.
The output may include data from the file, so it is untrusted (templates escape it).
"""
import logging
import subprocess

logger = logging.getLogger(__name__)

FILE_PROGRAM = "file"
TIMEOUT_SECONDS = 5
MAX_INFO_LENGTH = 500
NOT_AVAILABLE = "Not available"


def describe_file(attachment) -> str:
    """Runs `file` on the saved file of an attachment. Failures are logged and do not reject the upload.

    Args:
        attachment (Attachment): An attachment already saved on disk.

    Returns:
        str: The description (up to MAX_INFO_LENGTH characters), or NOT_AVAILABLE.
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
    """Reduces the output to one line of printable characters, up to MAX_INFO_LENGTH."""
    clean = ""
    for character in output:
        if character.isprintable():
            clean = clean + character
        else:
            clean = clean + " "     # line breaks and control characters become a space

    # split/join leaves a single space between words.
    one_line = " ".join(clean.split())
    if one_line == "":
        return NOT_AVAILABLE
    return one_line[:MAX_INFO_LENGTH]
