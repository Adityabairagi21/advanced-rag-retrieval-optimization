"""Check a generated answer against its sources before it is trusted."""
import json
import logging
import re

from ..chunking import split_sentences
from ..errors import LLMError
from ..retrieval.keyword import tokenize
from .prompts import VERIFY, VERIFY_SCHEMA

logger = logging.getLogger(__name__)
MARKER = re.compile(r"\[(\d{1,2}(?:\s*,\s*\d{1,2})*)\]")
NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")
ABSENCE = re.compile(
    r"\b(?:do|does|did|is|are|was|were)(?: not|n't)(?: \w+)? (?:state|specif|mention|contain|say|provide|give|includ|list|confirm|describe|stated|found|available)"
    r"|\bno (?:information|mention|details?|statement)\b|\bcannot be (?:determined|confirmed|answered)\b|^missing\b|\black(?:s)? (?:any )?(?:information|mention)",
    re.IGNORECASE)
WORDS = {word: str(n) for n, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split())}
WORDS |= {"thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80", "ninety": "90"}


def cited_numbers(text):
    return [int(n) for group in MARKER.findall(text) for n in group.split(",")]


def remove_invalid_markers(text, source_count):
    """Delete citations of sources that do not exist. Returns the text and how many were deleted."""
    removed = 0

    def fix(match):
        nonlocal removed
        numbers = [int(n) for n in match.group(1).split(",")]
        valid = [n for n in numbers if 1 <= n <= source_count]
        removed += len(numbers) - len(valid)
        return "".join(f"[{n}]" for n in valid)

    return re.sub(r" +([.,;])", r"\1", MARKER.sub(fix, text)).strip(), removed


def numbers_in(text):
    """Numbers as plain strings: 1,500 -> 1500, 04 -> 4, fourteen -> 14."""
    found = set()
    for number in NUMBER.findall(text):
        plain = number.replace(",", "")
        found.add((plain.rstrip("0").rstrip(".") if "." in plain and ":" not in plain else plain).lstrip("0") or "0")
    found.update(WORDS[word] for word in re.findall(r"[a-z]+", text.lower()) if word in WORDS)
    return found


def unknown_numbers(sentence, sources, question):
    """Numbers in a sentence that are in none of the given texts."""
    sentence = MARKER.sub("", re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", sentence))
    digits = numbers_in(" ".join(NUMBER.findall(sentence)))
    known = numbers_in(question).union(*(numbers_in(text) for text in sources)) if sources else numbers_in(question)
    return digits - known


def best_source(sentence, sources):
    """The source (1-based) that shares the most words with a sentence, or None."""
    words = set(tokenize(MARKER.sub("", sentence)))
    if not words:
        return None
    shares = [len(words & set(tokenize(text))) / len(words) for text in sources]
    best = max(range(len(shares)), key=shares.__getitem__, default=None)
    return best + 1 if best is not None and shares[best] >= 0.5 else None


def verify_with_model(llm, question, sentences, sources):
    """Check each sentence on its own against the sources it cites, or all sources if it cites none.

    Returns the positions of unsupported sentences, or None if the check could not run.
    """
    unsupported = set()
    for position, sentence in enumerate(sentences):
        numbers = cited_numbers(sentence)
        passages = [sources[n - 1] for n in numbers] if numbers else sources
        prompt = VERIFY.format(passages="\n---\n".join(passages), question=question,
                               statement=MARKER.sub("", sentence).strip())
        try:
            if not json.loads(llm.complete([{"role": "user", "content": prompt}], 20, VERIFY_SCHEMA))["supported"]:
                unsupported.add(position)
        except (LLMError, ValueError, KeyError, TypeError) as error:
            logger.warning("The answer check by the model failed: %s", error)
            return None
    return unsupported


def says_missing(sentence):
    """True for a sentence that only says what the documents do not contain."""
    return bool(ABSENCE.search(MARKER.sub("", sentence)))


def answer_sentences(text):
    """Sentences of an answer. Citations that stand after a full stop stay with their sentence."""
    sentences = []
    for sentence in split_sentences(re.sub(r"([.!?])\s*((?:\[\d{1,2}\]\s*)+)", r" \2\1 ", text)):
        if not MARKER.sub("", sentence).strip(" .") and sentences:
            sentences[-1] += f" {sentence}"
        else:
            sentences.append(re.sub(r"\s+([.!?])", r"\1", re.sub(r"\]\s+\[", "][", sentence)))
    return sentences
