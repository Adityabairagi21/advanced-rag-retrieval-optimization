"""Write docs/EXPERIMENT_REPORT.md and the table in README.md from the measured results.  Run:  python -m ragapp.evaluation.report"""
import json

from ..config import BASE
from .metrics import MEASURES


def load(name):
    return json.loads((BASE / "reports" / name).read_text(encoding="utf-8"))


def number(value, kind, sign=""):
    return f"{value:{sign}.0%}" if kind == "percent" else f"{value:{sign}.2f} s" if kind == "seconds" else f"{value:{sign}.3f}"


def table(result, names):
    lines = ["| Measure | Baseline | Advanced | Change | 95% interval |", "|---|---|---|---|---|"]
    for name, label, better, kind in MEASURES:
        d = result["difference"].get(name)
        if name in names and d:
            a, b = (result["systems"][s]["summary"][name] for s in ("baseline", "advanced"))
            clear = "" if d["low"] <= 0 <= d["high"] else " *"
            lines.append(f"| {label.format(k=result['top_k'])} | {number(a, kind)} | {number(b, kind)} | {number(d['change'], kind, '+')}{clear} | {number(d['low'], kind, '+')} to {number(d['high'], kind, '+')} |")
    return "\n".join(lines) + "\n\n\\* The interval does not contain zero, so this change is probably not chance."


def main():
    search = load("test_retrieval.json")
    has_answers = (BASE / "reports" / "test.json").exists()
    full = load("test.json") if has_answers else search
    ranking = {"recall", "precision", "mrr", "ndcg", "retrieval_seconds"}
    scored = search["difference"]["ndcg"]["pairs"]
    first = f"**Retrieval**, {scored} test questions that have an answer in the documents, without query transformation:\n\n{table(search, ranking)}"
    second = (f"**Answers**, {full['questions']} test questions, all techniques, processor only:\n\n{table(full, {m[0] for m in MEASURES} - ranking)}\n\n"
              f"With only {full['questions']} questions, one question changes a score by {100 / full['questions']:.0f} points or more. Read this table as an indication."
              if has_answers else "**Answers** of both systems have not been compared in an experiment yet.")
    steps = "\n".join(f"| {s['name']} | {s['recall']:.3f} | {s['precision']:.3f} | {s['mrr']:.3f} | {s['ndcg']:.3f} | {s['retrieval_seconds'] * 1000:.0f} ms |" for s in search["steps"])
    answers = judge = ""
    if has_answers:
        rows = ["| Question | Baseline | Advanced |", "|---|---|---|"]
        for pair in zip(full["systems"]["baseline"]["rows"], full["systems"]["advanced"]["rows"]):
            rows.append(" | ".join([f"| {pair[0]['question'].replace('|', '/')}", *(f"{'correct' if r['correct'] else 'wrong'} ({r['status']})" for r in pair)]) + " |")
        answers, j = "\n## Every answer\n\n" + "\n".join(rows) + "\n", full["judge"]
        judge = (f"- **Faithfulness.** A separate language inference model decides if the cited passages prove each sentence. On {j['pairs']} true and {j['pairs']} false control "
                 f"statements it accepted {j['true_accepted']} true ones and rejected {j['false_rejected']} false ones.\n"
                 "- **Context relevance and answer relevance.** Judged by the same language model that writes the answers, so they are less independent.\n")
    c = full["settings"]
    text = f"""# Experiment report

All numbers were measured on {full['created'][:10]} and are written into this file by `python -m ragapp.evaluation.report`. The raw results are in `reports/`.

## Setup

- {full['documents']} sample documents in 13 formats about an invented company, {full['chunks']} chunks.
- Model `{c['llm_model']}`, embeddings `{c['embedding_model']}`, reranker `{c['reranker_model']}`. K = {full['top_k']}. No GPU.
- Both systems use the same chunks, prompt, model and checks. Only the retrieval is different.
- The questions are split into development and test questions. Only test questions are reported. A part of them comes from an earlier project with the same answer checks.
- The collection is small, so finding the right passage is easier than in a large library. A perfect retrieval score here does not mean a perfect score elsewhere.
- Some documents are hard on purpose: two manuals have the same sentences and different numbers, and two price lists have the same products.

## Results

{first}

{second}

## Effect of each technique

| Settings | Recall@{search['top_k']} | Precision@{search['top_k']} | MRR | nDCG@{search['top_k']} | Retrieval time |
|---|---|---|---|---|---|
{steps}

Query transformation was not measured on its own, because it needs the language model for many questions and no GPU was used.

## Measures

- **Retrieval.** Every question has quotes that must be in the retrieved chunks. Relevance is yes or no. Precision is low by design: most questions have one relevant chunk, and {full['top_k']} are retrieved.
- **Correct answers.** All expected facts are in the answer. If the documents have no answer, only a refusal is correct.
{judge}- **Difference.** The 95% interval comes from a bootstrap over the paired questions.
{answers}"""
    (BASE / "docs").mkdir(exist_ok=True)
    (BASE / "docs" / "EXPERIMENT_REPORT.md").write_text(text, encoding="utf-8", newline="\n")
    readme, start, end = BASE / "README.md", "<!-- results -->", "<!-- /results -->"
    content = readme.read_text(encoding="utf-8")
    head, tail = content.split(start)[0], content.split(end)[1]
    link = "Details and the effect of each technique: [experiment report](docs/EXPERIMENT_REPORT.md)."
    readme.write_text(f"{head}{start}\n{first}\n\n{second}\n\n{link}\n{end}{tail}", encoding="utf-8", newline="\n")
    print("Wrote docs/EXPERIMENT_REPORT.md and the results in README.md")


if __name__ == "__main__":
    main()
