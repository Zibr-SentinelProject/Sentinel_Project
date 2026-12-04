from pathlib import Path
from urllib.parse import urlparse

import bcrypt

# bcrypt only reads the first 72 bytes of a password (version 5 raises an error for longer ones).
MAX_PASSWORD_BYTES = 72

# The only kinds of link the app visits or shows as clickable.
WEB_SCHEMES = ("http", "https")

# Whitelist of the files that can be uploaded: extension -> (type we store, valid first bytes).
# Anything not listed here is rejected (a whitelist, never a blacklist).
# The signatures are written here instead of asking libmagic, because libmagic gives different
# MIME types depending on its version (e.g. pcapng). None = plain text, which has no signature.
ALLOWED_TYPES = {
    "pdf": ("application/pdf", (b"%PDF-",)),
    "png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    "jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "pcap": ("application/vnd.tcpdump.pcap",
             (b"\xd4\xc3\xb2\xa1", b"\xa1\xb2\xc3\xd4",     # microseconds: little / big endian
              b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d")),   # nanoseconds: little / big endian
    "pcapng": ("application/x-pcapng", (b"\x0a\x0d\x0d\x0a",)),
    "txt": ("text/plain", None),
    "log": ("text/plain", None),
}

def hash_password(password: str) -> str:
    """Returns the bcrypt hash of a password, with a new random salt on each call.

    Args:
        password (str): Plain text password.

    Returns:
        str: The hash to store. Compare it only with verify_password.
    """
    password_bytes = password.encode('utf-8')
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password_bytes, salt)
    return hashed.decode('utf-8')


def verify_password(password: str, hashed: str) -> bool:
    """Verifies a password against a bcrypt hash. Invalid input never raises.

    Args:
        password (str): Plain text password.
        hashed (str): Stored hash.

    Returns:
        bool: False if it does not match, if the password is empty or longer than
            MAX_PASSWORD_BYTES, or if hashed is not a bcrypt hash.
    """
    # No password typed: it can never be right.
    if password is None or password == "":
        return False

    # bcrypt cannot check a longer password.
    password_bytes = password.encode('utf-8')
    if len(password_bytes) > MAX_PASSWORD_BYTES:
        return False

    try:
        return bcrypt.checkpw(password_bytes, hashed.encode('utf-8'))
    except ValueError:
        # The stored value is not a bcrypt hash (e.g. an old plain-text password).
        return False


def is_web_url(url: str) -> bool:
    """Checks that a URL uses http or https and has a host.

    Rejects schemes such as "javascript:" or "file:". Internal addresses are not blocked.

    Args:
        url (str): The URL to check.

    Returns:
        bool: True if it is a web URL.
    """
    try:
        parts = urlparse(url or "")
    except ValueError:
        return False
    # Only http and https: "javascript:" or "file:" stop here.
    if parts.scheme not in WEB_SCHEMES:
        return False

    # hostname is the name of the server: an address like "https://:80" has none.
    if parts.hostname is None:
        return False
    return True


def validate_attachment(filename: str, content: bytes) -> str | None:
    """Validates a file by its extension and its content (magic bytes).

    The type sent by the browser is never used.

    Args:
        filename (str): Original file name, used only for its extension.
        content (bytes): File content.

    Returns:
        str | None: The MIME type to store, or None if the file is rejected.
    """
    # Only the last extension counts: "a.php.PNG" gives "png".
    suffix = Path(filename).suffix              # ".PNG"
    extension = suffix.lower().lstrip(".")      # "png"

    if extension not in ALLOWED_TYPES:          # the type is not allowed
        return None
    if len(content) == 0:                       # the file is empty
        return None

    # From the table: the type to save, and the bytes the file must start with.
    filetype, signatures = ALLOWED_TYPES[extension]

    # Text files have no fixed start: they must be readable as UTF-8 text.
    if signatures is None:
        if b"\x00" in content:          # binary files have null bytes
            return None
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            return None
        return filetype

    # The other files must start with the bytes of their type ("evil.png" with HTML inside fails here).
    if not content.startswith(signatures):
        return None
    return filetype
