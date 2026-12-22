"""Conservative prefilter: False must never hide a match from the text matcher."""
import re
import zipfile
import codecs
from html import unescape
from pathlib import Path
from typing import List
from collections import OrderedDict
from .encoding import detect_file, is_utf8

_XML_CACHE = OrderedDict()
_XML_CACHE_BYTES = 0
_XML_CACHE_LIMIT = 32 * 1024 * 1024


def _fold_ascii_equivalents(text):
    return text.replace('İ', 'i').replace('ı', 'i').replace('ſ', 's').replace('K', 'k')


def _normalized_xml(key, raw, ext):
    global _XML_CACHE_BYTES
    if key in _XML_CACHE:
        _XML_CACHE.move_to_end(key)
        return _XML_CACHE[key]
    separator = ' ' if ext == '.epub' else ''
    text = re.sub(r'<[^>]+>', separator, raw.decode('utf-8', errors='ignore'))
    if ext != '.epub':
        text = unescape(text)
    if ext == '.xlsx':
        text = re.sub(r'_x([0-9a-fA-F]{4})_', lambda m: chr(int(m[1], 16)), text)
    value = (text.encode('utf-8'), _fold_ascii_equivalents(text).lower().encode('utf-8'))
    size = sum(map(len, value))
    if size <= _XML_CACHE_LIMIT:
        _XML_CACHE[key] = value
        _XML_CACHE_BYTES += size
    while _XML_CACHE and (_XML_CACHE_BYTES > _XML_CACHE_LIMIT or len(_XML_CACHE) > 128):
        _, evicted = _XML_CACHE.popitem(last=False)
        _XML_CACHE_BYTES -= sum(map(len, evicted))
    return value


def quick_check_file(file_path: Path, keywords: List[str], match_all=False,
                     case_sensitive=False, exclude_keywords=None) -> bool:
    # Exclusions and word boundaries are deliberately left to the real matcher.
    # Unicode case folding and decoded invalid bytes cannot be checked with bytes.lower().
    keywords = list(dict.fromkeys(keywords))
    if not keywords or any(not kw.isascii() for kw in keywords):
        return True
    # Digits can match Arabic-Indic digits after normalisation (see normalize.py).
    if any(any(c.isdigit() for c in kw) for kw in keywords):
        return True
    if not case_sensitive:
        keywords = list(dict.fromkeys(kw.lower() for kw in keywords))
    needles = [kw.encode('utf-8') for kw in keywords]
    if not case_sensitive:
        needles = [kw.lower() for kw in needles]
    found = set()

    def scan(stream):
        overlap = max(map(len, needles)) - 1
        previous = b''
        decoder = codecs.getincrementaldecoder('utf-8')(errors='ignore')
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            # Carry incomplete UTF-8 sequences across chunk boundaries. This matches
            # extraction without falling back to a full scan on ordinary Unicode files.
            text = decoder.decode(chunk)
            if not case_sensitive and not text.isascii():
                text = _fold_ascii_equivalents(text)
            data = previous + text.encode('utf-8')
            if not case_sensitive:
                data = data.lower()
            found.update(kw for kw in needles if kw in data)
            if (len(found) == len(needles)) if match_all else bool(found):
                return True
            previous = data[-overlap:] if overlap else b''
        return False

    try:
        if file_path.suffix.lower() in {'.docx', '.xlsx', '.epub'}:
            # XML joins runs, decodes entities and can turn numeric cells into Python
            # values. Preserve the cheap raw positive path, normalize only negatives.
            # Control characters and queries made only from scalar-value characters
            # may be synthesized by the parser (tabs, dates, numbers, booleans).
            if any(any(c.isspace() and c != ' ' for c in kw) for kw in keywords):
                return True
            ext = file_path.suffix.lower()
            if ext == '.xlsx' and any(set(kw.lower()) <= set('0123456789.+-einfatrulsdy,: ') for kw in keywords):
                return True
            with zipfile.ZipFile(file_path) as archive:
                stat = file_path.stat()
                if ext == '.docx':
                    names = ['word/document.xml']
                elif ext == '.xlsx':
                    names = [n for n in archive.namelist() if n == 'xl/sharedStrings.xml' or n.startswith('xl/worksheets/sheet') and n.endswith('.xml')]
                else:
                    names = [n for n in archive.namelist() if n.endswith(('.html', '.xhtml', '.htm'))]
                for name in names:
                    key = (str(file_path), stat.st_mtime_ns, stat.st_size, name)
                    if key not in _XML_CACHE:
                        raw = archive.read(name)
                        if b'\x00' in raw:
                            return True  # UTF-16 XML needs its document parser.
                        data = raw if case_sensitive else raw.lower()
                        found.update(kw for kw in needles if kw in data)
                        if len(found) == len(needles) if match_all else bool(found):
                            return True
                        value = _normalized_xml(key, raw, ext)
                    else:
                        _XML_CACHE.move_to_end(key)
                        value = _XML_CACHE[key]
                    data = value[0 if case_sensitive else 1]
                    found.update(kw for kw in needles if kw in data)
                    if len(found) == len(needles) if match_all else bool(found):
                        return True
                return len(found) == len(needles) if match_all else bool(found)
        elif file_path.suffix.lower() in {'.txt', '.csv', '.json', '.xml', '.md', '.html', '.htm', '.js', '.jsx', '.ts', '.tsx', '.py', '.css', '.java', '.c', '.cpp', '.cs', '.go', '.rs', '.php', '.rb', '.sh'}:
            # CSV parsing can normalize numbers, nulls and quoting, so use its parser.
            if file_path.suffix.lower() == '.csv' and any(
                    any((c.isspace() and c != ' ') or c in '\"|' for c in kw)
                    or set(kw.lower()) <= set('0123456789.+-einfatrulsdy,: ')
                    for kw in keywords):
                return True
            # UTF-16 and legacy code pages are decoded by the extractor, not this byte scan.
            if not is_utf8(detect_file(file_path)):
                return True
            with file_path.open('rb') as stream:
                if scan(stream):
                    return True
            return len(found) == len(needles) if match_all else bool(found)
    except Exception:
        # Let the extractor report corrupt or inaccessible files instead of hiding them.
        return True
    return True
