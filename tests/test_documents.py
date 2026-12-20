"""Reading files: every format, damaged files, and nothing lost in silence."""
import io
import zipfile

import docx
import openpyxl
import pymupdf
import pytest

from ragapp.config import Config
from ragapp.documents.detect import detect
from ragapp.documents.readers import extract
from ragapp.errors import DocumentError

from .conftest import SAMPLES

CONFIG = Config()

CASES = [  # file, type, a text that must be found, its page, a part of its section
    ("FlowMeter_F40_Manual.pdf", "pdf", "warranty of 36 months", 3, "Warranty"),
    ("Pressure_Test_Certificate_Scan.pdf", "pdf", "pressure of 37.5 bar for 10 minutes", 1, ""),
    ("IT_Security_Policy.docx", "docx", "Class: Confidential", None, "Data classification"),
    ("Service_Contract.doc", "doc", "Plus | 2 visits | 12 hours", None, ""),
    ("Quarterly_Review_Q1_2026.pptx", "pptx", "Month: February | Rejected sensors: 131", 3, "Quality"),
    ("Quarterly_Review_Q1_2026.pptx", "pptx", "Speaker notes: Line 3 needed two weeks", 2, "Production"),
    ("Installer_Training.ppt", "ppt", "The fee for a repeated test is Rs 2,500", 2, "Certificate"),
    ("Installer_Training.ppt", "ppt", "Speaker notes: Remind the group", 2, "Certificate"),
    ("Price_List_2026.xlsx", "xlsx", "Product: FlowMeter F20 | Price (Rs): 6900", None, "Sheet Prices, rows 4-9"),
    ("Old_Price_List_2024.xls", "xls", "Product: FlowMeter F20 | Price (Rs): 6200", None, "Sheet Prices 2024"),
    ("Branch_Offices.csv", "csv", "Branch: Kochi | State: Kerala | Opened: 2015", None, "rows 2-5"),
    ("Travel_Expense_Guide.txt", "txt", "Rs 7,500 in metro cities", None, "HOTEL LIMITS"),
    ("Onboarding_Guide.md", "md", "Tool: CRM | Purpose: Customer data", None, "Onboarding Guide > Tools"),
    ("Support_FAQ.html", "html", "inspection costs Rs 750", None, "Repairs > What does a repair cost?"),
    ("Firmware_Releases.json", "json", "version: 3.1.0 | date: 2026-03-09", None, "releases"),
    ("Spare_Parts.xml", "xml", "name: Power board | fits: FlowMeter F40", None, "part"),
]


def read(name, data):
    return extract(name, data, CONFIG)


@pytest.mark.parametrize("name, kind, text, page, section", CASES)
def test_every_format_keeps_text_and_place(name, kind, text, page, section):
    result = read(name, (SAMPLES / name).read_bytes())
    assert result.file_type == kind
    found = [s for s in result.segments if text in s.text]
    assert found, [s.text for s in result.segments]
    assert found[0].page == page and section in found[0].section


def test_headers_footers_scripts_and_menus_are_left_out():
    manual = " ".join(s.text for s in read("a.pdf", (SAMPLES / "FlowMeter_F20_Manual.pdf").read_bytes()).segments)
    assert "Meridian Instruments | User Manual" not in manual and "Page 3 of 3" not in manual
    page = " ".join(s.text for s in read("a.html", (SAMPLES / "Support_FAQ.html").read_bytes()).segments)
    assert "tracking" not in page and "font-family" not in page and "Shop" not in page


def test_metadata():
    result = read("Employee_Handbook.pdf", (SAMPLES / "Employee_Handbook.pdf").read_bytes())
    assert (result.title, result.author, result.date, result.pages) == ("Employee Handbook", "HR team", "2025-01-15", 5)


def test_scan_without_ocr_is_reported():
    data = (SAMPLES / "Pressure_Test_Certificate_Scan.pdf").read_bytes()
    with pytest.raises(DocumentError, match="scanned and could not be read.*switched off"):
        extract("scan.pdf", data, CONFIG.with_(ocr=False))
    with pytest.raises(DocumentError, match="language file"):
        extract("scan.pdf", data, CONFIG.with_(tessdata="nowhere"))


def test_mixed_pdf_names_the_unread_pages():
    pdf = pymupdf.open()
    pdf.new_page().insert_text((50, 80), "A page with normal text that can be read without any recognition.")
    pdf.insert_pdf(pymupdf.open(SAMPLES / "Pressure_Test_Certificate_Scan.pdf"))
    result = extract("mixed.pdf", pdf.tobytes(), CONFIG.with_(ocr=False))
    assert "Page 2 is scanned and could not be read" in result.warnings[0]


def locked_pdf():
    pdf = pymupdf.open()
    pdf.new_page().insert_text((50, 50), "secret")
    return pdf.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")


BAD = [
    ("empty.txt", b"", "empty"), ("spaces.md", b" \n\n ", "empty"), ("image.png", b"\x89PNG\r\n", "not supported"), ("noextension", b"hello", "not supported"),
    ("fake.pdf", b"this is not a pdf", "damaged"), ("cut.pdf", b"%PDF-1.7\n1 0 obj", "damaged|No text"), ("broken.docx", b"PK\x03\x04broken", "damaged"),
    ("broken.json", b'{"a": ', "damaged"), ("broken.xml", b"<?xml version='1.0'?><a><b></a>", "damaged"), ("binary.txt", b"abc\x00\x01\x02", "damaged|readable"),
    ("locked.pdf", locked_pdf(), "password"), ("broken.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600, "damaged"),
]


@pytest.mark.parametrize("name, data, message", BAD, ids=[b[0] for b in BAD])
def test_bad_files_give_a_clear_message(name, data, message):
    with pytest.raises(DocumentError, match=message):
        read(name, data)


def test_content_decides_the_type():
    kind, warning = detect("report.docx", (SAMPLES / "Employee_Handbook.pdf").read_bytes())
    assert kind == "pdf" and "content is PDF" in warning


def test_zip_bomb_is_refused(monkeypatch):
    monkeypatch.setattr("ragapp.documents.detect.MAX_UNPACKED", 1000)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "0" * 5000)
    with pytest.raises(DocumentError, match="too large"):
        read("bomb.docx", buffer.getvalue())


def test_xml_cannot_read_other_files(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET")
    data = f'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x SYSTEM "{secret.as_uri()}">]><a><b>hello &x;</b></a>'.encode()
    assert "TOPSECRET" not in " ".join(s.text for s in read("a.xml", data).segments)


def test_encodings_and_separators():
    assert "Müller" in read("a.csv", "Name;Ort\nMüller;Köln\n".encode("cp1252")).segments[0].text
    assert "Name: Asha | City: Pune" in read("a.csv", "Name\tCity\nAsha\tPune\n".encode("utf-16")).segments[0].text
    assert "वार्षिक अवकाश" in read("a.txt", "वार्षिक अवकाश 21 दिन है।".encode()).segments[0].text


def test_json_lines():
    assert "a: 2" in read("a.json", b'{"a": 1}\n{"a": 2}\n').segments[0].text


def test_pictures_and_empty_formulas_are_reported():
    book, buffer = openpyxl.Workbook(), io.BytesIO()
    for row in (["Item", "Total"], ["Pump", "=1+1"]):
        book.active.append(row)
    book.save(buffer)
    assert "1 formula(s) have no saved result" in read("a.xlsx", buffer.getvalue()).warnings[0]
    document, buffer = docx.Document(), io.BytesIO()
    document.add_paragraph("A text with a picture.")
    document.add_picture(io.BytesIO(pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 9, 9)).tobytes("png")))
    document.save(buffer)
    assert "1 picture(s)" in read("a.docx", buffer.getvalue()).warnings[0]
