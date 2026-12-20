import json
import threading

import pandas as pd
import streamlit as st

from ragapp.config import BASE
from ragapp.evaluation.experiment import load_questions, run
from ragapp.evaluation.metrics import MEASURES

from . import charts, common
from .common import library

REPORTS = [(BASE / "reports" / "test.json", "Test questions, with answers"), (BASE / "reports" / "test_retrieval.json", "Test questions, retrieval only")]


@st.cache_resource
def job():
    """The experiment that runs in the background. One at a time."""
    return {"running": False, "share": 0.0, "text": "", "error": ""}


@st.cache_data(show_spinner=False)
def _shipped(path, name, number, changed):
    """A report that comes with the project."""
    return {**json.loads(path.read_text(encoding="utf-8")), "name": name, "id": number}


def all_experiments():
    own = library().experiments()
    known = {e["created"] for e in own}
    reports = [_shipped(path, name, -number, path.stat().st_mtime) for number, (path, name) in enumerate(REPORTS) if path.exists()]
    return own + [r for r in reports if r["created"] not in known]


def _work(config, name, options):
    state = job()
    try:
        result = run(config, progress=lambda share, text: state.update(share=share, text=text), **options)
        library().save_experiment(name, result)
    except Exception as error:
        import logging

        logging.getLogger(__name__).exception("The experiment failed")
        state["error"] = f"The experiment stopped: {error}"
    finally:
        state["running"] = False


@st.fragment(run_every=2)
def _progress():
    state = job()
    if not state["running"]:
        st.rerun()
    st.progress(state["share"], f"{state['text']}. You can use the other pages meanwhile.")


def show():
    st.title("Experiments")
    st.write("Both systems answer the same questions about the same sample documents. The documents you added are not used.")
    state = job()
    if state["running"]:
        _progress()
    else:
        if state["error"]:
            st.error(state["error"])
        with st.popover("Run an experiment", icon=":material/play_arrow:"):
            split = st.segmented_control("Questions", ["test", "dev"], default="test", format_func={"test": "Test", "dev": "Development"}.get,
                                         help="Development questions were used to choose the settings. Only test questions give a fair result.") or "test"
            total = len(load_questions(split))
            limit = st.slider("Number of questions", 5, total, min(20, total))
            answers = st.toggle("Also write and judge answers", True, help="Takes about 10 seconds for each question")
            steps = st.toggle("Measure each technique", False)
            ready, why, _ = common.llm_ready()
            if not ready:
                st.warning(why)
            if st.button("Start", type="primary", disabled=not ready):
                state.update(running=True, share=0.0, text="Starting", error="")
                name = f"{split.capitalize()} questions{'' if answers else ', retrieval only'}"
                threading.Thread(target=_work, args=(common.config(), name, dict(split=split, limit=limit, answers=answers, steps=steps)), daemon=True).start()
                st.rerun()
    experiments = all_experiments()
    if not experiments:
        st.info("No experiment has been run yet.")
        return
    chosen = st.selectbox("Experiment", experiments, format_func=lambda e: f"{e['created'].replace('T', ' ')}  ·  {e['name']}  ·  {e['questions']} questions")
    result(chosen)


def show_value(value, kind):
    return "–" if value is None else f"{value:.0%}" if kind == "percent" else common.seconds(value) if kind == "seconds" else f"{value:.3f}"


def table(e):
    rows, k = [], e["top_k"]
    for name, label, better, kind in MEASURES:
        a, b = (e["systems"][s]["summary"].get(name) for s in ("baseline", "advanced"))
        d = e["difference"].get(name)
        if a is None or b is None or not d:
            continue
        unsure = d["low"] <= 0 <= d["high"]
        good = (d["change"] > 0) == (better == "up")
        change = f"{d['change'] * 100:+.0f} points" if kind == "percent" else f"{d['change']:+.2f} s" if kind == "seconds" else f"{d['change']:+.3f}"
        rows.append({"Measure": label.format(k=k), "Baseline": show_value(a, kind), "Advanced": show_value(b, kind), "Change": change,
                     "Verdict": "No clear difference" if unsure else "Better" if good else "Worse"})
    return pd.DataFrame(rows)


def result(e):
    systems, k = e["systems"], e["top_k"]
    get = {s: systems[s]["summary"] for s in systems}
    st.subheader("Retrieval quality")
    names = ["recall", "precision", "mrr", "ndcg"]
    charts.compare([f"Recall@{k}", f"Precision@{k}", "MRR", f"nDCG@{k}"], {s: [get[s][n] for n in names] for s in get}, f"retrieval_{e['id']}", top=1.12)
    if "correct" in get["baseline"]:
        st.subheader("Answer quality")
        names = [m for m in MEASURES if m[3] == "percent" and get["baseline"].get(m[0]) is not None]
        charts.compare([m[1].replace(" ", "<br>", 1) for m in names], {s: [get[s].get(m[0]) for m in names] for s in get}, f"answers_{e['id']}", form=".0%", top=1.12)
    st.subheader("All measures")
    st.dataframe(table(e), hide_index=True, width="stretch")
    note = "“No clear difference” means that the 95% interval of the change contains zero, so the change can be chance."
    if "judge" in e:
        j = e["judge"]
        note += (f" Faithfulness comes from a small automatic judge. On {j['pairs']} true and {j['pairs']} false control statements it accepted {j['true_accepted']} of the true ones "
                 f"and rejected {j['false_rejected']} of the false ones.")
    st.caption(note)
    if e.get("steps"):
        st.subheader("Effect of each technique")
        choice = st.segmented_control("Measure", ["ndcg", "recall", "mrr", "precision"], default="ndcg", key=f"step_{e['id']}", label_visibility="collapsed",
                                      format_func={"ndcg": f"nDCG@{k}", "recall": f"Recall@{k}", "mrr": "MRR", "precision": f"Precision@{k}"}.get) or "ndcg"
        charts.steps(e["steps"], choice, choice.upper(), f"steps_{e['id']}_{choice}")
    st.subheader("Questions")
    _questions(e)
    with st.expander("Settings of this experiment", icon=":material/tune:"):
        st.json(e["settings"])


def _questions(e):
    a, b = e["systems"]["baseline"]["rows"], e["systems"]["advanced"]["rows"]
    if "answer" not in a[0]:
        st.caption("This experiment measured only the retrieval, so there are no answers to show.")
        return
    view = st.segmented_control("Show", ["different", "wrong", "all"], default="different", key=f"view_{e['id']}", label_visibility="collapsed",
                                format_func={"different": "Systems differ", "wrong": "Advanced is wrong", "all": "All"}.get) or "all"
    pairs = [(x, y) for x, y in zip(a, b) if view == "all" or view == "different" and x["correct"] != y["correct"] or view == "wrong" and not y["correct"]]
    st.caption(f"{len(pairs)} of {len(a)} questions")
    for x, y in pairs[:60]:
        with st.expander(f"{'✓' if x['correct'] else '✗'} → {'✓' if y['correct'] else '✗'}  {common.plain(x['question'])}"):
            for column, row, label in zip(st.columns(2), (x, y), ("Baseline", "Advanced")):
                column.markdown(f"**{label}**: {'correct' if row['correct'] else 'wrong'}")
                column.markdown(common.answer_markdown(row["answer"]))
                column.caption("Found: " + common.plain("; ".join(row["passages"])))
