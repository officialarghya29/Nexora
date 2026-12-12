"""Lightweight TF-IDF / token similarity helpers (no embeddings)."""

from __future__ import annotations

import re

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9'&.-]*")

STOPWORDS = frozenset(
    """
    a an the and or but if while of to in on at for from by with without about into
    over after before is are was were be been being this that these those it its as
    has have had do does did not no than then so we you they he she i our your their
    says said new news report reports according will would can could may might
    """.split()
)


def _singularize(token: str) -> str:
    """Small rule-based singularizer so 'engineers' matches 'engineer'.

    The rules prefer forms that keep common verb/noun pairs together:
    raises/raise, announces/announce, boxes/box, businesses/business.
    """
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith("sses"):
        # businesses -> business, classes -> class
        return token[:-2]
    if len(token) > 4 and token.endswith(("ches", "shes", "xes", "zes", "oes")):
        # launches -> launch, boxes -> box, heroes -> hero
        return token[:-2]
    if len(token) > 4 and token.endswith("es"):
        # raises -> raise, announces -> announce, houses -> house
        if token[:-1].endswith("e"):
            return token[:-1]
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall((text or "").lower()):
        # The pattern permits punctuation inside tokens (f-prime, 1.5) but a
        # sentence-final period must not become part of the token.
        token = raw.rstrip("'&.-")
        if token and token not in STOPWORDS:
            tokens.append(_singularize(token))
    return tokens


def significant_tokens(text: str) -> set[str]:
    return {token for token in tokenize(text) if len(token) > 2}


def title_similarity(title_a: str, title_b: str) -> float:
    """Jaccard similarity over significant title tokens."""
    tokens_a = significant_tokens(title_a)
    tokens_b = significant_tokens(title_b)
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)


def text_similarity(text_a: str, text_b: str) -> float:
    """TF-IDF cosine similarity between two documents."""
    if not (text_a or "").strip() or not (text_b or "").strip():
        return 0.0
    try:
        matrix = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 2),
            sublinear_tf=True,
            min_df=1,
        ).fit_transform([text_a, text_b])
    except ValueError:
        return 0.0
    if matrix.shape[0] < 2:
        return 0.0
    return float(cosine_similarity(matrix[0], matrix[1])[0][0])


def similarity_matrix(texts: list[str]) -> list[list[float]]:
    """Return a dense TF-IDF cosine matrix for a corpus (empty corpus -> [])."""
    if len(texts) < 2:
        return [[1.0] for _ in texts]
    try:
        matrix = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 2),
            sublinear_tf=True,
            min_df=1,
        ).fit_transform(texts)
    except ValueError:
        return [[1.0 if i == j else 0.0 for j in range(len(texts))] for i in range(len(texts))]
    dense = cosine_similarity(matrix)
    return [[float(value) for value in row] for row in dense]
