"""Query transformation with the language model: follow-up questions, several wordings, and questions with several parts."""
import json
import logging
import re

from ..errors import LLMError

logger = logging.getLogger(__name__)

FOLLOW_UP = """Rewrite the last question so that it can be understood without the conversation.
Put the missing topic from the earlier question into it. If it is already complete, or it starts a new topic, repeat it
unchanged. Do not answer it. Do not add facts. Return only the question, in the same language.

Examples:
Earlier question: When does the library open on weekdays?
Last question: And on Sundays?
Result: When does the library open on Sundays?

Earlier question: When does the library open on weekdays?
Last question: Who repairs the lift?
Result: Who repairs the lift?"""

TRANSFORM = """You prepare a question for a search in company documents. Do not answer it and do not add facts.
kind: "simple" if it asks one thing, "complex" if it needs several separate facts or compares things, "ambiguous" if it can mean different things.
queries: 2 or 3 short English search queries.
- simple: say it in other words, with the formal terms that a document would use.
- complex: one query for each fact that is needed. Repeat the full name of the thing in each query.
- ambiguous: one query for each possible meaning."""

SCHEMA = {"type": "object", "required": ["kind", "queries"], "properties": {
    "kind": {"type": "string", "enum": ["simple", "complex", "ambiguous"]},
    "queries": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"type": "string"}}}}
SEVERAL = re.compile(r"\b(?:and|or|compare|compared|difference|versus|vs|both|each|than|between|which of|aur|ya)\b|\?.+\?|,", re.IGNORECASE)


def stand_alone(llm, history, question):
    """Turn "and for managers?" into a question that can be searched."""
    if not history:
        return question
    earlier = next((m["content"][:400] for m in reversed(history) if m["role"] == "user"), "")
    talk = "\n".join(f"{m['role']}: {m['content'][:400]}" for m in history[-4:])
    try:
        text = llm.complete([{"role": "system", "content": FOLLOW_UP},
                             {"role": "user", "content": f"Conversation:\n{talk}\n\nEarlier question: {earlier}\nLast question: {question}\nResult:"}], 80)
    except LLMError as error:
        logger.warning("The follow-up question was not rewritten: %s", error)
        return question
    line = (text.strip().strip('"').splitlines() or [""])[0].strip()
    return line if 3 <= len(line) <= 400 else question


def needs_transformation(question):
    """Several parts, or too short to be clear. Only these are worth the extra call in "auto" mode."""
    return bool(SEVERAL.search(question)) or len(question.split()) <= 5 or not question.isascii()


def transform(llm, question):
    """Return (kind, extra queries). If the model is not available, the search goes on with the question alone."""
    try:
        data = json.loads(llm.complete([{"role": "system", "content": TRANSFORM}, {"role": "user", "content": question}], 160, SCHEMA))
        queries = [" ".join(q.split())[:300] for q in data["queries"] if q.strip()]
        return data["kind"], [q for q in dict.fromkeys(queries) if q.lower() != question.lower()][:3]
    except (LLMError, ValueError, KeyError, TypeError) as error:
        logger.warning("The question was not transformed: %s", error)
        return "simple", None
