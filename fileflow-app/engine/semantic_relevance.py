"""Conservative E5 retrieval acceptance, independent of model/runtime dependencies.

Scores are ranking signals, never probabilities. These defaults were checked on
English/Arabic positives and unrelated prose/tabular negatives, not a universal
semantic truth test. Both tests are needed: raw cosine alone favors generic rows.
"""
import math
import re

import numpy as np

MIN_SIMILARITY = 0.78
MIN_QUERY_MARGIN = 0.035
MIN_SHORT_QUERY_MARGIN = 0.06

def usable_text(text):
    return sum(c.isalpha() for c in text) >= 2

def is_short(text):
    # Very short fragments have little context and need stronger query evidence.
    return sum(c.isalpha() for c in text) < 40 and len(re.findall(r"[^\W_]+", text, re.UNICODE)) < 3

def relevance(query, reference, passage, text=None):
    """Scalar form of score_passages, kept for single-passage checks."""
    if len(query) != len(reference) or len(query) != len(passage):
        raise ValueError('Incompatible semantic vectors.')
    similarity = sum(a*b for a,b in zip(query, passage))
    baseline = sum(a*b for a,b in zip(reference, passage))
    margin = similarity - baseline
    if not math.isfinite(similarity) or not math.isfinite(margin):
        return None
    minimum = MIN_SHORT_QUERY_MARGIN if text is not None and is_short(text) else MIN_QUERY_MARGIN
    if similarity < MIN_SIMILARITY or margin < minimum:
        return None
    return margin

# A description must stand out from the rest of the searched folder. In a folder that
# is all about one topic (say, game reviews), any game-ish description scores well
# against the generic reference everywhere; the true answers still sit far above
# that folder's typical passage. Only used once the folder is big enough to measure.
STANDOUT_Z = 2.5
STANDOUT_MIN_PASSAGES = 200


class LibrarySpread:
    """Running mean and spread of query similarity over every scored passage."""

    def __init__(self):
        self.count = 0
        self.total = 0.0
        self.squares = 0.0

    def add(self, similarities):
        values = np.asarray(similarities, dtype=np.float64)
        values = values[np.isfinite(values)]
        self.count += int(values.size)
        self.total += float(values.sum())
        self.squares += float((values * values).sum())

    def measured(self):
        return self.count >= STANDOUT_MIN_PASSAGES

    def standout(self, similarity):
        """How many spreads above the folder's typical passage; None until measured."""
        if not self.measured():
            return None
        mean = self.total / self.count
        spread = math.sqrt(max(self.squares / self.count - mean * mean, 0.0))
        if spread < 1e-6:
            return None
        return (similarity - mean) / spread

    def stands_out(self, similarity):
        value = self.standout(similarity)
        return value is None or value >= STANDOUT_Z


def score_passages(query, reference, vectors, short, min_margin=MIN_QUERY_MARGIN, spread=None):
    """Score every passage of a file with one matrix multiply.

    `vectors` is an (n, d) array, `short` an (n,) boolean array. Returns
    (indexes, margins, similarities) for accepted passages only. `spread`
    (a LibrarySpread) also records every similarity for the standout check.
    """
    probe = np.asarray([query, reference], dtype=np.float32).T
    if len(vectors) == 0:
        empty = np.zeros(0, dtype=np.float32)
        return np.zeros(0, dtype=np.int64), empty, empty
    if vectors.ndim != 2 or vectors.shape[1] != probe.shape[0]:
        raise ValueError('Incompatible semantic vectors.')
    scores = vectors.astype(np.float32, copy=False) @ probe
    similarity = scores[:, 0]
    margin = similarity - scores[:, 1]
    if spread is not None:
        spread.add(similarity)
    minimum = np.where(short, max(MIN_SHORT_QUERY_MARGIN, min_margin), min_margin)
    accepted = np.isfinite(margin) & (similarity >= MIN_SIMILARITY) & (margin >= minimum)
    indexes = np.flatnonzero(accepted)
    return indexes, margin[indexes], similarity[indexes]
