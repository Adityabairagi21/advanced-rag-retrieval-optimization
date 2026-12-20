import streamlit as st

from ragapp.config import BASE
from ragapp.documents import ocr
from ragapp.documents.detect import EXTENSIONS

from . import common
from .common import library

SAMPLES = BASE / "data" / "sample_documents"


def show():
    st.title("Documents")
    round_ = st.session_state.setdefault("upload_round", 0)
    files = st.file_uploader("Add files", type=sorted(EXTENSIONS), accept_multiple_files=True, key=f"upload_{round_}",
                             help="PDF (also scanned), Word, PowerPoint, Excel, CSV, text, Markdown, JSON, HTML and XML")
    ready, why = ocr.available(common.config())
    if not ready:
        st.info(f"Scanned pages cannot be read at the moment. {why}", icon=":material/document_scanner:")
    if files:
        st.session_state["reports"] = common.add_files([(f.name, f.getvalue()) for f in files])
        st.session_state["upload_round"] += 1  # an empty upload field
        st.rerun()
    common.show_reports(st.session_state.pop("reports", []))

    documents = library().documents()
    if not documents:
        st.subheader("No documents yet")
        st.write("Add your own files above, or start with 21 sample documents about an invented company. The example questions work with them.")
        if st.button("Add the sample documents", type="primary", icon=":material/library_add:"):
            st.session_state["reports"] = common.add_files([(p.name, p.read_bytes()) for p in sorted(SAMPLES.iterdir())])
            st.rerun()
        return

    failed = [d for d in documents if d["status"] == "failed"]
    good = [d for d in documents if d["status"] == "ready"]
    a, b, c = st.columns(3)
    a.metric("Ready", len(good))
    b.metric("Failed", len(failed))
    c.metric("Chunks", sum(d["chunks"] for d in good))
    search = st.text_input("Find a document", placeholder="Name", label_visibility="collapsed", icon=":material/search:")
    shown = [d for d in documents if search.lower() in d["name"].lower()]
    for d in shown[:100]:
        with st.container(border=True):
            text, buttons = st.columns([5, 1.5], vertical_alignment="center")
            facts = [d["type"].upper(), common.size(d["size"])]
            if d["status"] == "ready":
                facts += [f"{d['pages']} pages"] if d["pages"] else []
                facts += [f"{d['chunks']} chunks", *([d["author"]] if d["author"] else []), *([f"dated {d['date']}"] if d["date"] else [])]
            mark = {"ready": ":green[●]", "failed": ":red[●]"}.get(d["status"], ":orange[●]")
            text.markdown(f"{mark} **{common.plain(d['name'])}**")
            text.caption(common.plain("  ·  ".join(facts)))
            if d["message"]:
                text.caption(f":{'red' if d['status'] == 'failed' else 'orange'}[{common.plain(d['message'])}]")
            with buttons.container(horizontal=True, horizontal_alignment="right", gap="small"):
                if st.button("", icon=":material/visibility:", key=f"view_{d['id']}", help="Open", disabled=d["status"] != "ready"):
                    common.open_source(d["id"])
                if st.button("", icon=":material/refresh:", key=f"again_{d['id']}", help="Process again"):
                    with st.spinner("Processing"):
                        library().process(d["id"])
                    st.rerun()
                if st.button("", icon=":material/delete:", key=f"delete_{d['id']}", help="Delete"):
                    _confirm(d)
    if not shown:
        st.write("No document has this name.")
    if len(shown) > 100:
        st.caption(f"{len(shown) - 100} more documents. Use the search field to find them.")


@st.dialog("Delete this document?")
def _confirm(document):
    st.write(f"{common.plain(document['name'])} and its {document['chunks']} chunks will be deleted. This cannot be undone.")
    if st.button("Delete", type="primary", icon=":material/delete:"):
        library().delete(document["id"])
        st.rerun()
