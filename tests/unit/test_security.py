"""Unit tests for validate_attachment: the extension must be allowed and the real content must match it."""
import pytest

from app.utils.security import validate_attachment

PNG = b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize("filename, content, expected", [
    ("foto.png", PNG, "image/png"),
    ("FOTO.PNG", PNG, "image/png"),
    ("foto.jpg", b"\xff\xd8\xff\xe0", "image/jpeg"),
    ("informe.pdf", b"%PDF-1.4", "application/pdf"),
    ("captura.pcap", b"\xd4\xc3\xb2\xa1", "application/vnd.tcpdump.pcap"),
    ("captura.pcapng", b"\x0a\x0d\x0d\x0a", "application/x-pcapng"),
    ("notas.txt", b"hola", "text/plain"),
    ("app.log", "café: error".encode("utf-8"), "text/plain"),
], ids=["png", "uppercase", "jpg", "pdf", "pcap", "pcapng", "txt", "log_utf8"])
def test_a_valid_file_gives_the_type_from_the_whitelist(filename, content, expected):
    assert validate_attachment(filename, content) == expected


@pytest.mark.parametrize("filename, content", [
    ("evil.png", b"<html><script>alert(1)</script></html>"),   # HTML renamed to .png
    ("factura.pdf", b"MZ\x90\x00"),                             # executable renamed to .pdf
    ("foto.txt", PNG + b"\x00"),                                # binary renamed to .txt
    ("app.log", "café".encode("latin-1")),                      # not UTF-8
    ("shell.png.php", PNG),                                     # only the last extension counts
    ("pagina.html", b"<html></html>"),                          # extension not in the whitelist
    ("captura", PNG),                                           # no extension
    ("informe.pdf", b""),                                       # empty file
], ids=["html_as_png", "exe_as_pdf", "binary_as_txt", "not_utf8", "double_extension", "not_allowed",
        "no_extension", "empty"])
def test_an_invalid_file_is_rejected(filename, content):
    assert validate_attachment(filename, content) is None
