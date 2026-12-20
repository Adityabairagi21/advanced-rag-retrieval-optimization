import streamlit as st

from ragapp.generation.answer import ask

from . import common
from .common import library

EXAMPLES = ["How long is the warranty of the FlowMeter F40?", "How did the price of the FlowMeter F20 change from 2024 to 2026?", "Who signed the certificate of the pressure test?",
            "Does the FlowMeter F20 support Modbus?"]


def show():
    messages = st.session_state.setdefault("messages", [])
    left, middle, right = st.columns([3, 1.1, 1.1], vertical_alignment="center")
    system = left.segmented_control("Search system", ["advanced", "baseline"], format_func=common.LABELS.get, default="advanced", key="chat_system", label_visibility="collapsed",
                                    help="Advanced: contextual hybrid search with reranking. Baseline: one plain vector search.") or "advanced"
    with middle.popover("Filters", icon=":material/filter_alt:", width="stretch"):
        filters = common.filter_controls("chat")
    if right.button("New chat", icon=":material/add_comment:", width="stretch", disabled=not messages):
        messages.clear()
        st.rerun()
    if filters:
        st.caption(f"{common.count_filters(filters)} filter(s) active. Answers use only the matching passages.")
    if not messages:
        _welcome()
    for number, message in enumerate(messages):
        with st.chat_message(message["role"], avatar=":material/person:" if message["role"] == "user" else ":material/manage_search:"):
            _show_message(message, number)

    sent = st.chat_input("Ask about your documents, or attach files", accept_file="multiple", key="chat_text")
    question = st.session_state.pop("example", None) or (sent.text.strip() if sent else "")
    if sent and sent.files:
        reports = common.add_files([(f.name, f.getvalue()) for f in sent.files])
        messages.append({"role": "assistant", "reports": reports})
    if question:
        messages.append({"role": "user", "content": question[:2000]})
        with st.chat_message("user", avatar=":material/person:"):
            st.markdown(common.plain(question[:2000]))
        with st.chat_message("assistant", avatar=":material/manage_search:"):
            messages.append(_answer(question[:2000], system, filters, messages[:-1]))
    if question or sent and sent.files:
        st.rerun()


def _welcome():
    if not any(d["status"] == "ready" for d in library().documents()):
        st.subheader("Add your first document")
        st.write("Attach a file below, or open the Documents page. You can also start with the sample documents.")
        return
    st.subheader("Ask your documents")
    st.write("Every answer names its sources. If the documents do not contain the answer, you will be told.")
    if any(d["name"] == "FlowMeter_F40_Manual.pdf" for d in library().documents()):
        for column, text in zip(st.columns(2) * 2, EXAMPLES):
            if column.button(text, key=f"example_{text}", width="stretch"):
                st.session_state["example"] = text
                st.rerun()


def _answer(question, system, filters, earlier):
    history = [{"role": m["role"], "content": m["content"]} for m in earlier if m.get("content") and m.get("status") != "error"][-6:]
    stage, place, draft = st.empty(), st.empty(), ""
    stage.caption("Searching the documents")
    for event, value in ask(common.config(), question, system, filters, history):
        if event == "stage":
            stage.caption(value)
        elif event == "token":
            draft += value
            place.markdown(common.answer_markdown(draft))
    stage.empty()
    answer = value
    library().log(system, answer)
    retrieval = answer.retrieval
    return {"role": "assistant", "content": answer.text, "status": answer.status, "system": system, "citations": answer.citations, "notes": answer.notes + (retrieval.notes if retrieval else []),
            "passages": [h.as_dict() for h in retrieval.hits] if retrieval else [], "searched": answer.question if answer.question != question else "",
            "queries": retrieval.queries[1:] if retrieval else [], "retrieval": retrieval.seconds if retrieval else 0, "total": answer.total_seconds}


def _show_message(message, number):
    if "reports" in message:
        common.show_reports(message["reports"])
        return
    if message["role"] == "user":
        st.markdown(common.plain(message["content"]))
        return
    if message["status"] == "error":
        st.error(message["content"])
        if message["passages"]:
            st.write("The search still works. These are the passages it found:")
    else:
        st.markdown(common.answer_markdown(message["content"]))
    common.status_line(message["status"], common.LABELS[message["system"]], f"search {common.seconds(message['retrieval'])}", f"total {common.seconds(message['total'])}")
    for c in message["citations"]:
        with st.expander(f":blue-badge[{c['number']}] **{common.plain(c['filename'])}**  ·  {common.plain(c['location'])}"):
            common.passage(c["context"], c["text"])
            if st.button("Open the document", key=f"open_{number}_{c['number']}", icon=":material/open_in_new:"):
                common.open_source(c["document_id"], c["page"], c["text"])
    if message["passages"]:
        with st.expander("How this answer was found", icon=":material/search_insights:", expanded=message["status"] == "error"):
            if message["searched"]:
                st.markdown(f"**Understood as:** {common.plain(message['searched'])}")
            if message["queries"]:
                st.markdown("**Also searched for:** " + "; ".join(map(common.plain, message["queries"])))
            for note in message["notes"]:
                st.markdown(f"- {common.plain(note)}")
            st.markdown(f"**{len(message['passages'])} passages were given to the model:**")
            for n, p in enumerate(message["passages"], 1):
                st.caption(f"{n}. {common.plain(p['filename'])}, {common.plain(p['location'])}")
                common.passage(p["text"])
