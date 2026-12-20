"""Clean extracted text without changing its meaning."""
import re
import unicodedata

LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl"}
# U+200C and U+200D are kept: Hindi and other Indian scripts need them.
INVISIBLE = re.compile(r"[\u00ad\u200b\u200e\u200f\u202a-\u202e\u2060-\u2069\ufeff]")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
SPACES = re.compile(r"[ \t\u00a0\u2000-\u200a\u202f\u3000]+")
LIST_ITEM = re.compile(r"^\s*([-*•◦▪–]|\(?\d{1,3}[.)]|\(?[a-zA-Z][.)])\s+")
BROKEN_SENTENCE = re.compile(r"(?<=[^\n|]{45})(?<=[a-z0-9,;])\n\n(?=[a-z])")
WRAPPED_LINE = 45


def clean_text(text):
    """Normalise one page or section. Punctuation, numbers and symbols are kept.

    NFC is used, not NFKC, because NFKC would turn x² into x2.
    """
    for symbol, letters in LIGATURES.items():
        text = text.replace(symbol, letters)
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = CONTROL.sub("", INVISIBLE.sub("", text))
    text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)
    lines = [SPACES.sub(" ", line).strip() for line in text.split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", _join_wrapped(lines))
    # Some PDF files store every line as its own paragraph: join a sentence that was cut in two.
    return BROKEN_SENTENCE.sub(" ", text).strip()


def _join_wrapped(lines):
    """Join lines that were only broken because the page was not wide enough."""
    result, last_length = [], 0
    for line in lines:
        wrapped = last_length >= WRAPPED_LINE and line and "|" not in line and not LIST_ITEM.match(line)
        if wrapped:
            result[-1] = f"{result[-1]} {line}"
        else:
            result.append(line)
        last_length = len(line)
    return "\n".join(result)


def edge_key(line):
    """A header or footer line with its numbers hidden, so "Page 3 of 9" is equal on every page."""
    return re.sub(r"\d+", "#", " ".join(line.lower().split()))
