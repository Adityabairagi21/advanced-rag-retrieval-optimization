"""Read old Word (.doc) and PowerPoint (.ppt) files without Microsoft Office.

Both are OLE containers with a documented binary layout ([MS-DOC] and [MS-PPT]). Only the text is read.
"""
import io
import re
import struct

import olefile

from ..errors import DocumentError
from .detect import LOCKED

CONTROL = {"\x0b": "\n", "\x0c": "\n\n", "\r": "\n", "\x1e": "-", "\xa0": " "}


def read_doc(data):
    """Return the text of a .doc file. Cells of a table row are joined with " | "."""
    with olefile.OleFileIO(io.BytesIO(data)) as ole:
        main = ole.openstream("WordDocument").read()
        magic, flags = struct.unpack_from("<H", main, 0)[0], struct.unpack_from("<H", main, 0x0A)[0]
        if flags & 0x0100:
            raise DocumentError(LOCKED)
        if magic != 0xA5EC:
            raise DocumentError("This .doc file comes from a version of Word before 1997. Save it as .docx and upload it again.")
        table = ole.openstream("1Table" if flags & 0x0200 else "0Table").read()
    length = struct.unpack_from("<I", main, 0x4C)[0]
    start, size = struct.unpack_from("<II", main, 0x01A2)
    text = "".join(_pieces(main, table[start:start + size]))[:length]
    text = re.sub("\x13[^\x13\x14\x15]*\x14|\x13[^\x13\x14\x15]*\x15|\x15", "", text)  # field codes, such as page numbers
    text = text.replace("\r\x07", "\x07").replace("\x07\x07", "\n").replace("\x07", " | ")
    for symbol, plain in CONTROL.items():
        text = text.replace(symbol, plain)
    return re.sub(r"[\x00-\x08\x0e-\x1f]", "", text)


def _pieces(main, clx):
    place = 0
    while place < len(clx) and clx[place] == 1:  # formatting changes
        place += 3 + struct.unpack_from("<H", clx, place + 1)[0]
    if place >= len(clx) or clx[place] != 2:
        raise DocumentError("The file is damaged: its text table is missing.")
    size = struct.unpack_from("<I", clx, place + 1)[0]
    plc = clx[place + 5:place + 5 + size]
    count = (size - 4) // 12
    borders = struct.unpack_from(f"<{count + 1}I", plc, 0)
    for i in range(count):
        offset = struct.unpack_from("<I", plc, 4 * (count + 1) + 8 * i + 2)[0]
        letters = borders[i + 1] - borders[i]
        if offset & 0x40000000:
            begin = (offset & 0x3FFFFFFF) // 2
            yield main[begin:begin + letters].decode("cp1252", errors="replace")
        else:
            yield main[offset:offset + 2 * letters].decode("utf-16-le", errors="replace")


SLIDE, NOTES, SLIDE_LIST, SLIDE_REF, CHARS, BYTES, DIRECTORY, NOTES_ATOM = 1006, 1008, 4080, 1011, 4000, 4008, 6002, 1009


def read_ppt(data):
    """Return [(slide text, notes text)] in the order of the slides."""
    with olefile.OleFileIO(io.BytesIO(data)) as ole:
        stream = ole.openstream("PowerPoint Document").read()
        user = ole.openstream("Current User").read() if ole.exists("Current User") else b""
    if len(user) >= 16 and struct.unpack_from("<I", user, 12)[0] == 0xF3D1C4DF:
        raise DocumentError(LOCKED)
    places, lists = {}, {}
    for kind, instance, start, end in _records(stream, 0, len(stream)):
        if kind == DIRECTORY:
            while start + 4 <= end:
                entry = struct.unpack_from("<I", stream, start)[0]
                first, count = entry & 0xFFFFF, entry >> 20
                for i in range(count):
                    places[first + i] = struct.unpack_from("<I", stream, start + 4 + 4 * i)[0]
                start += 4 + 4 * count
        elif kind == SLIDE_LIST:
            lists[instance] = (start, end)  # a later save replaces the earlier list
    slides = _slide_list(stream, places, lists.get(0), SLIDE)
    notes = {}
    for reference, text, _ in _slide_list(stream, places, lists.get(2), NOTES):
        notes[reference] = text
    return [(text, notes.get(slide_id, "")) for _, text, slide_id in slides]


def _records(stream, start, end):
    while start + 8 <= end:
        head, kind, size = struct.unpack_from("<HHI", stream, start)
        begin, stop = start + 8, min(start + 8 + size, end)
        yield kind, head >> 4, begin, stop
        if head & 0xF == 0xF:
            yield from _records(stream, begin, stop)
        start = begin + size


def _text(stream, kind, start, end):
    raw = stream[start:end]
    text = raw.decode("utf-16-le", errors="replace") if kind == CHARS else raw.decode("latin-1")
    return text.replace("\r", "\n").replace("\x0b", "\n").strip()


def _slide_list(stream, places, area, wanted):
    """[(id of the slide that a notes page belongs to, text, own id)]"""
    result = []
    if not area:
        return result
    for kind, _, start, end in _records(stream, *area):
        if kind == SLIDE_REF:
            texts, owner, place = [], None, places.get(struct.unpack_from("<I", stream, start)[0])
            result.append([owner, texts, struct.unpack_from("<I", stream, start + 12)[0]])
            if place is not None and struct.unpack_from("<H", stream, place + 2)[0] == wanted:
                size = struct.unpack_from("<I", stream, place + 4)[0]
                for k, _, a, b in _records(stream, place + 8, place + 8 + size):
                    if k in (CHARS, BYTES):
                        texts.append(_text(stream, k, a, b))
                    elif k == NOTES_ATOM:
                        result[-1][0] = struct.unpack_from("<I", stream, a)[0]
        elif kind in (CHARS, BYTES) and result:
            result[-1][1].append(_text(stream, kind, start, end))
    return [(owner, "\n".join(dict.fromkeys(t for t in texts if t and t != "*")), own) for owner, texts, own in result]
