"""R3, attachments: remove the defences of upload and download. Run from the project root."""
import sys

from neg_generic import run

TYPE_OLD = '''    # From the table: the type to save, and the bytes the file must start with.
    filetype, signatures = ALLOWED_TYPES[extension]
'''
TYPE_NEW = TYPE_OLD + "    return filetype\n"
NAME_OLD = "        return Attachment(incident.id, name, filetype, len(content), uploader_id=user.id)\n"
NAME_NEW = ("        return Attachment(incident.id, name, filetype, len(content), stored_name=filename,\n"
            "                          uploader_id=user.id)\n")
DISPOSITION = "        as_attachment=True,  # opening the URL downloads the file instead of showing it\n"
MIMETYPE = '        mimetype="application/octet-stream",\n'
NOSNIFF = '    response.headers["X-Content-Type-Options"] = "nosniff"\n'
DOWNLOAD = "tests/functional/test_app.py::test_several_files_are_uploaded_listed_and_downloaded_one_by_one"

CONTROLS = [
    ("NC-5", "the type of a file is decided by its extension only",
     [("app/utils/security.py", TYPE_OLD, TYPE_NEW)],
     ["tests/unit/test_security.py::test_an_invalid_file_is_rejected[html_as_png]",
      "tests/unit/test_security.py::test_an_invalid_file_is_rejected[exe_as_pdf]",
      "tests/functional/test_app.py::test_a_bad_file_shows_which_one_failed_and_creates_nothing"]),
    ("NC-6", "the file is saved under the name sent by the browser",
     [("app/services/incident_service.py", NAME_OLD, NAME_NEW)],
     ["tests/security/test_r3_attachments.py::test_a_path_in_the_upload_name_writes_only_inside_the_folder"]),
    ("NC-7", "the download has no attachment, fixed type or nosniff headers",
     [("app/routes/attachments.py", DISPOSITION, ""), ("app/routes/attachments.py", MIMETYPE, ""),
      ("app/routes/attachments.py", NOSNIFF, "")],
     [DOWNLOAD, "tests/security/test_attack_gaps.py::test_an_accepted_file_with_active_content_is_only_downloaded"]),
]

if __name__ == "__main__":
    sys.exit(run(CONTROLS))
