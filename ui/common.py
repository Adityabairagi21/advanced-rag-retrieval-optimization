"""Things that every page needs."""
import html
import re

import streamlit as st

from ragapp.config import USER_SETTINGS, Config
from ragapp.errors import LLMError, RagError
from ragapp.generation.checks import MARKER
from ragapp.generation.llm import OllamaClient
from ragapp.library import Library
from ragapp.retrieval import Filters

LABELS = {"baseline": "Baseline", "advanced": "Advanced"}
STATUS = {"answered": (":green", "Found in the documents"), "partial": (":orange", "Only partly in the documents"), "conflict": (":orange", "The documents disagree"),
          "clarify": (":blue", "More detail is needed"), "refused": (":gray", "Not in the documents"), "error": (":red", "Something went wrong")}
CSS = """<style>
.block-container{max-width:1120px;padding-top:2.6rem;padding-bottom:4rem}
[data-testid="stMetricValue"]{font-size:1.65rem;font-weight:640;font-variant-numeric:tabular-nums}
.passage{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.6;font-size:.93rem;border-radius:.5rem;padding:.75rem .9rem;background:rgba(128,134,145,.12)}
.passage mark{background:rgba(51,140,237,.28);color:inherit;border-radius:.2rem;padding:.05rem 0}
.brand{font-weight:680;font-size:1.06rem;letter-spacing:-.01em;margin:0 0 .1rem}
.hint{opacity:.72;font-size:.85rem}
@media (max-width:640px){.block-container{padding-left:1rem;padding-right:1rem}}
</style>"""


@st.cache_resource
def library():
    return Library(Config.from_env())


def config():
    """The defaults, with the changes from the Settings page."""
    saved = {k: v for k, v in library().settings().items() if k in USER_SETTINGS}
    try:
        return library().config.with_(**saved)
    except (TypeError, ValueError):
        return library().config


@st.cache_data(ttl=15, show_spinner=False)
def model_status(url, model):
    """(ready, explanation, installed models)"""
    try:
        with OllamaClient(Config(ollama_url=url, llm_model=model)) as client:
            installed = client.models()
            if client.has_model(installed):
                return True, "Ready", installed
            return False, f"The model {model} is not installed. Run: ollama pull {model}", installed
    except LLMError as error:
        return False, str(error), []


def llm_ready():
    c = config()
    return model_status(c.ollama_url, c.llm_model)


def passage(text, highlight=""):
    """Show document text as it is. Nothing in it is treated as HTML or Markdown."""
    shown = html.escape(text)
    if highlight and html.escape(highlight) in shown and highlight != text:
        shown = shown.replace(html.escape(highlight), f"<mark>{html.escape(highlight)}</mark>", 1)
    st.html(f'<div class="passage">{shown}</div>')


def plain(text):
    """Escape the signs that Markdown would change."""
    return re.sub(r"([\\`*_{}\[\]<>#$~|:])", r"\\\1", text)


def answer_markdown(text):
    """An answer, with its citations as small badges."""
    text = re.sub(r"([<>$~])", r"\\\1", text)
    return MARKER.sub(lambda m: "".join(f" :blue-badge[{n.strip()}]" for n in m.group(1).split(",")), text)


def status_line(status, *facts):
    color, label = STATUS[status]
    st.caption("  ·  ".join([f"{color}[●] {label}", *facts]))


def seconds(value):
    return "–" if value is None else f"{value * 1000:.0f} ms" if value < 1 else f"{value:.1f} s"


def size(value):
    return f"{value / 1024:.0f} KB" if value < 1024 ** 2 else f"{value / 1024 ** 2:.1f} MB"


def add_files(files, target=st):
    """Store and index uploaded files one after the other. Returns a short report for each file."""
    reports = []
    for number, (name, data) in enumerate(files, 1):
        with target.status(f"{name} ({number} of {len(files)})", expanded=True) as box:
            bar = st.progress(0.0, "Waiting")
            try:
                document, new = library().add(name, data, lambda share, text, bar=bar: bar.progress(share, text))
            except (RagError, OSError) as error:
                document, new = {"name": name, "status": "failed", "message": str(error), "chunks": 0}, True
            if not new:
                text, state = f"{name} is already in the library as {document['name']}.", "complete"
            elif document["status"] == "ready":
                text, state = f"{name}: ready, {document['chunks']} chunks.", "complete"
            else:
                text, state = f"{name}: {document['message']}", "error"
            bar.empty()
            box.update(label=text, state=state, expanded=False)
            reports.append((state, text, document["message"] if state == "complete" and new else ""))
    return reports


def show_reports(reports):
    quiet = [r for r in reports if r[0] == "complete" and not r[2]]
    if len(quiet) > 3:  # one line for many files, but every problem stays visible
        st.success(f"{len(quiet)} files are ready.")
        reports = [r for r in reports if r not in quiet]
    for state, text, note in reports:
        (st.success if state == "complete" and not note else st.warning if state == "complete" else st.error)(f"{plain(text)} {plain(note)}".strip())


def filter_controls(key):
    """Widgets for the metadata filters. Returns Filters."""
    ready = [d for d in library().documents() if d["status"] == "ready"]
    names = {d["id"]: d["name"] for d in ready}
    c1, c2 = st.columns(2)
    documents = c1.multiselect("Documents", list(names), format_func=names.get, key=f"{key}_documents", placeholder="All documents")
    types = c2.multiselect("File types", sorted({d["type"] for d in ready}), format_func=str.upper, key=f"{key}_types", placeholder="All types")
    section = c1.text_input("Section contains", key=f"{key}_section", placeholder="Warranty")
    author = c2.text_input("Author contains", key=f"{key}_author")
    first = c1.number_input("From page", min_value=1, value=None, step=1, key=f"{key}_first")
    last = c2.number_input("To page", min_value=1, value=None, step=1, key=f"{key}_last")
    start = c1.date_input("Document date from", value=None, key=f"{key}_start", format="YYYY-MM-DD")
    end = c2.date_input("Document date to", value=None, key=f"{key}_end", format="YYYY-MM-DD")
    st.caption("Only files that store a page, an author or a date can match those filters.")
    return Filters(tuple(documents), tuple(types), first, last, section.strip(), author.strip(), str(start or ""), str(end or ""))


def count_filters(f):
    return sum([bool(f.documents), bool(f.types), f.page_from is not None, f.page_to is not None, bool(f.section), bool(f.author), bool(f.date_from), bool(f.date_to)])


@st.dialog("Source document", width="large")
def open_source(document_id, page=None, text=""):
    """Show the page of a PDF with the passage marked, or the text of another file."""
    document = library().document(document_id)
    if not document:
        st.error("This document was deleted.")
        return
    data = library().path(document_id).read_bytes()
    left, right = st.columns([3, 1], vertical_alignment="center")
    left.markdown(f"**{plain(document['name'])}**" + (f", page {page}" if page and document["type"] == "pdf" else ""))
    right.download_button("Download", data, document["name"], icon=":material/download:", width="stretch")
    if document["type"] == "pdf":
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            number = st.number_input("Page", 1, len(pdf), page or 1) if len(pdf) > 1 else 1
            sheet = pdf[number - 1]
            if number == page:
                for line in filter(lambda x: len(x) > 12, re.split(r"\n|(?<=[.!?]) ", text)):
                    for area in sheet.search_for(line):
                        sheet.add_highlight_annot(area).set_colors(stroke=(0.55, 0.78, 1))
            st.image(sheet.get_pixmap(dpi=130).tobytes("png"), width="stretch")
        return
    from ragapp.vector_store import get_store

    chunks = [c for c in get_store(config()).chunks().values() if c.document_id == document_id]
    chosen = next((i for i, c in enumerate(chunks) if c.text == text), 0)
    start = max(0, chosen - 3) if text else 0
    if start:
        st.caption(f"{start} earlier parts are not shown.")
    for chunk in chunks[start:start + 40]:
        st.caption(plain(chunk.location))
        passage(chunk.text) if chunk.text != text else st.html(f'<div class="passage"><mark>{html.escape(text)}</mark></div>')
    if start + 40 < len(chunks):
        st.caption(f"{len(chunks) - start - 40} more parts are in the file.")
