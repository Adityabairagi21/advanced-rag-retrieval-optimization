"""Find out what a file really is. The content decides, not the name."""
import io
import json
import re
import zipfile

import olefile

from ..errors import DocumentError

EXTENSIONS = {"pdf": "pdf", "docx": "docx", "doc": "doc", "txt": "txt", "text": "txt", "md": "md", "markdown": "md", "csv": "csv",
              "xlsx": "xlsx", "xls": "xls", "pptx": "pptx", "ppt": "ppt", "json": "json", "html": "html", "htm": "html", "xml": "xml"}
TEXT_TYPES = {"txt", "md", "csv", "json", "html", "xml"}
LOCKED = "The file is protected with a password. Remove the password and upload it again."
MAX_UNPACKED = 1_000_000_000


def decode(data):
    """Text of a file in an unknown encoding. Returns (text, encoding)."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16"), "utf-16"
    try:
        return data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        pass
    if b"\x00" in data[:4000]:
        raise DocumentError("The file does not contain readable text.")
    return data.decode("cp1252", errors="replace"), "cp1252"


def detect(filename, data):
    """Return (type, warning). Raises DocumentError if the file cannot be used."""
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    expected = EXTENSIONS.get(extension)
    if not data.strip(b"\x00 \t\r\n"):
        raise DocumentError("The file is empty.")
    found = _from_content(data, expected)
    if found is None:
        raise DocumentError(f"Files of the type .{extension} are not supported." if not expected else
                            f"The file is damaged, or it is not a real {expected.upper()} file.")
    if expected and expected != found:
        return found, f"The name says {expected.upper()}, but the content is {found.upper()}. It was read as {found.upper()}."
    return found, ""


def _from_content(data, expected):
    if b"%PDF-" in data[:1024]:
        return "pdf"
    if data.startswith(b"PK"):
        return _zip_type(data)
    if data.startswith(olefile.MAGIC):
        return _ole_type(data)
    if expected not in TEXT_TYPES | {None} or b"\x00" in data[:4000] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return None
    if expected is None:
        return None
    text, _ = decode(data)
    start = text.lstrip()[:500].lower()
    if expected == "json":
        try:
            json.loads(text)
            return "json"
        except ValueError:
            # One JSON object on every line is also common.
            first = text.strip().split("\n", 1)[0]
            try:
                return "json" if isinstance(json.loads(first), dict) and "\n" in text.strip() else None
            except ValueError:
                return None
    if re.match(r"(<!--.*?-->\s*)*<(!doctype html|html)\b", start, re.S):
        return "html"
    if start.startswith("<?xml") and expected in ("xml", "txt"):
        return "xml"
    return expected


def _zip_type(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(i.file_size for i in archive.infolist()) > MAX_UNPACKED:
                raise DocumentError("The file is too large after unpacking.")
            names = archive.namelist()
    except zipfile.BadZipFile:
        return None
    return next((kind for folder, kind in (("word/", "docx"), ("xl/", "xlsx"), ("ppt/", "pptx"))
                 if any(n.startswith(folder) for n in names)), None)


def _ole_type(data):
    try:
        with olefile.OleFileIO(io.BytesIO(data)) as ole:
            names = {"/".join(n) for n in ole.listdir()}
    except Exception:
        return None
    if "EncryptedPackage" in names:
        raise DocumentError(LOCKED)
    return next((kind for stream, kind in (("WordDocument", "doc"), ("PowerPoint Document", "ppt"), ("Workbook", "xls"), ("Book", "xls"))
                 if stream in names), None)
