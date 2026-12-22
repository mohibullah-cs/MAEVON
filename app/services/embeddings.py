"""Local, dependency-light text embeddings.

Design decision
---------------
Neural embedding libraries (sentence-transformers / torch / onnxruntime) do not reliably
ship wheels for every new Python release, and they need large model downloads. MAEVON
therefore uses a deterministic *feature-hashing* embedder built on NumPy only:

* stop-word removal and light suffix stemming (so "organised" ~ "organisation"),
* word unigrams + bigrams (phrase awareness),
* character 3-grams inside longer words (tolerates typos and word-form changes),
* signed hashing into a fixed 2048-dimension vector, L2-normalised.

Cosine similarity between these vectors measures *lexical/sub-word overlap*, not deep
semantics. Optional AI query expansion (see rag.expand_query) bridges synonyms when a
Groq key is configured. The `Embedder` interface is intentionally tiny so a neural model
can be swapped in later; use "Re-index all" after changing the embedder.
"""
from __future__ import annotations

import re
import zlib

import numpy as np

DIM = 2048
EMBEDDER_NAME = "hash-ngram-v1"

_STOP = set(
    """a about above after again against all also am an and any are as at be because been before being
    below between both but by can could did do does doing down during each few for from further had has
    have having he her here hers him his how i if in into is it its just me more most my no nor not of off
    on once only or other our ours out over own same she should so some such than that the their theirs
    them then there these they this those through to too under until up very was we were what when where
    which while who whom why will with would you your yours get got much many like make tell say said please
    show give find want need something thing things""".split()
)
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_SUFFIXES = ("ations", "ation", "ingly", "ments", "ment", "ness", "ings", "ing", "edly", "ed", "es", "s", "ly")


def _stem(word: str) -> str:
    if len(word) <= 3:
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    for suf in _SUFFIXES:
        if word.endswith(suf) and len(word) - len(suf) >= 3:
            return word[: -len(suf)]
    return word


def tokenize(text: str) -> list[str]:
    return [_stem(t) for t in _TOKEN.findall(text.lower()) if t not in _STOP and len(t) > 1]


def _features(text: str):
    tokens = tokenize(text)
    for t in tokens:
        yield t, 1.0
        if len(t) >= 5:
            for i in range(len(t) - 2):
                yield "#" + t[i : i + 3], 0.22
    for a, b in zip(tokens, tokens[1:]):
        yield a + " " + b, 0.7


class HashEmbedder:
    name = EMBEDDER_NAME
    dim = DIM

    def embed(self, text: str) -> np.ndarray:
        vec = np.zeros(DIM, dtype=np.float32)
        counts: dict[str, float] = {}
        for feat, weight in _features(text):
            counts[feat] = counts.get(feat, 0.0) + weight
        for feat, weight in counts.items():
            h = zlib.crc32(feat.encode("utf-8"))
            sign = 1.0 if (h >> 31) & 1 == 0 else -1.0
            vec[h % DIM] += sign * (1.0 + np.log(weight) if weight > 1 else weight)
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec

    def embed_many(self, texts: list[str]) -> list[np.ndarray]:
        return [self.embed(t) for t in texts]

    @staticmethod
    def to_bytes(vec: np.ndarray) -> bytes:
        return np.asarray(vec, dtype=np.float32).tobytes()

    @staticmethod
    def from_bytes(blob: bytes) -> np.ndarray:
        return np.frombuffer(blob, dtype=np.float32)


EMBEDDER = HashEmbedder()
