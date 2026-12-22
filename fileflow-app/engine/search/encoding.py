"""Detect the text encoding of plain-text files (UTF-8/16/32, Windows code pages).

Windows tools often write UTF-16 (Notepad "Unicode", PowerShell, regedit) or a
legacy code page such as Windows-1256 for Arabic. Reading those as UTF-8 gives
empty or garbled text, so files are sniffed before they are read.
"""
import codecs

SAMPLE_BYTES = 256 * 1024

_BOMS = (
    (codecs.BOM_UTF32_LE, 'utf-32'), (codecs.BOM_UTF32_BE, 'utf-32'),
    (codecs.BOM_UTF8, 'utf-8-sig'),
    (codecs.BOM_UTF16_LE, 'utf-16'), (codecs.BOM_UTF16_BE, 'utf-16'),
)


def _utf16_without_bom(sample):
    """UTF-16 text without a BOM has a NUL in nearly every other byte."""
    if len(sample) < 4:
        return None
    even = sample[0::2].count(0)
    odd = sample[1::2].count(0)
    half = len(sample) // 2
    if odd > half * 0.4 and even < half * 0.05:
        return 'utf-16-le'
    if even > half * 0.4 and odd < half * 0.05:
        return 'utf-16-be'
    return None


def detect_bytes(sample, complete=True):
    """Best encoding name for this sample. `complete` means it is the whole file."""
    for bom, name in _BOMS:
        if sample.startswith(bom):
            return name
    guess = _utf16_without_bom(sample)
    if guess:
        return guess
    try:
        codecs.getincrementaldecoder('utf-8')().decode(sample, final=complete)
        return 'utf-8'
    except UnicodeDecodeError:
        pass
    try:
        from charset_normalizer import from_bytes
        best = from_bytes(sample).best()
        if best is not None and best.encoding:
            return codecs.lookup(best.encoding).name
    except Exception:
        pass
    return 'utf-8'  # Read with replacement characters rather than failing.


def detect_file(path):
    with open(path, 'rb') as stream:
        sample = stream.read(SAMPLE_BYTES)
        complete = len(sample) < SAMPLE_BYTES or not stream.read(1)
    return detect_bytes(sample, complete)


def is_utf8(name):
    return codecs.lookup(name).name in ('utf-8', 'ascii')
