"""Turn a file into segments of text with exact places. One function for each format."""
import csv
import io
import json
import re
from collections import Counter
from pathlib import Path

from ..errors import DocumentError
from ..types import Extraction, Segment
from . import legacy, ocr
from .cleaning import clean_text, edge_key
from .detect import LOCKED, decode, detect

ROW_GROUP = 600  # characters of table rows in one segment, so the row numbers in a citation stay exact


def extract(filename, data, config, progress=None):
    """Read a file. `progress(done, total)` is called while long files are read."""
    kind, warning = detect(filename, data)
    try:
        result = READERS[kind](data, config, progress or (lambda done, total: None))
    except DocumentError:
        raise
    except Exception as error:
        raise DocumentError("The file is damaged and could not be read.") from error
    if warning:
        result.warnings.insert(0, warning)
    result.segments = _clean(result.segments)
    if not result.segments:
        raise DocumentError(" ".join(["No text was found in this file.", *result.warnings]))
    result.title = " ".join((result.title or "").split())[:200] or Path(filename).stem.replace("_", " ")
    return result


def _clean(segments):
    cleaned = []
    for s in segments:
        # Rows of a table keep their own lines.
        text = clean_text(s.text) if s.kind != "table" else "\n".join(" ".join(line.split()) for line in s.text.split("\n"))
        if text.strip():
            cleaned.append(Segment(text.strip(), s.page, " ".join(s.section.split())[:150], s.kind))
    # A heading directly above another heading has no text of its own: it moves to the next segment.
    merged, waiting = [], []
    for position, s in enumerate(cleaned):
        following = cleaned[position + 1] if position + 1 < len(cleaned) else None
        if s.kind == "text" and "\n" not in s.text and s.section.endswith(s.text) and following and following.page == s.page:
            waiting.append(s.text)
            continue
        merged.append(Segment("\n".join([*waiting, s.text]), s.page, s.section, s.kind))
        waiting = []
    return merged


def _day(value):
    match = re.search(r"(\d{4})-?(\d{2})-?(\d{2})", str(value or ""))
    return "-".join(match.groups()) if match else ""


class Sections:
    """Collects lines under the current headings, for formats with heading levels."""

    def __init__(self, segments):
        self.segments, self.path, self.lines = segments, {}, []

    @property
    def name(self):
        return " > ".join(self.path[level] for level in sorted(self.path))

    def heading(self, level, text):
        self.close()
        self.path = {k: v for k, v in self.path.items() if k < level} | {level: text}
        self.lines.append(text)

    def close(self):
        if any(line.strip() for line in self.lines):
            self.segments.append(Segment("\n".join(self.lines), None, self.name))
        self.lines = []


# ---------------------------------------------------------------- tables

def _cell(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).removesuffix(" 00:00:00").split())


def table_segments(rows, name="", page=None, numbered=False):
    """Write each row as "Column: value" so that a row makes sense on its own, also far from the header."""
    rows = [(number, [_cell(v) for v in row]) for number, row in enumerate(rows, 1)]
    rows = [(number, row) for number, row in rows if any(row)]
    if not rows:
        return []
    width = max(len(row) for _, row in rows)
    title = []
    while len(rows) > 1 and sum(map(bool, rows[0][1])) == 1 and width > 1:  # a title above the table
        title.append(next(filter(None, rows.pop(0)[1])))
    header, body = rows[0][1], rows[1:]
    if not body:
        return [Segment("\n".join([*title, " | ".join(filter(None, header))]), page, name, "table")]
    segments, group, size = [], [], 0

    def close():
        first, last = group[0][0], group[-1][0]
        place = "" if not numbered else f"row {first}" if first == last else f"rows {first}-{last}"
        segments.append(Segment("\n".join([*title, *(line for _, line in group)]), page, ", ".join(filter(None, [name, place])), "table"))

    for number, row in body:
        line = " | ".join(f"{header[i]}: {v}" if i < len(header) and header[i] else v for i, v in enumerate(row) if v)
        if group and size + len(line) > ROW_GROUP:
            close()
            group, size = [], 0
        group.append((number, line))
        size += len(line)
    close()
    return segments


# ---------------------------------------------------------------- PDF

def read_pdf(data, config, progress):
    import pymupdf

    try:
        pdf = pymupdf.open(stream=data, filetype="pdf")
    except Exception as error:
        raise DocumentError("The PDF is damaged and could not be opened.") from error
    with pdf:
        if pdf.needs_pass:
            raise DocumentError(LOCKED)
        meta = pdf.metadata or {}
        result = Extraction("pdf", [], len(pdf), meta.get("title") or "", meta.get("author") or "", _day(meta.get("creationDate")))
        ready, why = ocr.available(config)
        body, edges = _body_size(pdf), _repeated_edges(pdf)
        scanned, unread, heading = [], [], ""
        for number, page in enumerate(pdf, 1):
            if len(page.get_text().strip()) < 25 and page.get_images():
                text = ocr.read_page(page, config) if ready else ""
                if text.strip():
                    scanned.append(number)
                    result.segments.append(Segment(text, number, "", "ocr"))
                else:
                    unread.append(number)
                heading = ""
            else:
                segments, heading = _pdf_page(page, number, body, heading, edges)
                result.segments.extend(segments)
            progress(number, len(pdf))
    if scanned:
        result.warnings.append(f"{_pages(scanned)} scanned. The text was recognised from the picture and can contain small mistakes.")
    if unread:
        result.warnings.append(f"{_pages(unread)} scanned and could not be read. {'No text was recognised.' if ready else why}")
    return result


def _pages(numbers):
    shown = ", ".join(map(str, numbers[:8])) + (f" and {len(numbers) - 8} more" if len(numbers) > 8 else "")
    return f"Page {shown} is" if len(numbers) == 1 else f"Pages {shown} are"


def _body_size(pdf):
    """The most common letter size of the document. Larger lines are headings."""
    sizes = Counter()
    for number in range(min(len(pdf), 30)):
        for block in pdf[number].get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    sizes[round(span["size"], 1)] += len(span["text"].strip())
    return sizes.most_common(1)[0][0] if sizes else 0


def _edge_lines(page):
    """Lines at the top and the bottom of a page, where headers and footers are."""
    height = page.rect.height
    return [(line["bbox"], edge_key("".join(s["text"] for s in line["spans"]))) for block in page.get_text("dict")["blocks"] for line in block.get("lines", [])
            if line["bbox"][3] < height * 0.1 or line["bbox"][1] > height * 0.9]


def _repeated_edges(pdf):
    """Headers and footers: the same line, apart from its numbers, on most pages of a document with 3 pages or more."""
    if len(pdf) < 3:
        return set()
    counts = Counter(key for page in pdf for key in {key for _, key in _edge_lines(page)} if key)
    return {key for key, n in counts.items() if n >= max(3, 0.6 * len(pdf))}


def _pdf_page(page, number, body, heading, edges=frozenset()):
    """Segments of one page, split at headings. A section that continues on the next page keeps its heading."""
    import pymupdf

    skip = {bbox for bbox, key in _edge_lines(page) if key in edges}
    tables = []
    if len(page.get_drawings()) >= 4:  # searching for tables is slow, and tables have lines
        for found in page.find_tables().tables:
            rows = found.extract()
            if len(rows) > 1 and max(len(row) for row in rows) > 1:
                tables.append((pymupdf.Rect(found.bbox), rows))
    items = []
    for block in page.get_text("dict", sort=True)["blocks"]:
        lines = [line for line in block.get("lines", []) if any(s["text"].strip() for s in line["spans"])]
        middle = pymupdf.Point((block["bbox"][0] + block["bbox"][2]) / 2, (block["bbox"][1] + block["bbox"][3]) / 2)
        if not lines or any(middle in rect for rect, _ in tables):
            continue
        for line in lines:
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans or line["bbox"] in skip:
                continue
            text = "".join(s["text"] for s in line["spans"]).strip()
            short = len(text) < 100 and not text.endswith((".", ",", ";", ":")) and re.search(r"[^\W\d_]{2}", text)
            large = max(s["size"] for s in spans) > body * 1.12
            bold = len(lines) == 1 and all(s["flags"] & 16 for s in spans)
            items.append((line["bbox"][1], bool(short and (large or bold)), text))
        items.append((block["bbox"][3], False, ""))
    items += [(rect.y0, None, rows) for rect, rows in tables]
    items.sort(key=lambda item: item[0])
    segments, lines = [], []

    def close():
        if any(lines):
            segments.append(Segment("\n".join(lines), number, heading))
        lines.clear()

    for _, is_heading, value in items:
        if is_heading is None:
            close()
            segments.extend(table_segments(value, heading, number))
        elif is_heading:
            close()
            heading = value
            lines.append(value)
        else:
            lines.append(value)
    close()
    return segments, heading


# ---------------------------------------------------------------- Word

def read_docx(data, config, progress):
    import docx
    from docx.table import Table

    document = docx.Document(io.BytesIO(data))
    core = document.core_properties
    result = Extraction("docx", [], None, core.title or "", core.author or "", _day(core.modified or core.created))
    place = Sections(result.segments)
    for block in document.iter_inner_content():
        if isinstance(block, Table):
            place.close()
            result.segments.extend(table_segments([[cell.text for cell in row.cells] for row in block.rows], place.name))
            continue
        text, style = block.text.strip(), (block.style.name or "") if block.style else ""
        match = re.match(r"Heading (\d)|Title", style)
        if text and match:
            place.heading(int(match.group(1) or 0), text)
        elif text:
            place.lines.extend([f"- {text}" if "List" in style else text, ""])
    place.close()
    edges = [p.text.strip() for s in document.sections for part in (s.header, s.footer) for p in part.paragraphs if p.text.strip()]
    if edges:
        result.segments.append(Segment("\n".join(dict.fromkeys(edges)), None, "Header and footer"))
    if document.inline_shapes:
        result.warnings.append(f"{len(document.inline_shapes)} picture(s) in this file were not read.")
    return result


def read_doc(data, config, progress):
    result = Extraction("doc", [])
    _ole_properties(data, result)
    result.segments.append(Segment(legacy.read_doc(data).replace("\n", "\n\n")))
    result.warnings.append("This is an old Word file. Its text was read, but headings were not marked and pictures were not read.")
    return result


def _ole_properties(data, result):
    import olefile

    with olefile.OleFileIO(io.BytesIO(data)) as ole:
        meta = ole.get_metadata()

    def text(value):
        return value.decode("cp1252", errors="replace").strip("\x00 ") if isinstance(value, bytes) else ""
    result.title, result.author, result.date = text(meta.title), text(meta.author), _day(meta.last_saved_time or meta.create_time)


# ---------------------------------------------------------------- PowerPoint

def read_pptx(data, config, progress):
    from pptx import Presentation

    deck = Presentation(io.BytesIO(data))
    core = deck.core_properties
    result = Extraction("pptx", [], len(deck.slides), core.title or "", core.author or "", _day(core.modified or core.created))
    pictures = 0
    for number, slide in enumerate(deck.slides, 1):
        title_shape = slide.shapes.title
        title = title_shape.text_frame.text.strip() if title_shape is not None else ""
        lines, tables = [title] if title else [], []
        for shape in _shapes(slide.shapes):
            pictures += shape.shape_type == 13
            if getattr(shape, "has_table", False) and shape.has_table:
                tables.append([[c.text for c in row.cells] for row in shape.table.rows])
            elif getattr(shape, "has_chart", False) and shape.has_chart:
                plot = shape.chart.plots[0]
                tables.append([["Category", *(s.name for s in plot.series)],
                               *([c, *(s.values[i] for s in plot.series)] for i, c in enumerate(plot.categories))])
            elif shape.has_text_frame and shape.text_frame.text.strip() and (title_shape is None or shape.shape_id != title_shape.shape_id):
                lines.extend(["", shape.text_frame.text.strip()])
        notes = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        if notes is not None and notes.text.strip():
            lines.extend(["", f"Speaker notes: {notes.text.strip()}"])
        if lines:
            result.segments.append(Segment("\n".join(lines), number, title))
        for rows in tables:
            result.segments.extend(table_segments(rows, title, number))
        progress(number, len(deck.slides))
    if pictures:
        result.warnings.append(f"{pictures} picture(s) in this file were not read.")
    return result


def _shapes(shapes):
    for shape in shapes:
        if shape.shape_type == 6:  # a group
            yield from _shapes(shape.shapes)
        else:
            yield shape


def read_ppt(data, config, progress):
    slides = legacy.read_ppt(data)
    result = Extraction("ppt", [], len(slides))
    _ole_properties(data, result)
    for number, (text, notes) in enumerate(slides, 1):
        title = text.split("\n")[0]
        body = text.replace("\n", "\n\n") + (f"\n\nSpeaker notes: {notes}" if notes else "")
        result.segments.append(Segment(body, number, title if len(title) < 100 else ""))
    result.warnings.append("This is an old PowerPoint file. Its text was read, but pictures and charts were not.")
    return result


# ---------------------------------------------------------------- tables of data

def read_xlsx(data, config, progress):
    import openpyxl

    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    formulas = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
    core = book.properties
    result = Extraction("xlsx", [], None, core.title or "", core.creator if core.creator and core.creator != "openpyxl" else "", _day(core.modified))
    empty = 0
    for number, (sheet, source) in enumerate(zip(book.worksheets, formulas.worksheets), 1):
        rows = list(sheet.iter_rows(values_only=True))
        empty += sum(isinstance(a, str) and a.startswith("=") and b is None
                     for r, s in zip(source.iter_rows(values_only=True), rows) for a, b in zip(r, s))
        result.segments.extend(table_segments(rows, f"Sheet {sheet.title}", numbered=True))
        progress(number, len(book.worksheets))
    if empty:
        result.warnings.append(f"{empty} formula(s) have no saved result and were left out. Open and save the file in Excel to fix this.")
    return result


def read_xls(data, config, progress):
    import xlrd

    try:
        book = xlrd.open_workbook(file_contents=data)
    except xlrd.XLRDError as error:
        raise DocumentError(LOCKED if "encrypt" in str(error).lower() else "The file is damaged and could not be read.") from error

    def value(cell):
        if cell.ctype == xlrd.XL_CELL_DATE and cell.value >= 1:
            return xlrd.xldate_as_datetime(cell.value, book.datemode)
        if cell.ctype == xlrd.XL_CELL_BOOLEAN:
            return bool(cell.value)
        return "" if cell.ctype == xlrd.XL_CELL_ERROR else cell.value
    result = Extraction("xls", [], None, "", book.user_name or "")
    for sheet in book.sheets():
        rows = [[value(cell) for cell in sheet.row(i)] for i in range(sheet.nrows)]
        result.segments.extend(table_segments(rows, f"Sheet {sheet.name}", numbered=True))
    return result


def read_csv(data, config, progress):
    text, encoding = decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:8000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return _encoding_note(Extraction("csv", table_segments(csv.reader(io.StringIO(text, newline=""), dialect), "Table", numbered=True)), encoding)


def _encoding_note(result, encoding):
    if encoding == "cp1252":
        result.warnings.append("The file is not in UTF-8. Some special letters can be wrong.")
    return result


# ---------------------------------------------------------------- text formats

def read_txt(data, config, progress):
    text, encoding = decode(data)
    result = Extraction("txt", [])
    place, before = Sections(result.segments), ""
    for line in text.replace("\r\n", "\n").split("\n"):
        plain = line.strip()
        # A LINE IN CAPITALS after an empty line is a heading.
        if not before and 3 < len(plain) < 80 and re.match(r"(\d+(\.\d+)*[.)]?\s+)?[A-Z][A-Z0-9 ,&/'()-]+$", plain):
            place.heading(1, plain)
        else:
            place.lines.append(line)
        before = plain
    place.close()
    return _encoding_note(result, encoding)


def read_md(data, config, progress):
    text, encoding = decode(data)
    result, table, code = Extraction("md", []), [], False
    place = Sections(result.segments)

    def close_table():
        rows = [[c.strip() for c in row.strip().strip("|").split("|")] for row in table if not re.fullmatch(r"[\s|:-]+", row)]
        if rows:
            place.close()
            result.segments.extend(table_segments(rows, place.name))
        table.clear()

    for line in text.replace("\r\n", "\n").split("\n"):
        if line.strip().startswith("```"):
            code = not code
            continue
        if not code and line.strip().startswith("|"):
            table.append(line)
            continue
        close_table()
        match = None if code else re.match(r"(#{1,6})\s+(.+?)\s*#*$", line)
        if match:
            place.heading(len(match.group(1)), match.group(2))
            result.title = result.title or match.group(2)
        else:
            place.lines.append(line if code else re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", re.sub(r"\*\*|__|`", "", line)))
    close_table()
    place.close()
    return _encoding_note(result, encoding)


BLOCKS = ["p", "li", "div", "section", "article", "blockquote", "pre", "dt", "dd", "main", "header", "footer", "ul", "ol", "dl", "figcaption",
          "h1", "h2", "h3", "h4", "h5", "h6", "table"]


def read_html(data, config, progress):
    from bs4 import BeautifulSoup, NavigableString

    soup = BeautifulSoup(data, "lxml")
    result = Extraction("html", [], title=soup.title.get_text(" ", strip=True) if soup.title else "")
    for name in ("author", "date"):
        tag = soup.find("meta", attrs={"name": name})
        if tag and tag.get("content"):
            setattr(result, name, _day(tag["content"]) if name == "date" else tag["content"])
    for tag in soup(["script", "style", "noscript", "template", "svg", "nav"]):
        tag.decompose()
    place = Sections(result.segments)

    def walk(node):
        inline = []

        def flush():
            text = " ".join("".join(inline).split())
            if text:
                place.lines.extend([f"- {text}" if node.name == "li" else text, ""])
            inline.clear()
        for child in node.children:
            if isinstance(child, NavigableString):
                if type(child) is NavigableString:  # not a comment
                    inline.append(str(child))
            elif re.fullmatch(r"h[1-6]", child.name):
                flush()
                place.heading(int(child.name[1]), child.get_text(" ", strip=True))
            elif child.name == "table":
                flush()
                place.close()
                rows = [[c.get_text(" ", strip=True) for c in row.find_all(["th", "td"])] for row in child.find_all("tr")]
                result.segments.extend(table_segments(rows, place.name))
            elif child.name == "br":
                inline.append(" ")
            elif child.name in BLOCKS or child.find(BLOCKS):
                flush()
                walk(child)
            else:
                inline.append(child.get_text(" "))
        flush()
    walk(soup.body or soup)
    place.close()
    return result


def _flat(value, path=""):
    """("a > b", value) for every value inside nested data."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _flat(item, f"{path} > {key}" if path and key else path or str(key))
    elif isinstance(value, list) and any(isinstance(x, dict | list) for x in value):
        for number, item in enumerate(value, 1):
            yield from _flat(item, f"{path} {number}".strip())
    elif value not in (None, "", []):
        yield path, ", ".join(map(str, value)) if isinstance(value, list) else str(value)


def _line(value, separator=" | "):
    return separator.join(f"{k}: {v}" if k else v for k, v in _flat(value))


def _records(items, name):
    """Records, such as a list of products: one line for each record."""
    segments, group, first = [], [], 1

    def close(last):
        segments.append(Segment("\n".join(group), None, f"{name}, items {first}-{last}", "table"))
    for number, row in enumerate(map(_line, items), 1):
        if group and sum(map(len, group)) + len(row) > ROW_GROUP:
            close(number - 1)
            group, first = [], number
        group.append(row)
    if group:
        close(first + len(group) - 1)
    return segments


def read_json(data, config, progress):
    text, encoding = decode(data)
    try:
        value = json.loads(text)
    except ValueError:
        value = [json.loads(line) for line in text.splitlines() if line.strip()]
    result = Extraction("json", [])
    if isinstance(value, list):
        result.segments = _records(value, "List")
    elif isinstance(value, dict):
        plain = {k: v for k, v in value.items() if not isinstance(v, dict | list)}
        result.title = str(value.get("title") or value.get("name") or "")
        if plain:
            result.segments.append(Segment(_line(plain, "\n"), None, "General", "table"))
        for key, item in value.items():
            if isinstance(item, list) and any(isinstance(x, dict) for x in item):
                result.segments.extend(_records(item, key))
            elif isinstance(item, dict | list):
                result.segments.append(Segment("\n".join(f"{k}: {v}" for k, v in _flat(item, key)), None, key, "table"))
    else:
        result.segments = [Segment(str(value))]
    return _encoding_note(result, encoding)


def read_xml(data, config, progress):
    from lxml import etree

    # Entities are not resolved: they could read other files or fill the memory.
    root = etree.fromstring(data.lstrip(), etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, remove_comments=True))

    def children(node):
        return [c for c in node if isinstance(c.tag, str)]

    def name(node):
        return etree.QName(node).localname

    def value(node):
        own = " ".join((node.text or "").split())
        if not children(node) and not node.attrib:
            return own
        item = {**node.attrib, **({"": own} if own else {})}
        for child in children(node):
            key = name(child)
            item[key] = [*item[key], value(child)] if isinstance(item.get(key), list) else [value(child)] if key not in item else [item[key], value(child)]
            tail = " ".join((child.tail or "").split())
            if tail:
                item["text"] = f"{item.get('text', '')} {tail}".strip()
        return {k: v[0] if isinstance(v, list) and len(v) == 1 else v for k, v in item.items()}

    result, groups = Extraction("xml", [], title=root.get("title", "")), {}
    top = {**root.attrib, **({"text": " ".join(root.text.split())} if (root.text or "").strip() else {})}
    if top:
        result.segments.append(Segment(_line(top, "\n"), None, name(root), "table"))
    for child in children(root):
        groups.setdefault(name(child), []).append(child)
    for key, nodes in groups.items():
        inner = children(nodes[0])
        if len(nodes) == 1 and len(inner) > 1 and len({name(c) for c in inner}) == 1 and not nodes[0].attrib:
            nodes = inner  # <parts><part/><part/></parts>
        result.segments.extend(_records([value(n) for n in nodes], key))
    return result


READERS = {"pdf": read_pdf, "docx": read_docx, "doc": read_doc, "pptx": read_pptx, "ppt": read_ppt, "xlsx": read_xlsx, "xls": read_xls,
           "csv": read_csv, "txt": read_txt, "md": read_md, "html": read_html, "json": read_json, "xml": read_xml}
