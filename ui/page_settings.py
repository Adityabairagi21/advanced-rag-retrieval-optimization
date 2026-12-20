import streamlit as st

from ragapp.config import QUERY_MODES, USER_SETTINGS
from ragapp.documents import ocr

from . import common
from .common import library


def show():
    st.title("Settings")
    c, (ready, why, installed) = common.config(), common.llm_ready()
    if st.session_state.pop("saved", False):
        st.success("The settings were saved.")
    with st.form("settings", border=False):
        st.subheader("Answers")
        a, b = st.columns(2)
        models = sorted({*installed, c.llm_model})
        llm_model = a.selectbox("Language model", models, index=models.index(c.llm_model), help="All chat models that Ollama has installed")
        temperature = b.slider("Temperature", 0.0, 1.0, c.temperature, 0.05, help="0 gives the most consistent answers")
        verify = st.toggle("Check every sentence against the sources", c.verify_answers, help="Uses one short extra call for each sentence. Unsupported sentences are removed.")
        st.subheader("Search")
        a, b = st.columns(2)
        top_k = a.slider("Passages for each question (K)", 1, 20, c.top_k, help="Used by both systems")
        neighbours = b.slider("Neighbouring chunks as context", 0, 3, c.neighbours)
        contextual = a.toggle("Contextual chunks", c.contextual, help="Search with the document name and the section")
        hybrid = b.toggle("Hybrid search", c.hybrid, help="Combine meaning and exact words")
        dense = a.slider("Weight of meaning", 0.0, 2.0, c.dense_weight, 0.1)
        words = b.slider("Weight of keywords", 0.0, 2.0, c.keyword_weight, 0.1)
        rerank = a.toggle("Reranking", c.rerank, help="A cross-encoder sorts the best candidates again")
        pool = b.slider("Candidates to rerank", 5, 50, c.rerank_pool)
        candidates = a.slider("Candidates from each search", 10, 100, c.candidates)
        mode = b.selectbox("Query transformation", QUERY_MODES, index=QUERY_MODES.index(c.query_mode),
                           help="auto: only for questions that are short, have several parts, or are not in English")
        left, right = st.columns([1, 4])
        save = left.form_submit_button("Save", type="primary", width="stretch")
        reset = right.form_submit_button("Back to the defaults")
    if reset:
        library().save_settings({})
        st.session_state["saved"] = True
        st.rerun()
    if save:
        values = dict(zip(USER_SETTINGS, (llm_model, temperature, verify, top_k, contextual, hybrid, dense, words, candidates, rerank, pool, mode, neighbours)))
        try:
            c.with_(**values)
        except ValueError as error:
            st.error(f"Not saved: {error}.")
            return
        library().save_settings(values)
        st.session_state["saved"] = True
        st.rerun()
    st.subheader("System")
    scan, explanation = ocr.available(c)
    for name, good, text in (("Language model", ready, why), ("Text recognition for scans", scan, explanation), ("Embedding model", True, c.embedding_model), ("Reranking model", True, c.reranker_model)):
        st.markdown(f"{':green[●]' if good else ':red[●]'} **{name}**  \n:small[{common.plain(text)}]")
