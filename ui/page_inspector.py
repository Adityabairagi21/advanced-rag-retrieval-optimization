import pandas as pd
import streamlit as st

from ragapp.errors import RagError
from ragapp.generation.llm import OllamaClient
from ragapp.retrieval import retrieve

from . import common
from .common import library


def show():
    st.title("Retrieval inspector")
    st.write("Compare what both systems find, and see why a passage moved up or down.")
    if not any(d["status"] == "ready" for d in library().documents()):
        st.info("Add documents first.")
        return
    base = common.config()
    with st.form("inspect", border=True):
        question = st.text_input("Question", placeholder="What does H2 mean on the display of the F20?")
        with st.expander("Filters", icon=":material/filter_alt:"):
            filters = common.filter_controls("inspect")
        with st.expander("Try other settings", icon=":material/tune:"):
            a, b, c = st.columns(3)
            top_k = a.slider("Passages (K)", 1, 20, base.top_k)
            dense = b.slider("Weight of meaning", 0.0, 2.0, base.dense_weight, 0.1)
            words = c.slider("Weight of keywords", 0.0, 2.0, base.keyword_weight, 0.1)
            contextual = a.toggle("Contextual chunks", base.contextual)
            hybrid = b.toggle("Hybrid search", base.hybrid)
            rerank = c.toggle("Reranking", base.rerank)
            mode = a.selectbox("Query transformation", ["off", "auto", "always"], index=["off", "auto", "always"].index(base.query_mode))
        go = st.form_submit_button("Search", type="primary", icon=":material/search:")
    if go and question.strip():
        try:
            config = base.with_(top_k=top_k, dense_weight=dense, keyword_weight=words, contextual=contextual, hybrid=hybrid, rerank=rerank, query_mode=mode)
            with st.spinner("Searching"), OllamaClient(config) as llm:
                st.session_state["inspection"] = [retrieve(s, config, question.strip(), filters, llm) for s in ("baseline", "advanced")]
        except (RagError, ValueError) as error:
            st.error(str(error))
            return
    if "inspection" not in st.session_state:
        return
    baseline, advanced = st.session_state["inspection"]
    if not advanced.hits:
        st.warning("No passage matches these filters.")
        return

    st.subheader("What was searched")
    kind = {"simple": "one simple question", "complex": "a question with several parts", "ambiguous": "a question with several meanings"}[advanced.kind]
    st.write(f"{common.plain(advanced.question)}")
    if advanced.queries[1:]:
        st.caption(f"Understood as {kind}. Also searched for: {common.plain('; '.join(advanced.queries[1:]))}")
    for note in advanced.notes:
        st.warning(note)
    st.caption("Advanced: " + "  ·  ".join(f"{name} {common.seconds(value)}" for name, value in advanced.steps.items() if value >= 0.0005))
    st.caption(f"Baseline: Vector search {common.seconds(baseline.seconds)}")

    st.subheader("Final passages")
    left, right = st.columns(2)
    found = {h.chunk.id: n for n, h in enumerate(baseline.hits, 1)}
    for column, result in ((left, baseline), (right, advanced)):
        with column:
            st.markdown(f"**{common.LABELS[result.system]}**")
            for n, hit in enumerate(result.hits, 1):
                badge = ""
                if result.system == "advanced":
                    old = found.get(hit.chunk.id)
                    badge = " :green-badge[new]" if old is None else f" :gray-badge[was {old}]" if old != n else ""
                with st.expander(f"{n}. {common.plain(hit.chunk.filename)}  ·  {common.plain(hit.chunk.location)}{badge}"):
                    common.passage(hit.context, hit.chunk.text)
                    if st.button("Open the document", key=f"inspect_{result.system}_{n}", icon=":material/open_in_new:"):
                        common.open_source(hit.chunk.document_id, hit.chunk.page, hit.chunk.text)

    st.subheader("Ranking before and after")
    rows = [{"After": n, "Before": h.rank_before, "Moved": h.rank_before - n, "Document": h.chunk.filename, "Place": h.chunk.location, "Rerank score": h.rerank_score,
             "Meaning rank": h.dense_rank, "Similarity": h.similarity, "Keyword rank": h.keyword_rank, "BM25": h.keyword_score, "Fusion score": h.fusion_score, "Text": h.chunk.text}
            for n, h in enumerate(advanced.candidates, 1)]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
        "Moved": st.column_config.NumberColumn(format="%+d", help="Places gained by reranking"), "Rerank score": st.column_config.NumberColumn(format="%.2f"),
        "Similarity": st.column_config.NumberColumn(format="%.3f"), "BM25": st.column_config.NumberColumn(format="%.2f"), "Fusion score": st.column_config.NumberColumn(format="%.4f"),
        "Text": st.column_config.TextColumn(width="large")})
    st.caption("Before is the order of the hybrid search. After is the order of the cross-encoder. An empty cell means that this search did not find the passage with the original question.")
