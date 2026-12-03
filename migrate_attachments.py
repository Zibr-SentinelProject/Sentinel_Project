"""Migrates the attachments of an older database to the current schema, without deleting anything.

Usage (make a backup of the database and of the attachments folder first):
    python migrate_attachments.py
    docker compose run --rm web python migrate_attachments.py

It can be run more than once. First it converts every table to utf8mb4 (accents and emoji).
Accounts are not migrated: passwords and roles stay as they were.
Then, for each old attachment it:
    1. Adds the missing columns (stored_name, file_info, uploader_id, uploaded_at).
    2. Sets the uploader to the creator of the incident and the date to the day it was opened
       (files could only be attached when the incident was created).
    3. Renames the file to the id of the attachment, without extension.
    4. Detects the type again from the content.
    5. Saves what the `file` program says about it (only where it is still empty).
Files that are missing or do not pass the checks are listed at the end.
"""
from pathlib import Path

from pymysql.cursors import DictCursor

from app.db.database import create_connection
from app.models.attachment import Attachment
from app.utils.file_info import NOT_AVAILABLE, describe_file
from app.utils.security import validate_attachment

# Type given to a file that does not pass today's checks: it can only be downloaded, like every attachment.
UNKNOWN_TYPE = "application/octet-stream"

# The tables of init.sql. In an older database they may use a charset that cannot store emoji.
TABLES = ("user", "con_severity", "con_state", "incident", "comment", "attachment")


def search_folders() -> list:
    """The folders where old files can be: the current one and the old default one."""
    old_default = Path(__file__).resolve().parent / "attachments"
    return [Attachment.folder(), old_default]


def find_old_file(row: dict):
    """Looks for the file of an old row.

    Only the last part of the old name or path is used, and only inside the known folders,
    so a value of the database can never point the script to another place of the disk.

    Returns:
        Path: The file, or None if it is not found
    """
    new_name = str(row["id"])
    old_values = [new_name, row.get("stored_name"), row.get("path")]
    for old_value in old_values:
        if not old_value:
            continue
        name = Path(old_value).name
        for folder in search_folders():
            candidate = folder / name
            if candidate.is_file():
                return candidate
    return None


def safe_display_name(filename: str) -> str:
    """Makes an old file name valid for today's rules (no folders, no invisible characters, not too long)."""
    clean = Attachment.clean_filename(filename)
    printable = "".join(character for character in clean if character.isprintable())
    short = printable[:Attachment.MAX_FILENAME_LENGTH]
    return short or "attachment"


def migrate_row(row: dict):
    """Renames the file of one old attachment and works out its new values.

    Args:
        row (dict): The row of the attachment table (id, filename, filetype, filesize and
            stored_name and/or path)

    Returns:
        tuple: (new values of the row, warning text or None)
    """
    new_name = str(row["id"])
    values = {
        "filename": safe_display_name(row["filename"]),
        "filetype": row["filetype"],
        "filesize": row["filesize"],
        "stored_name": new_name,
    }

    old_file = find_old_file(row)
    if old_file is None:
        old_place = row.get("path") or row.get("stored_name")
        warning = f"{new_name} ({values['filename']}): file not found (old value: {old_place})"
        values["filetype"] = UNKNOWN_TYPE
        return values, warning

    target = Attachment.folder() / new_name
    if old_file != target:
        target.parent.mkdir(parents=True, exist_ok=True)
        old_file.rename(target)

    content = target.read_bytes()
    values["filesize"] = len(content)

    detected_type = validate_attachment(values["filename"], content)
    if detected_type is None or len(content) > Attachment.MAX_FILE_SIZE:
        values["filetype"] = UNKNOWN_TYPE
        return values, f"{new_name} ({values['filename']}): does not pass today's checks, kept as {UNKNOWN_TYPE}"

    values["filetype"] = detected_type
    return values, None


def column_names(cursor) -> set:
    """The columns the attachment table has now."""
    cursor.execute(
        "SELECT COLUMN_NAME AS name FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'attachment'"
    )
    return {row["name"] for row in cursor.fetchall()}


def has_uploader_key(cursor) -> bool:
    """Tells if the foreign key of the uploader already exists."""
    cursor.execute(
        "SELECT COUNT(*) AS total FROM information_schema.TABLE_CONSTRAINTS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'attachment' "
        "AND CONSTRAINT_NAME = 'fk_attachments_uploader'"
    )
    return cursor.fetchone()["total"] > 0


def fill_file_info(connection, cursor):
    """Saves what `file` says about the attachments that do not have it yet.

    A file that is not on disk, or that `file` cannot describe, stays empty, so a later run tries again.
    """
    cursor.execute(
        "SELECT id, incident_id, filename, filetype, filesize, stored_name FROM attachment WHERE file_info IS NULL"
    )
    rows = cursor.fetchall()
    for row in rows:
        attachment = Attachment(row["incident_id"], row["filename"], row["filetype"], row["filesize"],
                                id=row["id"], stored_name=row["stored_name"])
        if not attachment.path.is_file():
            continue
        info = describe_file(attachment)
        if info == NOT_AVAILABLE:
            continue
        cursor.execute("UPDATE attachment SET file_info = %s WHERE id = %s", (info, row["id"]))
        connection.commit()


def convert_to_utf8mb4(cursor):
    """Converts every table (and the text already saved in it) to utf8mb4. Running it again changes nothing."""
    for table in TABLES:
        # The names come from the fixed list above (a table name cannot be a %s parameter).
        cursor.execute(f"ALTER TABLE {table} CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")


def migrate(connection) -> list:
    """Converts the tables to utf8mb4 and migrates the attachments.

    Returns:
        list: The warnings (files that need a look)
    """
    warnings = []
    with connection.cursor(DictCursor) as cursor:
        convert_to_utf8mb4(cursor)
        cursor.execute("ALTER TABLE attachment ADD COLUMN IF NOT EXISTS stored_name VARCHAR(255) NULL")
        cursor.execute("ALTER TABLE attachment ADD COLUMN IF NOT EXISTS file_info VARCHAR(500) NULL")
        cursor.execute("ALTER TABLE attachment ADD COLUMN IF NOT EXISTS uploader_id UUID NULL")
        cursor.execute("ALTER TABLE attachment ADD COLUMN IF NOT EXISTS uploaded_at DATETIME NULL")
        cursor.execute(
            "UPDATE attachment a INNER JOIN incident i ON i.id = a.incident_id "
            "SET a.uploader_id = COALESCE(a.uploader_id, i.user_id), "
            "a.uploaded_at = COALESCE(a.uploaded_at, i.open_date)"
        )
        connection.commit()

        columns = column_names(cursor)
        cursor.execute("SELECT * FROM attachment")
        rows = cursor.fetchall()
        for row in rows:
            # Already migrated: the file is named like the id.
            if row["stored_name"] == str(row["id"]):
                continue
            values, warning = migrate_row(row)
            cursor.execute(
                "UPDATE attachment SET filename = %s, filetype = %s, filesize = %s, stored_name = %s WHERE id = %s",
                (values["filename"], values["filetype"], values["filesize"], values["stored_name"], row["id"]),
            )
            # One commit per file, so the database always matches what was already renamed.
            connection.commit()
            if warning:
                warnings.append(warning)

        cursor.execute("ALTER TABLE attachment MODIFY stored_name VARCHAR(255) NOT NULL")
        cursor.execute("ALTER TABLE attachment MODIFY uploader_id UUID NOT NULL")
        cursor.execute("ALTER TABLE attachment MODIFY uploaded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP")
        # The old column is kept (nothing is deleted), but new rows do not fill it.
        if "path" in columns:
            cursor.execute("ALTER TABLE attachment MODIFY path VARCHAR(500) NULL")
        if not has_uploader_key(cursor):
            cursor.execute(
                "ALTER TABLE attachment ADD CONSTRAINT fk_attachments_uploader "
                "FOREIGN KEY (uploader_id) REFERENCES user (id)"
            )
        connection.commit()
        fill_file_info(connection, cursor)
    return warnings


def main():
    """Runs the migration on the database of the .env file and prints what needs a look."""
    connection = create_connection()
    try:
        warnings = migrate(connection)
    finally:
        connection.close()

    print("Migration finished.")
    if warnings:
        print("Files that need a look:")
        for warning in warnings:
            print(f"  - {warning}")


if __name__ == "__main__":
    main()
