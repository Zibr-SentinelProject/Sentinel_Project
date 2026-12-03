"""Unit tests for describe_file: `file` runs without a shell, only on the internal path, with a time limit."""
import shutil
import subprocess
import uuid
from unittest.mock import patch

import pytest

from app.models.attachment import Attachment
from app.utils import file_info
from app.utils.file_info import MAX_INFO_LENGTH, NOT_AVAILABLE, describe_file


def saved_attachment(filename="a.txt", content=b"hola\n"):
    attachment = Attachment(uuid.uuid4(), filename, "text/plain", len(content))
    attachment.save_file(content)
    return attachment


def fake_run(output):
    return patch.object(file_info.subprocess, "run",
                        return_value=subprocess.CompletedProcess([], 0, stdout=output, stderr=""))


def test_it_runs_a_list_of_arguments_without_shell_with_double_dash_and_a_time_limit():
    attachment = saved_attachment()

    with fake_run("ASCII text\n") as run:
        assert describe_file(attachment) == "ASCII text"

    command = run.call_args.args[0]
    assert command == ["file", "--brief", "--", str(attachment.path.resolve())]
    assert run.call_args.kwargs["shell"] is False
    assert run.call_args.kwargs["timeout"] == file_info.TIMEOUT_SECONDS


@pytest.mark.parametrize("filename", ["-v.txt", "--help.txt", "a; rm -rf x.txt", "$(id).txt", "`id`.txt"])
def test_the_original_name_never_reaches_the_command(filename):
    attachment = saved_attachment(filename)

    with fake_run("ASCII text") as run:
        describe_file(attachment)

    command = run.call_args.args[0]
    assert all(filename not in argument for argument in command)
    assert command[-1].endswith(str(attachment.id))


@pytest.mark.parametrize("error", [
    FileNotFoundError("file is not installed"),
    subprocess.TimeoutExpired("file", 5),
    subprocess.CalledProcessError(1, "file"),
], ids=["not_installed", "timeout", "exit_code"])
def test_a_failure_gives_not_available_and_is_logged(error, caplog):
    attachment = saved_attachment()

    with patch.object(file_info.subprocess, "run", side_effect=error):
        assert describe_file(attachment) == NOT_AVAILABLE

    assert "Could not run" in caplog.text


def test_a_file_that_is_not_on_disk_does_not_run_the_program():
    attachment = Attachment(uuid.uuid4(), "a.txt", "text/plain", 1)

    with fake_run("x") as run:
        assert describe_file(attachment) == NOT_AVAILABLE

    run.assert_not_called()


def test_the_output_is_one_short_printable_line():
    attachment = saved_attachment()

    with fake_run("data\x00\x1b[31m\nsecond line " + "a" * 1000):
        info = describe_file(attachment)

    assert info.isprintable()
    assert info.startswith("data [31m second line")
    assert len(info) == MAX_INFO_LENGTH


@pytest.mark.skipif(shutil.which("file") is None, reason="the file program is not installed")
def test_with_the_real_program_a_png_is_recognised():
    png = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00"
           b"\x90wS\xde")
    attachment = saved_attachment("foto.png", png)

    info = describe_file(attachment)

    assert info.startswith("PNG image data")
    assert str(attachment.id) not in info
