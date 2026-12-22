"""Which part of a semantic passage matched the description.

A semantic hit is a whole passage (up to ~380 model tokens), so on its own it
tells the user little. This module finds:

* the sentence (or clause) whose meaning is closest to the description, by
  embedding each sentence with the same local model and comparing it with the
  query vector, and
* words the passage shares with the description (simple stems, English and
  Arabic), which are cheap and shown even before the sentence scores arrive.

Spans are character offsets into the passage text the result already carries,
so the UI and the PDF preview can mark them without guessing. Pure Python plus
numpy; the model work goes through the worker's existing 'passages' request, so
older workers keep working.
"""
from collections import OrderedDict
import re
import unicodedata

import numpy as np

MAX_SENTENCE_CHARS = 240      # Longer sentences are split at commas/semicolons, then by words.
MIN_SENTENCE_WORDS = 4        # Shorter pieces join a neighbour; they carry too little meaning alone.
MAX_SENTENCES_PER_PASSAGE = 40
MAX_SENTENCES_PER_SEARCH = 480  # Bounds the extra model work on slow processors.
MAX_PASSAGES = 50
NEAR_BEST = 0.015             # A neighbour this close to the best sentence is marked with it.
CACHE_ENTRIES = 4000

_SENTENCE_END = re.compile(r'(?<=[.!?؟。！？])["”’)\]]*\s+|\n+|(?<=[;؛])\s+')
_CLAUSE = re.compile(r'(?<=[,،:;؛])\s+')
_WORD = re.compile(r'[^\W_]+', re.UNICODE)
_ARABIC_MARKS = re.compile('[ً-ٰٟـ]')

_STOP = set('''
a an and are as at be been but by can could did do does for from had has have how i if in into is it its
me my no not of on or our so than that the their them then there these they this those to was we were
what when where which who why will with would you your about any all also more most some such very
document documents file files text information find show looking look search something things thing
في من على الى إلى عن مع هذا هذه ذلك التي الذي الذين ما ماذا هل او أو ثم كان كانت يكون لا لم لن قد كل بعض
'''.split())

_focus_cache = OrderedDict()


def _words(text):
    return [m.group() for m in _WORD.finditer(text)]


def _stem(word):
    word = unicodedata.normalize('NFKC', word).casefold()
    word = _ARABIC_MARKS.sub('', word).replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ة', 'ه').replace('ى', 'ي')
    if any('؀' <= c <= 'ۿ' for c in word):
        for prefix in ('وال', 'بال', 'كال', 'فال', 'لل', 'ال'):
            if word.startswith(prefix) and len(word) - len(prefix) >= 3:
                word = word[len(prefix):]
                break
        for suffix in ('ات', 'ون', 'ين', 'ها', 'هم', 'ه', 'ي'):
            if word.endswith(suffix) and len(word) - len(suffix) >= 3:
                word = word[:-len(suffix)]
                break
        return word
    for suffix in ('ations', 'ation', 'ings', 'ing', 'edly', 'ies', 'ied', 'ed', 'ly', 's'):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[:-len(suffix)] + ('y' if suffix in ('ies', 'ied') else '')
            break
    # "game", "games", "gaming" -> "gam"; "boxes" -> "box".
    if word.endswith('e') and len(word) >= 4:
        word = word[:-1]
    return word


def query_stems(query):
    """Stems of the description's meaningful words."""
    stems = []
    for word in _words(query):
        folded = word.casefold()
        if folded in _STOP or len(folded) < 3 or folded.isdigit():
            continue
        stem = _stem(word)
        if len(stem) >= 3 and stem not in stems:
            stems.append(stem)
    return stems


def _same(stem, wanted):
    # Only the same stem: "steal" ~ "stealing", never "steal" ~ "stealth" (a different word).
    return stem == wanted


# Final ranking. Tuned with tools/semantic_bench (47 labelled searches, English and Arabic):
# results stopped drifting into neighbouring topics without losing real answers.
LEXICAL_BONUS = 0.03         # Added in proportion to the description's words found in the passage.
RELATIVE_WINDOW = 0.015       # Keep results this close to the best one...
STRONG_SCORE = 0.08          # ...or this strong on their own (broad searches keep many answers).
# One-word descriptions give the model little meaning to work with. Subword pieces
# then dominate, so "steal" scores passages about "stealth" as high as real theft.
SINGLE_WORD_MARGIN = 0.035    # Stricter than semantic_relevance.MIN_QUERY_MARGIN (0.035).
LOOKALIKE_MARGIN = 0.07      # A passage whose only link is a longer look-alike word needs more.


def word_overlap(stems, text):
    """Share of the description's meaningful words (as stems) that the passage contains."""
    if not stems:
        return 0.0
    present = {_stem(match.group()) for match in _WORD.finditer(text)}
    return sum(stem in present for stem in stems) / len(stems)


def rerank(query, candidates, limit, min_score, spread=None):
    """Final choice among the model's candidates.

    `candidates`: dicts with 'margin' (query-specific model score) and 'text'.
    Adds 'score' and returns the kept ones, best first. A passage that also
    contains the description's words gets a small bonus (the model alone mixes up
    near-topics), weak tails far below the best answer are dropped, and one-word
    descriptions are held to a higher bar. With `spread` (a LibrarySpread of the
    searched folder), a passage of a longer description must also stand out from
    that folder's typical passage; one-word descriptions already have their own
    stricter rules and naturally score close to everything.
    """
    stems = query_stems(query)
    one_word = single_word(query)
    kept = []
    for item in candidates:
        if one_word and item['margin'] < LOOKALIKE_MARGIN and lookalike_only(query, item['text']):
            continue    # "steal" must not return passages that only mention "stealth".
        if spread is not None and not one_word and not spread.stands_out(item.get('similarity', 1.0)):
            continue    # Typical for this folder, not an answer to the description.
        item['score'] = item['margin'] + LEXICAL_BONUS * word_overlap(stems, item['text'])
        if item['score'] >= (max(min_score, SINGLE_WORD_MARGIN) if one_word else min_score):
            kept.append(item)
    kept.sort(key=lambda item: item['score'], reverse=True)
    if kept:
        best = kept[0]['score']
        kept = [item for item in kept if item['score'] >= best - RELATIVE_WINDOW or item['score'] >= STRONG_SCORE]
    return kept[:limit]


def single_word(query):
    return len(query_stems(query)) == 1 and len(_words(query)) <= 2


def lookalike_only(query, text):
    """True when the passage holds a longer word that starts like the one-word description
    ("stealth" for "steal") but no form of the word itself ("steal", "steals", "stealing")."""
    stems = query_stems(query)
    if len(stems) != 1:
        return False
    wanted = stems[0]
    raw = unicodedata.normalize('NFKC', _words(query)[0] if _words(query) else '').casefold()
    lookalike = False
    for match in _WORD.finditer(text):
        word = unicodedata.normalize('NFKC', match.group()).casefold()
        if _stem(word) == wanted:
            return False
        if len(raw) >= 3 and word.startswith(raw) and len(word) > len(raw):
            lookalike = True
    return lookalike


def term_spans(text, stems, limit=40):
    """[start, end] of words in `text` that share a stem with the description."""
    if not stems:
        return []
    spans = []
    for match in _WORD.finditer(text):
        if len(match.group()) < 3:
            continue
        stem = _stem(match.group())
        if any(_same(stem, wanted) for wanted in stems):
            spans.append([match.start(), match.end()])
            if len(spans) >= limit:
                break
    return spans


def _word_count(text):
    return len(_words(text))


def _split_long(text, start, end):
    """Split one over-long span at clause marks, then every ~30 words."""
    pieces = []
    cursor = start
    for match in _CLAUSE.finditer(text, start, end):
        if match.start() - cursor >= 60:
            pieces.append((cursor, match.start()))
            cursor = match.end()
    pieces.append((cursor, end))
    out = []
    for a, b in pieces:
        while b - a > MAX_SENTENCE_CHARS:
            words = list(_WORD.finditer(text, a, b))
            if len(words) < 2 * MIN_SENTENCE_WORDS:
                break
            cut = words[min(30, len(words) // 2)].start()
            out.append((a, cut))
            a = cut
        out.append((a, b))
    return out


def sentence_spans(text):
    """(start, end) of each sentence-like piece of a passage, trimmed of spaces."""
    raw = []
    cursor = 0
    for match in _SENTENCE_END.finditer(text):
        raw.append((cursor, match.start()))
        cursor = match.end()
    raw.append((cursor, len(text)))
    spans = []
    for start, end in raw:
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if end <= start:
            continue
        spans.extend(_split_long(text, start, end) if end - start > MAX_SENTENCE_CHARS else [(start, end)])
    # Fold fragments ("Fig. 3", a lone heading word) into the next piece, or the previous one at the end.
    merged = []
    pending = None
    for start, end in spans:
        if pending is not None:
            start = pending
            pending = None
        if _word_count(text[start:end]) < MIN_SENTENCE_WORDS:
            pending = start
            continue
        merged.append([start, end])
    if pending is not None:
        if merged:
            merged[-1][1] = spans[-1][1]
        else:
            merged.append([pending, spans[-1][1]])
    return [tuple(span) for span in merged[:MAX_SENTENCES_PER_PASSAGE]]


def _pick(spans, scores):
    """The best span, widened to a neighbour that scores almost as well."""
    best = int(np.argmax(scores))
    start, end = spans[best]
    top = float(scores[best])
    for neighbour in (best - 1, best + 1):
        if 0 <= neighbour < len(spans) and top - float(scores[neighbour]) <= NEAR_BEST:
            start, end = min(start, spans[neighbour][0]), max(end, spans[neighbour][1])
            break
    return start, end, top


def _cache_get(key):
    value = _focus_cache.get(key)
    if value is not None:
        _focus_cache.move_to_end(key)
    return value


def _cache_put(key, value):
    _focus_cache[key] = value
    _focus_cache.move_to_end(key)
    while len(_focus_cache) > CACHE_ENTRIES:
        _focus_cache.popitem(last=False)


def add_terms(matches, query):
    """Mark the description's words in each match. Cheap; safe for live updates."""
    stems = query_stems(query)
    for match in matches:
        match['terms'] = term_spans(match.get('context') or '', stems)


def add_focus(matches, query, query_vector, embed, model_key=''):
    """Set match['focus'] = {'start', 'end', 'text'} on the best sentence of each passage.

    `matches` are ranked best first. `embed(texts)` returns one vector (or None
    when the model skipped a text) per text, embedded as passages. Passages with
    a single sentence are focused whole without asking the model.
    """
    query_vector = np.asarray(query_vector, dtype=np.float32)
    jobs = []           # (match, spans, cache key)
    texts = []
    for match in matches[:MAX_PASSAGES]:
        text = match.get('context') or ''
        # A table passage starts with its column names; the answer is one of the rows.
        spans = [span for span in sentence_spans(text) if not text.startswith('Columns:', span[0])] or sentence_spans(text)
        if not spans:
            continue
        key = (model_key, query, text)
        cached = _cache_get(key)
        if cached is not None:
            match['focus'] = dict(cached)
            continue
        if len(spans) == 1:
            start, end = spans[0]
            match['focus'] = {'start': start, 'end': end, 'text': text[start:end]}
            _cache_put(key, match['focus'])
            continue
        if len(texts) + len(spans) > MAX_SENTENCES_PER_SEARCH:
            break
        jobs.append((match, spans, key, len(texts)))
        texts.extend(text[start:end] for start, end in spans)
    if not texts:
        return
    vectors = embed(texts)
    for match, spans, key, offset in jobs:
        scores = []
        for i in range(len(spans)):
            vector = vectors[offset + i]
            scores.append(-1.0 if vector is None else float(np.dot(np.asarray(vector, dtype=np.float32), query_vector)))
        if max(scores) <= -1.0:
            continue
        start, end, _score = _pick(spans, np.asarray(scores))
        text = match['context']
        match['focus'] = {'start': start, 'end': end, 'text': text[start:end]}
        _cache_put(key, match['focus'])
