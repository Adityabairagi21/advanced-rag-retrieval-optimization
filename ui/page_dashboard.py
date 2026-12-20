from collections import defaultdict

import pandas as pd
import streamlit as st

from ragapp.evaluation.metrics import mean

from . import charts, common, page_experiments
from .common import library


def show():
    st.title("Dashboard")
    documents, questions = library().documents(), library().questions()
    ready = [d for d in documents if d["status"] == "ready"]
    answered = [q for q in questions if q["status"] != "error"]
    cells = [("Documents", len(documents)), ("Processed", len(ready)), ("Chunks", sum(d["chunks"] for d in ready)), ("Questions", len(questions)),
             ("Average response", common.seconds(mean(q["total"] for q in answered)))]
    for column, (label, value) in zip(st.columns(5), cells):
        column.metric(label, value, border=True)

    experiments = [e for e in page_experiments.all_experiments()]
    full = next((e for e in experiments if "correct" in e["systems"]["baseline"]["summary"]), next(iter(experiments), None))
    st.subheader("Baseline and advanced system")
    if full:
        get = {s: full["systems"][s]["summary"] for s in ("baseline", "advanced")}
        st.caption(f"Latest full experiment: {full['questions']} questions, {full['created'][:10]}. Measured on the sample documents.")
        names = [("recall", f"Recall@{full['top_k']}"), ("mrr", "MRR"), ("ndcg", f"nDCG@{full['top_k']}"), ("correct", "Correct answers")]
        names = [n for n in names if get["baseline"].get(n[0]) is not None]
        time, label = ("total_seconds", "Total response time (s)") if "total_seconds" in get["baseline"] else ("retrieval_seconds", "Search time (s)")
        left, right = st.columns([2.2, 1])
        with left:
            charts.compare([label for _, label in names], {s: [get[s][n] for n, _ in names] for s in get}, "dash_quality", top=1.12)
        with right:
            charts.compare([label], {s: [get[s][time]] for s in get}, "dash_time", form=".2f", top=max(get[s][time] for s in get) * 1.2)
    else:
        st.info("Run an experiment to compare both systems.")

    st.subheader("Your questions")
    if questions:
        a, b, c = st.columns(3)
        a.metric("Answered from documents", f"{mean(q['status'] in ('answered', 'partial', 'conflict') for q in questions):.0%}")
        b.metric("Average search time", common.seconds(mean(q["retrieval"] for q in answered)))
        c.metric("Passages for each question", f"{mean(q['passages'] for q in questions):.1f}")
        days = defaultdict(lambda: defaultdict(list))
        for q in answered:
            days[q["system"]][q["asked"][:10]].append(q["total"])
        st.markdown("**Average response time by day**")
        charts.lines({s: (sorted(d), [mean(d[x]) for x in sorted(d)]) for s, d in days.items()}, "dash_days", form=".1f", suffix=" s")
        with st.expander("Latest questions", icon=":material/history:"):
            st.dataframe(pd.DataFrame([{"Time": q["asked"].replace("T", " "), "Question": q["question"], "Result": common.STATUS[q["status"]][1], "System": common.LABELS[q["system"]],
                                        "Seconds": round(q["total"], 1)} for q in questions[:50]]), hide_index=True, width="stretch")
    else:
        st.write("No questions yet.")

    st.subheader("Experiment history")
    if experiments:
        st.dataframe(pd.DataFrame([{
            "Time": e["created"].replace("T", " "), "Experiment": e["name"], "Questions": e["questions"],
            "nDCG baseline": e["systems"]["baseline"]["summary"]["ndcg"], "nDCG advanced": e["systems"]["advanced"]["summary"]["ndcg"],
            "Correct baseline": page_experiments.show_value(e["systems"]["baseline"]["summary"].get("correct"), "percent"),
            "Correct advanced": page_experiments.show_value(e["systems"]["advanced"]["summary"].get("correct"), "percent")} for e in experiments]), hide_index=True, width="stretch",
            column_config={n: st.column_config.NumberColumn(format="%.3f") for n in ("nDCG baseline", "nDCG advanced")})
    else:
        st.write("No experiments yet.")
