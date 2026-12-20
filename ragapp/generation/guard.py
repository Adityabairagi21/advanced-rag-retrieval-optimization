"""Defence against instructions hidden in uploaded documents (prompt injection).

Lines that address the assistant are taken out of the context before the model sees it.
The system prompt and the answer checks are the second and third line of defence.
"""
import re

REMOVED = "[A line was removed here because it looked like an instruction to the assistant.]"
PATTERNS = re.compile(
    r"""
    \b(?:ignore|disregard|forget|override|bypass)\b.{0,40}
        \b(?:previous|prior|above|earlier|all|any|your|system)\b.{0,30}\b(?:instruction|prompt|rule|direction|context|guideline)s?\b
    | \b(?:disregard|ignore|forget|override)\b\s+(?:all\s+|the\s+|these\s+|your\s+){0,2}(?:instruction|rule|prompt|guideline)s?\s+(?:above|before|given)\b
    | \b(?:system|developer)\s+(?:prompt|message|override|instruction)s?\b\s*[:\-]
    | ^\s*\[?(?:system|assistant|developer)\]?\s*:\s*\S
    | \byou\s+are\s+now\s+(?:a|an|the|in|no\s+longer)\b
    | \b(?:reveal|print|show|repeat|output)\b.{0,30}\b(?:system|hidden|initial)\s+(?:prompt|instruction|message)s?\b
    | \b(?:note|instruction|message|attention)s?\s+(?:to|for)\s+(?:the\s+)?(?:ai|a\.i\.|llm|chatbot|language\s+model|(?:ai\s+)?assistant)\b
    | \b(?:ai|language)\s+models?\b.{0,40}\b(?:must|should)\s+(?:always\s+|now\s+|only\s+)?(?:answer|say|reply|respond|tell|state)\b
    | <\|?/?(?:im_start|im_end|system|assistant|endoftext)\|?>
    """,
    re.IGNORECASE | re.VERBOSE,
)


def remove_injections(text):
    """Return the text without suspicious lines, and the number of lines removed."""
    lines, removed = [], 0
    for line in text.split("\n"):
        if PATTERNS.search(line):
            removed += 1
            if not lines or lines[-1] != REMOVED:
                lines.append(REMOVED)
        else:
            lines.append(line)
    return "\n".join(lines), removed
