"""Compare the baseline with the advanced system on the same documents and the same questions.

python -m ragapp.evaluation.experiment                    test questions: both systems, every measure, then the effect of each technique
python -m ragapp.evaluation.experiment --split dev        the questions that were used to choose settings
python -m ragapp.evaluation.experiment --retrieval-only   without answers, much faster

The sample documents have their own index, so the documents of the application are never touched.
"""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from ..config import BASE, Config
from ..embeddings import get_embedder
from ..errors import LLMError
from ..generation.answer import ask
from ..generation.llm import OllamaClient
from ..library import Library
from ..retrieval import retrieve
from ..vector_store import get_store
from . import metrics
from .judge import Judge

DOCUMENTS, QUESTIONS = BASE / "data" / "sample_documents", BASE / "data" / "questions.json"
REPORTS = BASE / "reports"

# Every step adds one technique to the one before it.
STEPS = [
    ("Baseline: vector search", "baseline", {}),
    ("+ Contextual chunks", "advanced", {"hybrid": False, "rerank": False, "query_mode": "off"}),
    ("+ Hybrid search with BM25 and RRF", "advanced", {"rerank": False, "query_mode": "off"}),
    ("+ Cross-encoder reranking", "advanced", {"query_mode": "off"}),
    ("+ Query transformation (auto)", "advanced", {"query_mode": "auto"}),
    ("Query transformation for every question", "advanced", {"query_mode": "always"}),
    ("All, but without contextual chunks", "advanced", {"contextual": False, "query_mode": "auto"}),
]


def load_questions(split="test", limit=None):
    items = [q for q in json.loads(QUESTIONS.read_text(encoding="utf-8")) if split in ("all", q["split"])]
    if limit and limit < len(items):  # spread over all types of questions
        items = [items[int(i * len(items) / limit)] for i in range(limit)]
    return items


def prepare(config, log=print):
    """Index the sample documents in their own storage. Files that are already there are skipped."""
    config = config.with_(storage=str(Path(config.storage) / "evaluation"))
    library = Library(config)
    names = set()
    for path in sorted(DOCUMENTS.iterdir()):
        document, new = library.add(path.name, path.read_bytes())
        if document["status"] != "ready":
            raise RuntimeError(f"{path.name}: {document['message']}")
        names.add(document["id"])
        if new:
            log(f"Indexed {path.name}")
    for document in library.documents():  # an older version of a sample document
        if document["id"] not in names:
            library.delete(document["id"])
    return config


def warm_up(config, llm):
    """Load all models first, so that the first question is not slower than the others."""
    retrieve("baseline", config, "warm up", llm=llm)
    retrieve("advanced", config.with_(query_mode="always"), "warm up", llm=llm)


def score_retrieval(item, result, chunks, k):
    if not item["evidence"]:
        return {}
    total = sum(any(metrics.has_quote({"filename": c.filename, "text": c.text}, e) for e in item["evidence"]) for c in chunks.values())
    return metrics.retrieval_scores([h.as_dict() for h in result.hits], item["evidence"], total, k)


def run_retrieval(config, system, items, llm, tick=lambda: None):
    chunks, rows = get_store(config).chunks(), []
    for item in items:
        get_embedder(config).question.cache_clear()  # each system has to compute the vector itself
        result = retrieve(system, config, item["question"], llm=llm)
        rows.append({"id": item["id"], "retrieval_seconds": result.seconds, **score_retrieval(item, result, chunks, config.top_k)})
        tick()
    return rows


def run_answers(config, system, item, llm, judge, chunks):
    get_embedder(config).question.cache_clear()
    for event, value in ask(config, item["question"], system, llm=llm):
        if event == "answer":
            answer = value
    if answer.status == "error":
        raise LLMError(answer.text)
    hits = answer.retrieval.hits
    supported = bool(item["evidence"]) and answer.status in metrics.SUPPORTED
    faithful, verdicts = judge.faithfulness(answer)
    return {
        "id": item["id"], "type": item["type"], "question": item["question"], "status": answer.status, "answer": answer.text,
        **score_retrieval(item, answer.retrieval, chunks, config.top_k),
        "correct": metrics.is_correct(item, answer.status, answer.text), "refusal": (answer.status == "refused") == (not item["evidence"]),
        "faithfulness": faithful, "verdicts": verdicts,
        "context_relevance": judge.context_relevance(item["question"], hits) if item["evidence"] else None,
        "answer_relevance": (judge.answer_relevance(item["question"], answer.text) if supported else 0.0) if item["evidence"] else None,
        "citations": metrics.mean(any(metrics.has_quote({"filename": c["filename"], "text": c["context"]}, e) for e in item["evidence"]) for c in answer.citations) if supported else None,
        "passages": [f"{h.chunk.filename} | {h.chunk.location}" for h in hits], "cited": [f"{c['filename']} | {c['location']}" for c in answer.citations],
        "kind": answer.retrieval.kind, "queries": answer.retrieval.queries[1:],
        "retrieval_seconds": round(answer.retrieval.seconds, 4), "generation_seconds": round(answer.generation_seconds, 3), "total_seconds": round(answer.total_seconds, 3),
    }


def run(config, split="test", limit=None, answers=True, steps=True, progress=None):
    """Run an experiment. `progress(share, text)` is called after every question. Returns a plain dictionary."""
    # Without query transformation in the settings, the steps that need the language model are left out.
    plan = [(n, s, c if config.query_mode != "off" else {**c, "query_mode": "off"}) for n, s, c in STEPS if config.query_mode != "off" or "Query trans" not in n]
    items, say, started = load_questions(split, limit), progress or (lambda share, text: None), time.perf_counter()
    say(0.0, "Indexing the sample documents")
    config = prepare(config, lambda text: say(0.0, text))
    chunks = get_store(config).chunks()
    result = {"created": datetime.now().isoformat(timespec="seconds"), "split": split, "questions": len(items), "top_k": config.top_k,
              "documents": len({c.document_id for c in chunks.values()}), "chunks": len(chunks),
              "settings": {k: getattr(config, k) for k in ("llm_model", "embedding_model", "reranker_model", "device", "temperature", "chunk_size", "chunk_overlap", "top_k",
                           "candidates", "rerank_pool", "dense_weight", "keyword_weight", "rrf_k", "contextual", "hybrid", "rerank", "query_mode", "neighbours", "verify_answers")}}
    work = (len(items) * 8 if answers else 0) + (len(items) * len(plan) if steps else 0) or len(items) * 2
    done = 0

    def tick(amount, text):
        nonlocal done
        done += amount
        say(min(done / work, 0.99), text)

    with OllamaClient(config) as llm:
        if not llm.has_model(llm.models()):
            raise LLMError(f"The model {config.llm_model} is not installed. Run: ollama pull {config.llm_model}")
        warm_up(config, llm)
        if answers:
            judge, rows = Judge(llm), {"baseline": [], "advanced": []}
            for number, item in enumerate(items, 1):
                # The systems take turns to go first, so that neither gains from a warm cache.
                for system in ("baseline", "advanced") if number % 2 else ("advanced", "baseline"):
                    rows[system].append(run_answers(config, system, item, llm, judge, chunks))
                tick(8, f"Question {number} of {len(items)}")
            result["judge"] = judge.known_pairs(chunks.values())
        else:
            rows = {s: [{**r, "type": i["type"]} for r, i in zip(run_retrieval(config, s, items, llm, lambda: tick(1, "Searching")), items)] for s in ("baseline", "advanced")}
        result["systems"] = {s: {"summary": metrics.summarise(r), "rows": r} for s, r in rows.items()}
        result["difference"] = {name: d for name, *_ in metrics.MEASURES if (d := metrics.difference(rows["baseline"], rows["advanced"], name))}
        if steps:
            result["steps"] = [{"name": name, **metrics.summarise(run_retrieval(config.with_(**changes), system, items, llm, lambda n=name: tick(1, n)))}
                               for name, system, changes in plan]
    result["seconds"] = round(time.perf_counter() - started, 1)
    say(1.0, "Finished")
    return result


def print_result(result):
    k = result["top_k"]
    print(f"\n{'':<42}{'Baseline':>10}{'Advanced':>10}{'Change':>10}   95% interval")
    for name, label, *_ in metrics.MEASURES:
        a, b = (result["systems"][s]["summary"].get(name) for s in ("baseline", "advanced"))
        d = result["difference"].get(name)
        if a is not None and d:
            print(f"{label.format(k=k):<42}{a:>10.3f}{b:>10.3f}{d['change']:>+10.3f}   {d['low']:+.3f} to {d['high']:+.3f}")
    for step in result.get("steps", []):
        print(f"{step['name']:<42} R {step['recall']:.3f}  P {step['precision']:.3f}  MRR {step['mrr']:.3f}  nDCG {step['ndcg']:.3f}  {step['retrieval_seconds']:.3f} s")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", choices=["dev", "test", "all"], default="test")
    parser.add_argument("--limit", type=int, help="use only this many questions")
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument("--no-steps", action="store_true", help="do not measure each technique")
    parser.add_argument("--set", action="append", default=[], metavar="name=value", help="change a setting, for example --set top_k=3")
    args = parser.parse_args()
    import os

    config = Config.from_env({**os.environ, **{f"RAG_{k.strip().upper()}": v for k, v in (pair.split("=", 1) for pair in args.set)}})
    last = ""

    def show(share, text):
        nonlocal last
        if text != last:
            print(f"{share:4.0%} {text}", flush=True)
            last = text
    result = run(config, args.split, args.limit, not args.retrieval_only, not args.no_steps, show)
    print_result(result)
    REPORTS.mkdir(exist_ok=True)
    name = f"{args.split}{'_retrieval' if args.retrieval_only else ''}.json"
    (REPORTS / name).write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    Library(config).save_experiment(f"{args.split.capitalize()} questions{', retrieval only' if args.retrieval_only else ''}", result)


if __name__ == "__main__":
    main()
