"""Passages -> prompt -> language model -> checks -> answer with citations. Both systems use exactly this code."""
import json
import logging
import re
import time
from dataclasses import dataclass, field

from ..embeddings import get_embedder
from ..errors import LLMError, RagError
from ..retrieval import retrieve
from ..retrieval.query import stand_alone
from ..types import Retrieval
from . import checks, prompts
from .guard import remove_injections
from .llm import OllamaClient

logger = logging.getLogger(__name__)
ANSWERED, PARTIAL, CONFLICT, CLARIFY, REFUSED, ERROR = "answered", "partial", "conflict", "clarify", "refused", "error"
STATUS_LINE = re.compile(r"^\W*STATUS\W+(ANSWERED|PARTIAL|CONFLICT|CLARIFY|NOT[_ ]FOUND)\b(.*)", re.IGNORECASE)
NO_DOCUMENTS = "There are no indexed documents yet. Add a document first, then ask again."
NO_MATCH = "No passage matches the filters. Change or clear the filters and ask again."
NOT_STATED = "The documents do not contain an answer to this question. Related passages were found, but they do not state it."
NOT_VERIFIED = "The documents do not contain a clear answer. A draft was written, but it could not be confirmed in the sources, so it is not shown."
REMOVED_PART = "A part of the answer was removed because the documents do not support it."


@dataclass
class Answer:
    status: str
    text: str
    citations: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    retrieval: Retrieval | None = None
    question: str = ""
    rewrite_seconds: float = 0.0
    generation_seconds: float = 0.0
    total_seconds: float = 0.0


def ask(config, question, system="advanced", filters=None, history=None, llm=None):
    """Answer one question. Yields ("stage", name), ("token", text) and, last, ("answer", Answer)."""
    started, client, retrieval, rewrite = time.perf_counter(), llm or OllamaClient(config), None, 0.0
    searched = question
    try:
        yield "stage", "Searching the documents"
        if history:
            searched = stand_alone(client, history, question)
            rewrite = time.perf_counter() - started
        retrieval = retrieve(system, config, searched, filters, client)
        if retrieval.hits:
            answer = yield from _answer(config, client, retrieval)
        else:
            answer = Answer(REFUSED, NO_MATCH if filters else NO_DOCUMENTS)
    except RagError as error:
        answer = Answer(ERROR, str(error))
    finally:
        if llm is None:
            client.http.close()
    answer.retrieval, answer.question, answer.rewrite_seconds = retrieval, searched, rewrite
    answer.total_seconds = time.perf_counter() - started
    yield "answer", answer


def _answer(config, llm, retrieval):
    started, flagged = time.perf_counter(), 0
    for hit in retrieval.hits:
        hit.context, removed = remove_injections(hit.context or hit.chunk.text)
        flagged += removed
    # The embedding model counts tokens a little differently from the language model, so leave a margin.
    budget = int((config.num_ctx - config.max_answer_tokens - 900) * 0.8)
    context, sources = prompts.build_context(retrieval.hits, budget, get_embedder(config).count_tokens)
    messages = prompts.build_messages(retrieval.question, context)
    yield "stage", "Writing the answer"
    status, text = yield from _generate(llm, messages)
    if status == REFUSED:
        quotes = _second_look(llm, messages, [h.context for h in sources])
        if quotes:
            follow_up = prompts.WITH_QUOTES.format(quotes="\n".join(f"- {quote}" for quote in quotes))
            status, text = yield from _generate(llm, [*messages, {"role": "assistant", "content": "STATUS: NOT_FOUND"}, {"role": "user", "content": follow_up}])
    yield "stage", "Checking the answer against the sources"
    answer = _check(config, llm, status, text, sources, retrieval.question)
    if flagged:
        answer.notes.append(f"{flagged} line(s) in the documents looked like instructions to the assistant and were ignored.")
    if len(sources) < len(retrieval.hits):
        answer.notes.append(f"{len(retrieval.hits) - len(sources)} passage(s) did not fit in the model's context window.")
    answer.generation_seconds = time.perf_counter() - started
    return answer


def _generate(llm, messages):
    """Stream one reply. The text is held back until the status line is complete."""
    raw, status = "", None
    for piece in llm.stream(messages):
        raw += piece
        if status is None:
            if "\n" not in raw.strip() and len(raw) < 120:
                continue
            status, rest = _split_status(raw)
            if rest and status != REFUSED:
                yield "token", rest + raw[len(raw.rstrip()):]  # keep the space before the next word
        elif status != REFUSED:
            yield "token", piece
    status, text = _split_status(raw)
    if not text and status != REFUSED:
        raise LLMError("The language model returned an empty answer. Try again.")
    return status, text


def _second_look(llm, messages, texts):
    """Small models give up too early on questions with several parts. Only quotes that really are in the sources count."""
    talk = [*messages, {"role": "assistant", "content": "STATUS: NOT_FOUND"}, {"role": "user", "content": prompts.SECOND_LOOK}]
    try:
        quotes = json.loads(llm.complete(talk, 250, prompts.SECOND_LOOK_SCHEMA))["quotes"]
    except (LLMError, ValueError, KeyError, TypeError) as error:
        logger.warning("The second look was skipped: %s", error)
        return []
    plain = [" ".join(text.lower().split()) for text in texts]
    return [q for q in quotes if len(q) >= 15 and any(" ".join(q.lower().split()).rstrip(".") in text for text in plain)]


def _split_status(raw):
    raw = raw.strip()
    match = STATUS_LINE.match(raw)
    if not match:
        return ANSWERED, raw
    name = match.group(1).upper().replace(" ", "_")
    return (REFUSED if name == "NOT_FOUND" else name.lower()), raw[match.end():].strip() or match.group(2).strip(" *.:-–")


def _check(config, llm, status, text, sources, question):
    if status == REFUSED:
        return Answer(REFUSED, NOT_STATED)
    texts = [f"{h.chunk.filename} {h.chunk.location}\n{h.context}" for h in sources]
    notes = []
    text, invalid = checks.remove_invalid_markers(text, len(sources))
    if invalid:
        notes.append(f"{invalid} citation(s) of sources that do not exist were removed.")
    if status == CLARIFY:
        return Answer(CLARIFY, checks.MARKER.sub("", text).strip(), notes=notes)
    sentences = []
    for s in checks.answer_sentences(text):
        plain = checks.MARKER.sub("", s)
        sentences.append(plain.replace(" .", ".").strip() if checks.says_missing(s) and not checks.numbers_in(plain) else s)
    if all(checks.says_missing(s) for s in sentences):
        return Answer(REFUSED, NOT_STATED)
    rejected = {i for i, s in enumerate(sentences) if checks.unknown_numbers(s, texts, question)}
    if rejected:
        notes.append(f"{len(rejected)} sentence(s) contained a number that is not in the sources.")
    if config.verify_answers:
        unsupported = checks.verify_with_model(llm, question, sentences, texts)
        if unsupported is None:
            notes.append("The second check by the model could not run.")
        else:
            notes.append(f"{len(sentences) - len(unsupported)} of {len(sentences)} sentence(s) were confirmed in the sources.")
            rejected |= unsupported
    kept = [s for i, s in enumerate(sentences) if i not in rejected]
    if kept and not checks.cited_numbers(" ".join(kept)):  # the model forgot its citations
        for i, sentence in enumerate(kept):
            number = checks.best_source(sentence, texts)
            if number:
                kept[i] = f"{sentence} [{number}]"
    used = list(dict.fromkeys(checks.cited_numbers(" ".join(kept))))
    if not used:
        return Answer(REFUSED, NOT_VERIFIED, notes=notes)
    if rejected:
        text, status = "\n\n".join([" ".join(kept), REMOVED_PART]), PARTIAL if status == ANSWERED else status
    elif set(checks.cited_numbers(text)) != set(used):
        text = " ".join(kept)
    if status == PARTIAL and not rejected and not any(checks.says_missing(s) for s in kept):
        status = ANSWERED
    new = {old: position for position, old in enumerate(used, 1)}
    text = checks.MARKER.sub(lambda m: "".join(f"[{new[int(n)]}]" for n in m.group(1).split(",")), text)
    return Answer(status, text, [{"number": new[old], **sources[old - 1].as_dict()} for old in used], notes)
