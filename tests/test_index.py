"""Chunks, the embedding cache, and the library of documents."""
import re

from ragapp.chunking import chunk_segments, split_text
from ragapp.embeddings import get_embedder
from ragapp.types import Segment
from ragapp.vector_store import KINDS, get_store


def words(text):
    return len(text.split())


TEXT = "\n\n".join(" ".join(f"Sentence {p}.{s} has exactly seven words here." for s in range(9)) for p in range(6))


def test_chunks_respect_the_size_and_lose_nothing():
    chunks = split_text(TEXT, 50, 10, words)
    assert all(words(c) <= 50 for c in chunks)
    for sentence in re.findall(r"Sentence \d\.\d", TEXT):
        assert any(sentence in c for c in chunks)


def test_chunks_overlap_with_whole_sentences():
    long = " ".join(f"This is sentence number {n} of one long paragraph." for n in range(30))
    chunks = split_text(long, 40, 12, words)
    for left, right in zip(chunks, chunks[1:]):
        assert left.endswith(right.split(".")[0] + ".")


def test_text_without_spaces_is_split():
    chunks = split_text("x" * 2000, 100, 0, len)
    assert "".join(chunks).replace(" ", "") == "x" * 2000


def test_a_chunk_never_crosses_a_page():
    chunks = chunk_segments([Segment("One.", 1, "A"), Segment("Two.", 2, "B")], "d", 100, 10, words, filename="x.pdf")
    assert [(c.page, c.section, c.text) for c in chunks] == [(1, "A", "One."), (2, "B", "Two.")]


def test_embeddings_come_from_the_cache(empty):
    embedder = get_embedder(empty.config)
    first = embedder.encode(["alpha", "beta", "alpha"])
    assert embedder.computed == 2
    assert (embedder.encode(["beta", "alpha", "gamma"])[1] == first[0]).all() and embedder.computed == 3


def test_same_file_is_not_processed_twice(empty):
    first, new = empty.add("a.txt", b"The office opens at nine.")
    again, second = empty.add("copy of a.txt", b"The office opens at nine.")
    assert new and not second and again["id"] == first["id"] and len(empty.documents()) == 1


def test_reprocessing_does_not_double_the_chunks(empty):
    document, _ = empty.add("a.txt", b"The office opens at nine.")
    empty.process(document["id"])
    store = get_store(empty.config)
    assert [store.collections[k].count() for k in KINDS] == [1, 1]


def test_delete_removes_everything(empty):
    document, _ = empty.add("a.txt", b"The office opens at nine.")
    path = empty.path(document["id"])
    assert path.exists()
    empty.delete(document["id"])
    store = get_store(empty.config)
    assert not path.exists() and not empty.documents() and not store.chunks() and store.collections["contextual"].count() == 0


def test_a_bad_file_stays_visible_and_can_be_tried_again(empty):
    document, _ = empty.add("bad.pdf", b"no pdf")
    assert document["status"] == "failed" and "damaged" in document["message"]
    again, new = empty.add("bad.pdf", b"no pdf")
    assert new and again["id"] == document["id"] and len(empty.documents()) == 1


def test_progress_reaches_the_end(empty):
    steps = []
    empty.add("a.txt", b"The office opens at nine.", lambda share, text: steps.append(share))
    assert steps == sorted(steps) and steps[-1] == 1.0


def test_settings_are_kept(empty):
    empty.save_settings({"top_k": 7, "hybrid": False})
    assert empty.settings() == {"top_k": 7, "hybrid": False}
