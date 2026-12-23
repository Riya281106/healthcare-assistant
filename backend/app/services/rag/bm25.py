"""Small BM25 keyword search (no model, no network, nothing written to disk)."""

import math
import re
from collections import Counter

_WORD = re.compile(r"[a-z0-9]+|[\u0900-\u097F]+")

_STOP = set("""a about after all also am an and any are as at be been being but by can could did do does
doing for from had has have having he her here hers him his how i if in into is it its just me
more most my no not of on once only or other our out over own please same she should so some
such tell than that the their them then there these they this those through to too under until
up very was we were what when where which while who why will with would you your feel feeling
get got having help need want know say says take taking""".split())


def tokenize(text: str) -> list:
    words = []
    for word in _WORD.findall((text or "").lower()):
        if word in _STOP or len(word) < 2:
            continue
        # Very light stemming so "headaches" matches "headache".
        if len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "is", "us")):
            word = word[:-1]
        words.append(word)
    return words


def search(query: str, documents: list, top_k: int = 4, min_match: float = 0.34) -> list:
    """
    `documents` is a list of strings. Returns [(index, score)] best first.
    A document must contain at least `min_match` of the query's distinct terms,
    so one shared common word is not treated as relevant.
    """
    terms = set(tokenize(query))
    if not terms or not documents:
        return []

    tokenized = [tokenize(d) for d in documents]
    average = sum(len(t) for t in tokenized) / len(tokenized) or 1
    frequency = Counter(term for tokens in tokenized for term in set(tokens))
    total = len(tokenized)

    scored = []
    for index, tokens in enumerate(tokenized):
        counts = Counter(tokens)
        matched = [t for t in terms if counts[t]]
        if not matched or len(matched) / len(terms) < min_match:
            continue
        score = 0.0
        for term in matched:
            idf = math.log(1 + (total - frequency[term] + 0.5) / (frequency[term] + 0.5))
            tf = counts[term]
            score += idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * len(tokens) / average))
        scored.append((index, score))

    scored.sort(key=lambda item: -item[1])
    return scored[:top_k]
