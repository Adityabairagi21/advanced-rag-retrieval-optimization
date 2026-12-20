"""BM25 keyword search. It finds exact terms, codes and names that embeddings can miss."""
import re

import numpy as np
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, CountVectorizer

QUESTION_WORDS = {"does", "did", "tell", "explain", "kya", "hai", "ka", "ki", "ke", "kitna", "kitni", "kitne"}
STOP_WORDS = ENGLISH_STOP_WORDS | QUESTION_WORDS
TOKEN = re.compile(r"[^\W_]+(?:[-.][^\W_]+)*")


def tokenize(text):
    """Lower-case words without stop words, with plain plurals folded together."""
    words = []
    for word in TOKEN.findall(text.lower()):
        if word in STOP_WORDS:
            continue
        if len(word) > 4 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
            word = word[:-1]
        words.append(word)
    return words


class KeywordIndex:
    def __init__(self, chunks, k1=1.5, b=0.75):
        self.chunks = chunks
        self.vocabulary, self.weights = {}, None
        texts = [f"{chunk.section} {chunk.text}" for chunk in chunks]
        if not any(tokenize(text) for text in texts):
            return
        vectorizer = CountVectorizer(analyzer=tokenize)
        counts = vectorizer.fit_transform(texts).tocsc().astype(np.float64)
        lengths = np.asarray(counts.sum(axis=1)).ravel()
        frequency = np.diff(counts.indptr)
        idf = np.log(1 + (len(chunks) - frequency + 0.5) / (frequency + 0.5))
        norm = k1 * (1 - b + b * lengths / lengths.mean())
        rows = counts.indices
        columns = np.repeat(np.arange(counts.shape[1]), frequency)
        counts.data = idf[columns] * counts.data * (k1 + 1) / (counts.data + norm[rows])
        self.vocabulary, self.weights, self.idf = vectorizer.vocabulary_, counts, idf

    def search(self, query, limit):
        """Return [(chunk, score, share of the query's terms that the chunk contains)]."""
        terms = set(tokenize(query))
        known = [self.vocabulary[t] for t in terms if t in self.vocabulary]
        if not known:
            return []
        matrix = self.weights[:, known].toarray()
        scores = matrix.sum(axis=1)
        order = np.argsort(-scores, kind="stable")[:limit]
        return [(self.chunks[i], float(scores[i]), float((matrix[i] > 0).sum()) / len(terms))
                for i in order if scores[i] > 0]
