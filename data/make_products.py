"""More sample documents about the invented company: two nearly equal manuals, a scan, tables and web formats.

The .doc, .ppt and .xls files were saved once with Microsoft Office and are not made here.
"""
import io
import json
from datetime import datetime
from pathlib import Path

import openpyxl
import pymupdf
from pptx import Presentation
from pptx.util import Inches

FOLDER = Path(__file__).parent / "sample_documents"


def flow_manual(v):
    """The manuals of the two flow meters have the same sentences and other numbers, like real product families."""
    return [
        f"""# FlowMeter {v['name']}: User Manual
## Overview
This device measures the flow of water in closed pipes with ultrasound. It has no moving parts. It is made for {v['use']}.
## Technical data
The measuring range is {v['range']} litres per minute. The accuracy is {v['accuracy']} percent of the reading. The device fits pipes with a diameter of {v['pipe']} millimetres. The maximum water pressure is {v['bar']} bar.""",
        f"""## Installation
Install the device in a straight pipe. Keep a straight length of {v['before']} pipe diameters before the device and {v['after']} after it. The arrow on the housing points in the direction of the flow.
## Power
The device is powered by {v['power']}. {v['life']}""",
        f"""## Display and messages
The display shows the flow and the total volume. H1 means that air is in the pipe. H2 means that {v['h2']}. H3 means that the memory of the device has an error.
## Maintenance
Clean the sensor surface every {v['clean']} months with a soft cloth. Check the zero point once a year while the water is not moving.
## Warranty
The device has a warranty of {v['warranty']} months. Damage by frost is not covered.""",
    ]


F20 = {"name": "F20", "use": "flats and small workshops", "range": "1 to 60", "accuracy": "2", "pipe": "15 to 25", "bar": "10", "before": "10", "after": "5",
       "power": "two AA lithium batteries", "life": "The batteries last about 6 years and can be changed by the user.", "h2": "the batteries are almost empty", "clean": "12", "warranty": "24", "date": "2025-05-20"}
F40 = {"name": "F40", "use": "factories and water works", "range": "20 to 1,200", "accuracy": "1", "pipe": "40 to 100", "bar": "25", "before": "15", "after": "7",
       "power": "a 24 volt supply", "life": "A backup battery keeps the clock running for 30 days without power.", "h2": "the supply voltage is too low", "clean": "6", "warranty": "36", "date": "2025-08-11"}

SCAN = """MERIDIAN INSTRUMENTS

Pressure Test Certificate

Certificate number: PT-2026-0417
Date of the test: 17 April 2026

The housing of the FlowMeter F40 was tested with water at a
pressure of 37.5 bar for 10 minutes. No leak was found.

The test was carried out by the Western Materials Laboratory
in Nagpur. The certificate is valid until 16 April 2029.

Signed by the head of the laboratory, Dr. Leela Menon."""

BRANCHES = """Branch,State,Opened,Opening hours,Service engineers,Service phone
Nagpur,Maharashtra,2011,9:00-18:00,6,0712-555-0110
Kochi,Kerala,2015,9:30-17:30,4,0484-555-0122
Jaipur,Rajasthan,2018,10:00-18:30,3,0141-555-0135
Guwahati,Assam,2021,9:00-17:00,2,0361-555-0148
Indore,Madhya Pradesh,2023,9:30-18:00,3,0731-555-0159
"""

FAQ = """<!DOCTYPE html>
<html lang="en"><head><title>Customer Support: Questions and Answers</title><meta name="author" content="Customer Support"><meta name="date" content="2026-03-02">
<style>body{font-family:sans-serif}</style><script>var tracking = "not part of the text";</script></head>
<body><nav><a href="/">Home</a> <a href="/shop">Shop</a></nav>
<h1>Questions and Answers</h1>
<h2>Orders and delivery</h2>
<h3>Can I return a product?</h3><p>Yes. Unused products can be returned within 30 days of delivery. The customer pays for the return transport.</p>
<h3>How long does delivery take?</h3><p>Products in stock are delivered within 5 working days. Deliveries to the Andaman Islands take up to 14 working days.</p>
<h2>Repairs</h2>
<h3>How do I send a device for repair?</h3><p>Ask for a repair number first. Write the number on the outside of the parcel. Parcels without a number are sent back.</p>
<h3>What does a repair cost?</h3><p>The inspection costs Rs 750. This amount is deducted if you accept the repair.</p>
<h2>Support hours</h2>
<table><tr><th>Channel</th><th>Days</th><th>Hours</th></tr><tr><td>Phone</td><td>Monday to Saturday</td><td>8:00 to 20:00</td></tr>
<tr><td>Chat</td><td>Monday to Friday</td><td>9:00 to 17:00</td></tr></table>
</body></html>"""

RELEASES = {
    "title": "Firmware Release Notes", "publisher": "Device Software Team",
    "releases": [
        {"device": "FlowMeter F20", "version": "1.4.2", "date": "2025-11-05", "changes": ["The total volume is saved every hour", "Faster start of the display"]},
        {"device": "FlowMeter F20", "version": "1.5.0", "date": "2026-02-18", "changes": ["New leak alarm after 24 hours of constant flow"]},
        {"device": "FlowMeter F40", "version": "3.0.1", "date": "2025-10-12", "changes": ["Fixed a wrong H2 message after a restart"]},
        {"device": "FlowMeter F40", "version": "3.1.0", "date": "2026-03-09", "changes": ["Modbus TCP support", "The measuring interval can be set to 1 second"]},
        {"device": "AquaLink app", "version": "5.2", "date": "2026-01-20", "changes": ["Export of readings as CSV", "Dark mode"]},
    ],
    "update_rules": {"who": "Only trained service engineers update a FlowMeter F40", "duration": "An update takes about 8 minutes", "power": "Do not switch off the device during an update"},
}

PARTS = """<?xml version="1.0" encoding="UTF-8"?>
<catalogue title="Spare Parts Catalogue" valid_from="2026-01-01">
  <part number="SP-1104"><name>Display cover</name><fits>FlowMeter F20</fits><price currency="INR">420</price><stock>180</stock></part>
  <part number="SP-1109"><name>Battery holder</name><fits>FlowMeter F20</fits><price currency="INR">260</price><stock>75</stock></part>
  <part number="SP-2201"><name>Display cover</name><fits>FlowMeter F40</fits><price currency="INR">890</price><stock>42</stock></part>
  <part number="SP-2207"><name>Flange seal set</name><fits>FlowMeter F40</fits><price currency="INR">1350</price><stock>64</stock></part>
  <part number="SP-2215"><name>Power board</name><fits>FlowMeter F40</fits><price currency="INR">5600</price><stock>9</stock></part>
</catalogue>"""

ONBOARDING = """# Onboarding Guide

Welcome to **Meridian Instruments**. This guide describes the first weeks.

## First day

- Reception hands out the access card at 9:45 a.m.
- Bring a photo identity card and your bank details.
- Lunch on the first day is paid by the company.

## First month

Every new colleague gets a mentor. Meet your mentor at least once a week. The safety training takes 3 hours and must be finished in the first 10 days.

## Tools

| Tool | Purpose | Who gives access |
|---|---|---|
| Chat | Daily messages | IT service desk |
| Time portal | Working hours and leave requests | HR team |
| CRM | Customer data | Sales operations |

## Parking

Parking spaces for cars are on level B2. Bicycles are parked next to the canteen. A charging station for electric cars costs Rs 14 per kilowatt-hour.
"""

PRICES = [["Meridian Instruments price list 2026"], [], ["Article", "Product", "Price (Rs)", "Delivery (weeks)", "Minimum order"],
          ["FM-F20", "FlowMeter F20", 6900, 1, 10], ["FM-F40", "FlowMeter F40", 48500, 4, 1], ["AC-MNT", "Wall mount", 640, 1, 5],
          ["AC-GTW", "LoRaWAN gateway", 27400, 3, 1], ["AC-CBL", "Cable set 5 m", 980, 1, 5], ["AC-BAG", "Carrying case", 1850, 2, 1]]
DISCOUNTS = [["Order value (Rs)", "Discount"], ["100,000 to 499,999", "3 percent"], ["500,000 to 1,999,999", "6 percent"], ["2,000,000 and more", "9 percent"]]


def write_pptx():
    deck = Presentation()

    def slide(title, body, notes=""):
        page = deck.slides.add_slide(deck.slide_layouts[1 if body else 5])
        page.shapes.title.text = title
        if body:
            page.placeholders[1].text = body
        if notes:
            page.notes_slide.notes_text_frame.text = notes
        return page
    slide("Quarterly Review, January to March 2026", "Operations team\nFigures for the Nashik plant")
    slide("Production", "8,460 sensors were produced, 11 percent more than in the quarter before.\nThe new line 3 started on 16 February 2026.",
          "Line 3 needed two weeks to reach its planned speed.")
    page = slide("Quality", "")
    table = page.shapes.add_table(4, 3, Inches(1), Inches(2), Inches(7), Inches(2)).table
    for r, row in enumerate([["Month", "Rejected sensors", "Main reason"], ["January", "96", "Leaking seal"], ["February", "131", "Scratched display"], ["March", "74", "Leaking seal"]]):
        for c, text in enumerate(row):
            table.cell(r, c).text = text
    slide("Goals for the next quarter", "Reduce the energy use of hall A by 7 percent.\nTrain 12 operators on line 3.", "The budget for the training is Rs 260,000.")
    deck.core_properties.title, deck.core_properties.author = "Quarterly Review Q1 2026", "Operations"
    deck.core_properties.modified = datetime(2026, 4, 8)
    deck.save(FOLDER / "Quarterly_Review_Q1_2026.pptx")


def write_scan():
    """A PDF that contains only a picture of a page."""
    paper = pymupdf.open()
    paper.new_page().insert_textbox(pymupdf.Rect(70, 80, 540, 780), SCAN, fontsize=13, fontname="tiro", lineheight=1.5)
    picture = paper[0].get_pixmap(dpi=150, colorspace=pymupdf.csGRAY).tobytes("jpeg")
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_image(page.rect, stream=picture)
    pdf.save(FOLDER / "Pressure_Test_Certificate_Scan.pdf", deflate=True)


def write_xlsx():
    book = openpyxl.Workbook()
    book.active.title = "Prices"
    for row in PRICES:
        book.active.append(row)
    sheet = book.create_sheet("Discounts")
    for row in DISCOUNTS:
        sheet.append(row)
    book.properties.title, book.properties.creator = "Price List 2026", "Sales"
    book.properties.modified = datetime(2026, 1, 2)
    buffer = io.BytesIO()
    book.save(buffer)
    (FOLDER / "Price_List_2026.xlsx").write_bytes(buffer.getvalue())


def main():
    from data.make_documents import write_pdf

    for v in (F20, F40):
        write_pdf(f"FlowMeter_{v['name']}_Manual.pdf", flow_manual(v), "Meridian Instruments | User Manual", v["date"], "Product team")
    write_scan()
    write_xlsx()
    write_pptx()
    for name, text in (("Branch_Offices.csv", BRANCHES), ("Support_FAQ.html", FAQ), ("Spare_Parts.xml", PARTS), ("Onboarding_Guide.md", ONBOARDING),
                       ("Firmware_Releases.json", json.dumps(RELEASES, indent=2))):
        (FOLDER / name).write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
