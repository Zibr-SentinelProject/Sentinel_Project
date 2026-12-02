import os
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4

class Attachment():
    """A file attached to an incident."""

    # Folder where the files are saved; None means "use ATTACHMENTS_DIR from the .env, or attachments/ in the project
    # root". Only folder() knows it: the DB stores just the file name.
    PATHFILE = None

    # Same size as the filename column of the attachment table.
    MAX_FILENAME_LENGTH = 255

    # Limits of the uploads: how many files an incident can have and how big each one can be.
    MAX_ATTACHMENTS = 5
    MAX_FILE_SIZE = 5 * 1024 * 1024

    def __init__(self, incident_id: UUID, filename: str, filetype: str, filesize: int, id: UUID = None,
                 stored_name: str = None, uploader_id: UUID = None, uploaded_at: datetime = None,
                 uploader_name: str = None, file_info: str = None):
        """Creates an attachment.

        Args:
            incident_id (UUID): The incident the file belongs to
            filename (str): The original name of the file (only shown to the user)
            filetype (str): The type of the file
            filesize (int): The size of the file
            id (UUID, optional): Only used when the attachment comes from the database. Defaults to None.
            stored_name (str, optional): Only used when the attachment comes from the database. Defaults to None.
            uploader_id (UUID, optional): The user who uploaded the file. The database requires it.
                Defaults to None.
            uploaded_at (datetime, optional): When it was uploaded. Defaults to now.
            uploader_name (str, optional): The name of the uploader, only filled when reading from the
                database. Defaults to None.
            file_info (str, optional): What the `file` program says about the saved file
                (see app/utils/file_info.py). It is text taken from the file: never trusted. Defaults to None.

        Raises:
            ValueError: If the file name is empty, does not fit in the database or has invisible characters
        """
        filename = self.clean_filename(filename)
        # isprintable() is False for real control characters (\r, \n, \x00, \t...): they would break
        # the Content-Disposition header of the download. Encoded text like "%0D" is printable and harmless.
        if not filename or len(filename) > self.MAX_FILENAME_LENGTH or not filename.isprintable():
            raise ValueError("The file name is empty, too long or has invalid characters")
        self.id = id or uuid4()
        self.incident_id = incident_id
        self.filename = filename
        self.filetype = filetype
        self.filesize = filesize
        self.uploader_id = uploader_id
        self.uploaded_at = uploaded_at or datetime.today().replace(microsecond=0)
        self.uploader_name = uploader_name
        self.file_info = file_info
        if stored_name is None:
            # PHASE3: Name of the file inside PATHFILE: only the random id, without any extension.
            # Nothing typed by the user reaches the disk, and without an extension no web server
            # would ever run or render the file. The original name is only kept in the DB to display it.
            stored_name = str(self.id)
        self.stored_name = stored_name

    @property
    def size_text(self) -> str:
        """The size written for people: bytes, KB or MB (1 KB = 1024 bytes).

        Returns:
            str: For example "512 B", "1.5 KB" or "5.0 MB"
        """
        if self.filesize < 1024:
            return f"{self.filesize} B"
        kilobytes = self.filesize / 1024
        if kilobytes < 1024:
            return f"{kilobytes:.1f} KB"
        megabytes = kilobytes / 1024
        return f"{megabytes:.1f} MB"

    @staticmethod
    def clean_filename(filename: str) -> str:
        """Cleans the original name of a file, only to show it. It is never used as a path on disk.

        Any folder in the name is removed ("../../etc/passwd" -> "passwd"), with both kinds of slash.

        Args:
            filename (str): The name as the browser sent it

        Returns:
            str: The name without folders, or "" if nothing useful is left
        """
        with_one_slash = (filename or "").replace("\\", "/")
        last_part = with_one_slash.split("/")[-1]
        clean = last_part.strip()
        if clean in (".", ".."):
            return ""
        return clean

    @classmethod
    def folder(cls) -> Path:
        """Gets the folder where the files are saved.

        Returns:
            folder (Path): The full path of the folder
        """
        # Absolute because a relative path depends on the working directory, which under Apache is "/".
        return cls.PATHFILE or Path(os.getenv("ATTACHMENTS_DIR") or Path(__file__).resolve().parents[2] / "attachments")

    @property
    def path(self) -> Path:
        """Gets the full path of the file.

        Returns:
            path (Path): The folder plus the name of the file
        """
        return self.folder() / self.stored_name

    def save_file(self, content: bytes):
        """Saves the file on disk. It creates the folder if it does not exist.

        Args:
            content (bytes): The content of the file

        Raises:
            FileExistsError: If a file with that name already exists
        """
        self.folder().mkdir(parents=True, exist_ok=True)
        # "xb": fails if the file already exists, so another attachment is never overwritten.
        with self.path.open("xb") as file:
            file.write(content)

    def remove_file(self):
        """Deletes the file from disk. If it is already gone, nothing happens."""
        self.path.unlink(missing_ok=True)

    def __repr__(self):
        return f"<Attachment(filename={self.filename}, filetype={self.filetype}, filesize={self.filesize})>"
