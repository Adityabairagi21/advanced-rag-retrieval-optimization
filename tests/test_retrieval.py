"""Baseline and advanced retrieval on the sample documents."""
import json

import pytest

from ragapp.retrieval import Filters, advanced, hybrid, rerank, retrieve
from ragapp.retrieval.advanced import _join
from ragapp.retrieval.query import needs_transformation, stand_alone
from ragapp.vector_store import get_store


def ids(library, *names):
    return tuple(d["id"] for d in library.documents() if d["name"] in names)


def test_baseline_is_one_plain_vector_search(library, config):
    result = retrieve("baseline", config, "How many days of annual leave do employees get?")
    assert len(result.hits) == config.top_k and "21 days" in result.hits[0].chunk.text
    assert list(result.steps) == ["Vector search"] and all(h.keyword_rank is None and h.rerank_score is None for h in result.hits)
    assert [h.similarity for h in result.hits] == sorted((h.similarity for h in result.hits), reverse=True)


def test_fusion_by_hand():
    scores = hybrid.fuse([(1.0, ["a", "b"]), (2.0, ["b", "c"])], k=60)
    assert list(scores) == ["b", "c", "a"]
    assert scores["b"] == pytest.approx(1 / 62 + 2 / 61) and scores["a"] == pytest.approx(1 / 61)


def test_keyword_search_finds_codes(library, config):
    result = retrieve("advanced", config.with_(rerank=False, query_mode="off", dense_weight=0), "SP-2215")
    assert "SP-2215" in result.hits[0].chunk.text and result.hits[0].keyword_rank == 1


def test_weights_change_the_order(library, config):
    off = config.with_(rerank=False, query_mode="off")
    question = "What does H2 mean?"
    dense = [h.chunk.id for h in retrieve("advanced", off.with_(keyword_weight=0), question).candidates]
    words = [h.chunk.id for h in retrieve("advanced", off.with_(dense_weight=0), question).candidates]
    assert dense != words


def test_context_separates_equal_manuals(library, config):
    """The warranty text of both manuals is the same. Only the document name tells them apart."""
    for name, months in (("F20", "24"), ("F40", "36")):
        hit = retrieve("advanced", config.with_(query_mode="off"), f"How long is the warranty of the FlowMeter {name}?").hits[0]
        assert name in hit.chunk.filename and f"{months} months" in hit.chunk.text


def test_reranking_shows_the_order_before_and_after(library, config):
    result = retrieve("advanced", config.with_(query_mode="off"), "What is the fee for repeating the installer test?")
    pool = [h for h in result.candidates if h.rerank_score is not None]
    assert len(pool) == config.rerank_pool and sorted(h.rank_before for h in pool) == list(range(1, len(pool) + 1))
    assert [h.rerank_score for h in pool] == sorted((h.rerank_score for h in pool), reverse=True)


@pytest.mark.parametrize("system", ["baseline", "advanced"])
def test_filters(library, config, system):
    config = config.with_(query_mode="off")

    def found(**rules):
        return [h.chunk for h in retrieve(system, config, "How long is the warranty?", Filters(**rules)).hits]
    assert {c.filename for c in found(documents=ids(library, "FlowMeter_F20_Manual.pdf"))} == {"FlowMeter_F20_Manual.pdf"}
    assert {c.file_type for c in found(types=("xlsx", "xls"))} == {"xlsx", "xls"}
    assert {c.page for c in found(page_from=3, page_to=3)} == {3}
    assert all("warranty" in c.section.lower() for c in found(section="warranty"))
    assert {c.author for c in found(author="product")} == {"Product team"}
    assert all("2026-01-01" <= c.date <= "2026-03-31" for c in found(date_from="2026-01-01", date_to="2026-03-31"))
    combined = found(types=("pdf",), section="Warranty", date_from="2025-08-01")
    assert [c.filename for c in combined] == ["FlowMeter_F40_Manual.pdf"]
    assert found(section="no such section") == []


def test_python_and_chroma_filters_agree(library, config):
    store = get_store(config)
    chunks = store.chunks()
    for f in (Filters(types=("pdf",)), Filters(page_to=2), Filters(page_from=2), Filters(date_to="2025-12-31"), Filters(author="hr"), Filters(section="sheet", types=("xls",))):
        stored = set(store.collections["contextual"].get(where=f.where(chunks.values()), include=[])["ids"])
        assert stored == {c.id for c in chunks.values() if f.matches(c)} and stored


def test_query_transformation(library, config, llm):
    model = llm(transform=json.dumps({"kind": "complex", "queries": ["warranty of the FlowMeter F20", "warranty of the FlowMeter F40"]}))
    result = retrieve("advanced", config, "Compare the warranty of both flow meters", llm=model)
    assert result.kind == "complex" and len(result.queries) == 3
    assert {"FlowMeter_F20_Manual.pdf", "FlowMeter_F40_Manual.pdf"} <= {h.chunk.filename for h in result.hits[:2]}


def test_simple_questions_do_not_cost_a_model_call(library, config, llm):
    model = llm(transform='{"kind": "simple", "queries": ["x"]}')
    retrieve("advanced", config, "What is the part number of the power board?", llm=model)
    assert not model.calls
    assert needs_transformation("What is the bonus?") and needs_transformation("Compare the price of the F20 with the price of the F40")


def test_search_works_without_the_language_model(library, config, llm):
    result = retrieve("advanced", config, "Warranty of the F20 and the F40?", llm=llm())
    assert result.hits and "not available" in result.notes[0]


def test_search_works_without_the_reranker(library, config, monkeypatch):
    monkeypatch.setattr(advanced, "get_reranker", lambda config: None)
    result = retrieve("advanced", config.with_(query_mode="off"), "What is the bonus for a rating of 5?")
    assert result.hits and "reranking model is not available" in result.notes[0]


def test_reranker_that_cannot_load_gives_none(config):
    assert rerank.get_reranker(config.with_(reranker_model=str(config.storage) + "/missing")) is None


def test_neighbours_keep_the_citation_exact(empty):
    text = " ".join(f"Rule {n} says that door {n} is closed at night by the guard on duty." for n in range(60))
    empty.add("rules.txt", text.encode())
    hit = retrieve("advanced", empty.config.with_(query_mode="off"), "Who closes door 30?").hits[0]
    assert hit.chunk.text in hit.context.replace("\n", " ") and len(hit.context) > len(hit.chunk.text)
    assert len(set(s for s in hit.context.split(". "))) == len(hit.context.split(". "))  # the overlap is not repeated


def test_join_removes_the_overlap():
    assert _join("One two three four five.", "three four five. Six.") == "One two three four five. Six."


def test_empty_library(empty):
    for system in ("baseline", "advanced"):
        assert retrieve(system, empty.config, "Anything?").hits == []


def test_follow_up_question(llm):
    history = [{"role": "user", "content": "How long is the warranty of the F20?"}, {"role": "assistant", "content": "24 months"}]
    assert stand_alone(llm(), history, "And the F40?") == "How long is the warranty of the F40?"
    assert stand_alone(llm(), [], "And the F40?") == "And the F40?"
