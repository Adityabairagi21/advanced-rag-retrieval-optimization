"""Split the segments of a document into chunks of whole paragraphs, or whole sentences where a paragraph is too long.

A chunk never crosses a page or section, so its place in the document is always exact.
"""
import re

from .types import Chunk

ABBREVIATION = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|Prof|St|No|Nos|Fig|Eq|Sec|Vol|vs|etc|approx|Rs|e\.g|i\.e)|\b[A-Z])\.$")
SENTENCE_END = re.compile(r"(?<=[.!?\u0964])[\"')\]]?\s+(?=[\"'(\[]?[A-Z0-9\u0900-\u097f])")


def split_sentences(text):
    """Split into sentences. Line breaks also end a sentence, for lists and tables."""
    sentences = []
    for line in filter(None, (line.strip() for line in text.split("\n"))):
        start = 0
        for match in SENTENCE_END.finditer(line):
            if ABBREVIATION.search(line[start:match.start()].strip()):
                continue
            sentences.append(line[start:match.end()].strip())
            start = match.end()
        if line[start:].strip():
            sentences.append(line[start:].strip())
    return sentences


def _units(text, size, count):
    """Pieces that stay whole, each with the separator in front of it and its number of tokens."""
    for paragraph in filter(None, (p.strip() for p in re.split(r"\n\s*\n", text))):
        tokens = count(paragraph)
        if tokens <= size:
            yield paragraph, "\n\n", tokens
            continue
        separator = "\n\n"
        for line in paragraph.split("\n"):
            for sentence in split_sentences(line):
                tokens = count(sentence)
                if tokens <= size:
                    yield sentence, separator, tokens
                    separator = " "
                    continue
                for word in sentence.split():
                    for start in range(0, len(word), 200):  # a very long string without spaces
                        piece = word[start:start + 200]
                        yield piece, "" if start else separator, count(piece)
                        separator = " "
            separator = "\n"


def _tail(text, limit, count):
    """The last whole sentences of a chunk that fit in the overlap."""
    kept, total = [], 0
    for sentence in reversed(split_sentences(text)):
        total += count(sentence)
        if total > limit:
            break
        kept.insert(0, sentence)
    return " ".join(kept)


def split_text(text, size, overlap, count):
    chunks, current, total = [], "", 0
    for unit, separator, tokens in _units(text, size, count):
        if current and total + tokens > size:
            chunks.append(current)
            current = _tail(current, min(overlap, size - tokens), count)
            total = count(current) if current else 0
        current = f"{current}{separator}{unit}" if current else unit
        total += tokens
    return [*chunks, current] if current else chunks


def chunk_segments(segments, document_id, size, overlap, count, **metadata):
    chunks = []
    for segment in segments:
        for text in split_text(segment.text, size, overlap, count):
            chunks.append(Chunk(document_id, len(chunks), text, segment.page, segment.section, segment.kind, **metadata))
    return chunks
