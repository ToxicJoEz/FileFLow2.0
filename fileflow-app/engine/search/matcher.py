import re
import regex
from typing import List, Tuple, Union
from .normalize import normalize, normalize_with_map, original_span

# Matching runs on Arabic-normalised text (see normalize.py); highlights are cut
# from the original block, so snippets show the document's own spelling.


def _fuzzy_errors(keyword, tolerance):
    size = len(keyword)
    if tolerance == 1:  # Strict
        return 0 if size <= 6 else 1
    if tolerance == 3:  # Loose
        return 1 if size <= 3 else 2 if size <= 6 else 3
    return 0 if size <= 3 else 1 if size <= 6 else 2  # Normal (2)


def _standard_pattern(term, case_sensitive, whole_word):
    flags = 0 if case_sensitive else re.IGNORECASE
    escaped = re.escape(term)
    return re.compile(r'\b' + escaped + r'\b' if whole_word else escaped, flags)


def _fuzzy_pattern(term, case_sensitive, errors):
    flags = 0 if case_sensitive else regex.IGNORECASE
    return regex.compile(fr"\b(?=\w)(?:{regex.escape(term)}){{e<={errors}}}(?<=\w)\b", flags)


def _highlight(text, spans):
    """spans: sorted, non-overlapping (start, end, fuzzy) on the original text."""
    parts = []
    position = 0
    for start, end, fuzzy in spans:
        if start < position:
            continue
        tag = 'FUZZY_HIGHLIGHT' if fuzzy else 'HIGHLIGHT'
        parts.append(text[position:start])
        parts.append(f'[{tag}]{text[start:end]}[/{tag}]')
        position = end
    parts.append(text[position:])
    return ''.join(parts)


def _search(texts, keywords, options, fuzzy):
    results = []
    match_all = options.get("match_all", False)
    case_sensitive = options.get("case_sensitive", False)
    whole_word = options.get("whole_word", False)
    exclude_keywords = options.get("exclude_keywords", [])
    tolerance = options.get("fuzzy_tolerance", 2)

    kw_patterns = {}
    for kw in keywords:
        term = normalize(kw)
        if fuzzy:
            kw_patterns[kw] = (_fuzzy_pattern(term, case_sensitive, _fuzzy_errors(term, tolerance)), term)
        else:
            kw_patterns[kw] = (_standard_pattern(term, case_sensitive, whole_word), term)

    ex_patterns = []
    for ex in exclude_keywords:
        term = normalize(ex)
        if fuzzy:
            ex_patterns.append(_fuzzy_pattern(term, case_sensitive, _fuzzy_errors(term, 2)))
        else:
            ex_patterns.append(_standard_pattern(term, case_sensitive, whole_word))

    found_keywords = set()

    for location, block in texts:
        searchable, starts = normalize_with_map(block)
        if any(pattern.search(searchable) for pattern in ex_patterns):
            return []

        covered_spans = []
        for kw, (pat, term) in kw_patterns.items():
            matches = list(pat.finditer(searchable))
            if not matches:
                continue
            found_keywords.add(kw)
            has_new_match = False
            for m in matches:
                start, end = m.span()
                if not any(max(start, cs) < min(end, ce) for cs, ce in covered_spans):
                    covered_spans.append((start, end))
                    has_new_match = True
            if has_new_match:
                folded = term.lower()
                spans = []
                for m in matches:
                    begin, finish = original_span(block, starts, *m.span())
                    spans.append((begin, finish, fuzzy and m.group(0).lower() != folded))
                results.append({
                    "location": location,
                    "keyword": kw,
                    "context": _highlight(block, spans)
                })

    if match_all and len(found_keywords) < len(keywords):
        return []
    return results


def standard_search_in_text(texts: List[Tuple[Union[int, str], str]], keywords: List[str], options: dict) -> List[dict]:
    return _search(texts, keywords, options, fuzzy=False)


def fuzzy_search_in_text(texts: List[Tuple[Union[int, str], str]], keywords: List[str], options: dict) -> List[dict]:
    return _search(texts, keywords, options, fuzzy=True)


def search_in_text(texts: List[Tuple[Union[int, str], str]], keywords: List[str], options: dict) -> List[dict]:
    search_type = options.get("search_type", "standard")
    if search_type == "fuzzy":
        return fuzzy_search_in_text(texts, keywords, options)
    return standard_search_in_text(texts, keywords, options)
