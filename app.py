"""Start the application:  streamlit run app.py"""
import logging

import streamlit as st

from ui import common, page_chat, page_dashboard, page_documents, page_experiments, page_inspector, page_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
for noisy in ("httpx", "sentence_transformers", "chromadb"):
    logging.getLogger(noisy).setLevel(logging.WARNING)

st.set_page_config(page_title="Advanced RAG", page_icon=":material/manage_search:", layout="wide")
st.html(common.CSS)
page = st.navigation([
    st.Page(page_chat.show, title="Chat", icon=":material/forum:", url_path="chat", default=True),
    st.Page(page_documents.show, title="Documents", icon=":material/folder_open:", url_path="documents"),
    st.Page(page_inspector.show, title="Retrieval inspector", icon=":material/search_insights:", url_path="inspector"),
    st.Page(page_experiments.show, title="Experiments", icon=":material/science:", url_path="experiments"),
    st.Page(page_dashboard.show, title="Dashboard", icon=":material/monitoring:", url_path="dashboard"),
    st.Page(page_settings.show, title="Settings", icon=":material/tune:", url_path="settings"),
])
with st.sidebar:
    ready, why, _ = common.llm_ready()
    documents = sum(d["status"] == "ready" for d in common.library().documents())
    st.html('<p class="brand">Advanced RAG</p><span class="hint">Retrieval optimisation</span>')
    st.caption(f"{documents} documents ready")
    st.caption(f":green[●] {common.config().llm_model}" if ready else f":red[●] {why}")
page.run()
