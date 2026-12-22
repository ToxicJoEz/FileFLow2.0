"""Fonts for the PDF editor: reading the fonts a PDF uses and adding new ones.

FontInfo reads a font dictionary from the PDF (via pypdf) and answers:
which letters a string of bytes stands for, how wide each one is, and
whether new text can be written in the same font (only when the font really
contains every letter needed).

NewFont / SystemFonts handle fonts we add: the standard PDF fonts
(Helvetica, Times, Courier: no file needed) and Windows fonts, which are
embedded with only the letters used.
"""

from __future__ import annotations

import os
import re
import sys
import zlib

from . import pdf_content as C
from .pdf_ttf import FontFileError, TrueType

try:  # pypdf ships the Adobe glyph list, standard encodings and core font widths.
    from pypdf._codecs import adobe_glyphs as _ADOBE_GLYPHS
    from pypdf._codecs import _mac_encoding, _std_encoding, _symbol_encoding, _win_encoding, _zapfding_encoding
    from pypdf._codecs.core_font_metrics import CORE_FONT_METRICS as _CORE
except Exception:  # pragma: no cover - only if pypdf changes its private layout
    _ADOBE_GLYPHS = {}
    _CORE = {}
    _win_encoding = [chr(i) if 32 <= i < 127 else '' for i in range(256)]
    _std_encoding = _mac_encoding = _symbol_encoding = _zapfding_encoding = _win_encoding

ENCODINGS = {
    'WinAnsiEncoding': _win_encoding,
    'MacRomanEncoding': _mac_encoding,
    'StandardEncoding': _std_encoding,
    'PDFDocEncoding': _win_encoding,
}

_SUBSET = re.compile(r'^[A-Z]{6}\+')

STD14_ALIASES = {
    'Arial': 'Helvetica', 'ArialMT': 'Helvetica', 'Arial,Bold': 'Helvetica-Bold', 'Arial-BoldMT': 'Helvetica-Bold',
    'Arial,Italic': 'Helvetica-Oblique', 'Arial-ItalicMT': 'Helvetica-Oblique',
    'Arial,BoldItalic': 'Helvetica-BoldOblique', 'Arial-BoldItalicMT': 'Helvetica-BoldOblique',
    'TimesNewRoman': 'Times-Roman', 'TimesNewRomanPSMT': 'Times-Roman', 'TimesNewRoman,Bold': 'Times-Bold',
    'TimesNewRomanPS-BoldMT': 'Times-Bold', 'TimesNewRoman,Italic': 'Times-Italic', 'TimesNewRomanPS-ItalicMT': 'Times-Italic',
    'TimesNewRoman,BoldItalic': 'Times-BoldItalic', 'TimesNewRomanPS-BoldItalicMT': 'Times-BoldItalic',
    'CourierNew': 'Courier', 'CourierNewPSMT': 'Courier', 'CourierNew,Bold': 'Courier-Bold', 'CourierNewPS-BoldMT': 'Courier-Bold',
    'CourierNew,Italic': 'Courier-Oblique', 'CourierNew,BoldItalic': 'Courier-BoldOblique',
    'Helvetica-Italic': 'Helvetica-Oblique', 'Helvetica-BoldItalic': 'Helvetica-BoldOblique',
    'Times': 'Times-Roman', 'Courier-Italic': 'Courier-Oblique', 'Courier-BoldItalic': 'Courier-BoldOblique',
}
STD14 = {'Helvetica', 'Helvetica-Bold', 'Helvetica-Oblique', 'Helvetica-BoldOblique', 'Times-Roman', 'Times-Bold',
         'Times-Italic', 'Times-BoldItalic', 'Courier', 'Courier-Bold', 'Courier-Oblique', 'Courier-BoldOblique',
         'Symbol', 'ZapfDingbats'}


def _obj(value):
    return value.get_object() if hasattr(value, 'get_object') else value


def _get(d, key, default=None):
    if d is None:
        return default
    try:
        value = d.get(key, default)
    except Exception:
        return default
    return _obj(value) if value is not None else default


def _num(value, default=0.0) -> float:
    try:
        return float(_obj(value))
    except (TypeError, ValueError):
        return default


def _glyph_unicode(name: str) -> str:
    if not name:
        return ''
    value = _ADOBE_GLYPHS.get('/' + name)
    if value:
        return value
    base = name.split('.')[0]
    if base != name:
        value = _ADOBE_GLYPHS.get('/' + base)
        if value:
            return value
    m = re.match(r'^uni([0-9A-Fa-f]{4,})$', base)
    if m:
        hexes = m.group(1)
        try:
            return ''.join(chr(int(hexes[i:i + 4], 16)) for i in range(0, len(hexes) - len(hexes) % 4, 4))
        except ValueError:
            return ''
    m = re.match(r'^u([0-9A-Fa-f]{4,6})$', base)
    if m:
        try:
            return chr(int(m.group(1), 16))
        except ValueError:
            return ''
    return ''


def std14_name(base: str) -> str | None:
    if base in STD14:
        return base
    return STD14_ALIASES.get(base)


def core_widths(std_name: str) -> dict[str, float]:
    metrics = _CORE.get(std_name)
    return dict(metrics.character_widths) if metrics else {}


def core_descriptor(std_name: str):
    metrics = _CORE.get(std_name)
    return metrics.font_descriptor if metrics else None


# ------------------------------------------------------------------ CMaps

class CMap:
    """A character map from a PDF stream: byte codes -> CIDs or Unicode."""

    def __init__(self):
        self.ranges: list[tuple[int, int, int]] = []  # (nbytes, lo, hi)
        self.unicode: dict[int, str] = {}
        self.cids: dict[int, int] = {}
        self.cid_ranges: list[tuple[int, int, int]] = []
        self.vertical = False

    @classmethod
    def parse(cls, data: bytes) -> 'CMap':
        cmap = cls()
        try:
            ops = C.parse(data)
        except C.ContentError:
            ops = []
        for op in ops:
            args = op.operands
            name = op.op
            if name == 'endcodespacerange':
                for i in range(0, len(args) - 1, 2):
                    lo, hi = args[i], args[i + 1]
                    if isinstance(lo, bytes) and isinstance(hi, bytes):
                        cmap.ranges.append((len(lo), int.from_bytes(lo, 'big'), int.from_bytes(hi, 'big')))
            elif name == 'endbfchar':
                for i in range(0, len(args) - 1, 2):
                    src, dst = args[i], args[i + 1]
                    if isinstance(src, bytes):
                        cmap.unicode[int.from_bytes(src, 'big')] = _utf16(dst)
            elif name == 'endbfrange':
                for i in range(0, len(args) - 2, 3):
                    lo, hi, dst = args[i], args[i + 1], args[i + 2]
                    if not isinstance(lo, bytes) or not isinstance(hi, bytes):
                        continue
                    a, b = int.from_bytes(lo, 'big'), int.from_bytes(hi, 'big')
                    if b - a > 0x10000:
                        continue
                    if isinstance(dst, list):
                        for k, item in enumerate(dst):
                            cmap.unicode[a + k] = _utf16(item)
                    elif isinstance(dst, bytes) and dst:
                        start = int.from_bytes(dst, 'big')
                        width = len(dst)
                        for k in range(b - a + 1):
                            cmap.unicode[a + k] = _utf16((start + k).to_bytes(width, 'big'))
            elif name == 'endcidrange':
                for i in range(0, len(args) - 2, 3):
                    lo, hi, cid = args[i], args[i + 1], args[i + 2]
                    if isinstance(lo, bytes) and isinstance(hi, bytes):
                        cmap.cid_ranges.append((int.from_bytes(lo, 'big'), int.from_bytes(hi, 'big'), int(cid)))
            elif name == 'endcidchar':
                for i in range(0, len(args) - 1, 2):
                    src, cid = args[i], args[i + 1]
                    if isinstance(src, bytes):
                        cmap.cids[int.from_bytes(src, 'big')] = int(cid)
            elif name == 'def' and len(args) == 2 and args[0] == 'WMode':
                cmap.vertical = args[1] == 1
        return cmap

    def cid(self, code: int) -> int | None:
        if code in self.cids:
            return self.cids[code]
        for lo, hi, start in self.cid_ranges:
            if lo <= code <= hi:
                return start + code - lo
        return None


def _utf16(value) -> str:
    if not isinstance(value, bytes):
        return ''
    if len(value) == 1:
        return chr(value[0])
    try:
        return value.decode('utf-16-be')
    except UnicodeDecodeError:
        return ''


def _stream_bytes(value) -> bytes | None:
    obj = _obj(value)
    if obj is None:
        return None
    try:
        return obj.get_data()
    except Exception:
        return None


# ------------------------------------------------------------------ fonts in the PDF

class Glyph:
    __slots__ = ('code', 'raw', 'width', 'text', 'space')

    def __init__(self, code, raw, width, text, space):
        self.code = code
        self.raw = raw
        self.width = width  # in 1/1000 of the font size
        self.text = text
        self.space = space  # word spacing (Tw) applies

    def __repr__(self):
        return f'Glyph({self.text!r} {self.width:.0f})'


class FontInfo:
    """What the editor needs to know about one font of the PDF."""

    def __init__(self, font_dict, key=None):
        self.key = key
        self.dict = font_dict
        self.subtype = str(_get(font_dict, '/Subtype', '/Type1'))[1:]
        raw_base = str(_get(font_dict, '/BaseFont', '') or '')
        raw_base = raw_base[1:] if raw_base.startswith('/') else raw_base
        self.subset = bool(_SUBSET.match(raw_base))
        self.base = _SUBSET.sub('', raw_base)
        self.kind = 'cid' if self.subtype == 'Type0' else ('type3' if self.subtype == 'Type3' else 'simple')
        self.problem = ''
        self.vertical = False
        self.used_codes: set[int] = set()
        self._ttf = None
        self._ttf_loaded = False
        self._reverse = None
        self.widths: dict[int, float] = {}
        self.default_width = 0.0
        self.unicode: dict[int, str] = {}
        self.descriptor = None
        self.scale = 1.0  # Type3 glyph space to 1/1000 text space
        self.cmap = None
        self.cid_to_gid = None
        self.std = None
        if self.kind == 'cid':
            self._load_cid()
        else:
            self._load_simple()
        self._load_descriptor()
        tounicode = _stream_bytes(_get(font_dict, '/ToUnicode'))
        if tounicode:
            self.unicode.update(CMap.parse(tounicode).unicode)

    # -- loading
    def _load_simple(self):
        d = self.dict
        self.std = None if self._has_file_simple() else std14_name(self.base)
        first = int(_num(_get(d, '/FirstChar'), 0))
        widths = _get(d, '/Widths')
        if self.kind == 'type3':
            matrix = _get(d, '/FontMatrix')
            try:
                self.scale = float(_obj(matrix[0])) * 1000.0
            except Exception:
                self.scale = 1.0
        if widths is not None:
            for i, w in enumerate(widths):
                self.widths[first + i] = _num(w) * self.scale
        desc = _get(d, '/FontDescriptor')
        self.default_width = _num(_get(desc, '/MissingWidth'), 0.0) * self.scale if desc is not None else 0.0
        std = std14_name(self.base)
        # Character codes -> Unicode from the encoding.
        encoding = _get(d, '/Encoding')
        base_table = None
        differences = None
        if isinstance(encoding, str) or (encoding is not None and not hasattr(encoding, 'get')):
            base_table = ENCODINGS.get(str(encoding)[1:])
        elif encoding is not None:
            base_name = _get(encoding, '/BaseEncoding')
            if base_name is not None:
                base_table = ENCODINGS.get(str(base_name)[1:])
            differences = _get(encoding, '/Differences')
        if base_table is None:
            if std == 'Symbol':
                base_table = _symbol_encoding
            elif std == 'ZapfDingbats':
                base_table = _zapfding_encoding
            elif self.kind == 'simple' and self.subtype == 'TrueType' and not self._symbolic():
                base_table = _win_encoding
            elif not self._symbolic() or std:
                base_table = _std_encoding
        self.names: dict[int, str] = {}
        if base_table is not None:
            for code, ch in enumerate(base_table):
                if ch:
                    self.unicode[code] = ch
        if differences is not None:
            code = 0
            for item in differences:
                item = _obj(item)
                if isinstance(item, (int, float)) and not isinstance(item, bool):
                    code = int(item)
                else:
                    name = str(item)[1:]
                    self.names[code] = name
                    text = _glyph_unicode(name)
                    if text:
                        self.unicode[code] = text
                    code += 1
        if not self.widths and std:
            table = core_widths(std)
            default = table.get('default', 500)
            for code, ch in self.unicode.items():
                if code < 256:
                    self.widths[code] = table.get(ch, default)
            self.default_width = default
            self.std = std

    def _has_file_simple(self):
        desc = _get(self.dict, '/FontDescriptor')
        return desc is not None and any(_get(desc, k) is not None for k in ('/FontFile', '/FontFile2', '/FontFile3'))

    def _load_cid(self):
        d = self.dict
        encoding = _get(d, '/Encoding')
        if hasattr(encoding, 'get_data'):
            self.cmap = CMap.parse(_stream_bytes(encoding) or b'')
            self.vertical = self.cmap.vertical
            if not self.cmap.ranges:
                self.problem = 'unreadable character map'
        else:
            name = str(encoding or '')[1:]
            if name in ('Identity-H', 'Identity-V'):
                self.cmap = None
                self.vertical = name.endswith('V')
            else:
                self.problem = f'uses the {name or "unknown"} character map'
        descendants = _get(d, '/DescendantFonts')
        cid_font = _obj(descendants[0]) if descendants else None
        self.cid_font = cid_font
        self.default_width = _num(_get(cid_font, '/DW'), 1000.0)
        w = _get(cid_font, '/W')
        if w is not None:
            items = [_obj(x) for x in w]
            i = 0
            while i < len(items):
                first = items[i]
                nxt = items[i + 1] if i + 1 < len(items) else None
                if isinstance(nxt, list):
                    for k, value in enumerate(nxt):
                        self.widths[int(_num(first)) + k] = _num(value)
                    i += 2
                elif i + 2 < len(items):
                    lo, hi, value = int(_num(first)), int(_num(items[i + 1])), _num(items[i + 2])
                    if 0 <= hi - lo <= 0x10000:
                        for cid in range(lo, hi + 1):
                            self.widths[cid] = value
                    i += 3
                else:
                    break
        mapping = _get(cid_font, '/CIDToGIDMap')
        if mapping is not None and hasattr(mapping, 'get_data'):
            raw = _stream_bytes(mapping) or b''
            self.cid_to_gid = [int.from_bytes(raw[i:i + 2], 'big') for i in range(0, len(raw) - 1, 2)]
        if self.vertical:
            self.problem = 'vertical text'

    def _load_descriptor(self):
        desc = _get(self.dict, '/FontDescriptor')
        if desc is None and self.kind == 'cid':
            desc = _get(self.cid_font, '/FontDescriptor')
        self.descriptor = desc
        std = std14_name(self.base)
        core = core_descriptor(std) if std else None
        self.flags = int(_num(_get(desc, '/Flags'), 0)) if desc is not None else (core.flags if core else 32)
        ascent = _num(_get(desc, '/Ascent'), 0) if desc is not None else 0
        descent = _num(_get(desc, '/Descent'), 0) if desc is not None else 0
        bbox = _get(desc, '/FontBBox') if desc is not None else None
        if core and not ascent:
            ascent, descent = core.ascent, core.descent
        if not ascent and bbox is not None:
            try:
                ascent, descent = _num(bbox[3]), _num(bbox[1])
            except Exception:
                pass
        if self.kind == 'type3':
            ascent *= self.scale
            descent *= self.scale
        if not ascent or ascent > 1500 or ascent < 300:
            ascent = 800
        if descent > 0 or descent < -800:
            descent = -200
        if not descent:
            descent = -200
        self.ascent = ascent
        self.descent = descent
        self.weight = _num(_get(desc, '/FontWeight'), 0) if desc is not None else 0
        self.italic_angle = _num(_get(desc, '/ItalicAngle'), 0) if desc is not None else (core.italic_angle if core else 0)

    def _symbolic(self) -> bool:
        desc = _get(self.dict, '/FontDescriptor')
        flags = int(_num(_get(desc, '/Flags'), 0)) if desc is not None else 0
        return bool(flags & 4) and not flags & 32

    # -- style
    @property
    def bold(self) -> bool:
        name = self.base.lower()
        if any(k in name for k in ('bold', 'black', 'heavy', 'semibold', 'demibold', ',bd')):
            return True
        return self.weight >= 600 or bool(self.flags & (1 << 18))

    @property
    def italic(self) -> bool:
        name = self.base.lower()
        if 'italic' in name or 'oblique' in name or name.endswith(',it'):
            return True
        return bool(self.flags & 64) or abs(self.italic_angle) > 1

    @property
    def serif(self) -> bool:
        family = family_key(self.base)
        if family in SANS_FAMILIES:
            return False
        if family in SERIF_FAMILIES:
            return True
        return bool(self.flags & 2)

    @property
    def mono(self) -> bool:
        family = family_key(self.base)
        return bool(self.flags & 1) or 'mono' in family or 'courier' in family or 'consol' in family

    @property
    def family(self) -> str:
        return pretty_family(self.base) or 'Font'

    # -- embedded program
    @property
    def ttf(self) -> TrueType | None:
        if self._ttf_loaded:
            return self._ttf
        self._ttf_loaded = True
        desc = self.descriptor
        data = _stream_bytes(_get(desc, '/FontFile2')) if desc is not None else None
        if not data and desc is not None:
            ff3 = _get(desc, '/FontFile3')
            if ff3 is not None and str(_get(ff3, '/Subtype', '')) == '/OpenType':
                data = _stream_bytes(ff3)
        if data:
            try:
                self._ttf = TrueType(data)
            except (FontFileError, Exception):
                self._ttf = None
        return self._ttf

    @property
    def embedded(self) -> bool:
        cached = self.__dict__.get('_embedded')
        if cached is None:
            desc = self.descriptor
            cached = desc is not None and any(_get(desc, k) is not None for k in ('/FontFile', '/FontFile2', '/FontFile3'))
            self.__dict__['_embedded'] = cached
        return cached

    # -- decoding
    def decode(self, data: bytes) -> list[Glyph]:
        glyphs = []
        if self.kind != 'cid':
            for b in data:
                w = self.widths.get(b, self.default_width)
                glyphs.append(Glyph(b, bytes([b]), w, self.unicode.get(b, ''), b == 32))
                self.used_codes.add(b)
            return glyphs
        i = 0
        n = len(data)
        ranges = self.cmap.ranges if self.cmap else [(2, 0, 0xFFFF)]
        while i < n:
            size = 0
            for nbytes, lo, hi in ranges:
                if i + nbytes <= n:
                    value = int.from_bytes(data[i:i + nbytes], 'big')
                    if lo <= value <= hi:
                        size = nbytes
                        break
            if not size:
                size = min(2, n - i) if not self.cmap else 1
            raw = data[i:i + size]
            code = int.from_bytes(raw, 'big')
            cid = self.cid_of(code)
            w = self.widths.get(cid, self.default_width) if cid is not None else self.default_width
            glyphs.append(Glyph(code, raw, w, self.unicode.get(code, ''), size == 1 and code == 32))
            self.used_codes.add(code)
            i += size
        return glyphs

    def cid_of(self, code: int) -> int | None:
        if self.cmap is None:
            return code
        cid = self.cmap.cid(code)
        return cid

    def gid_of(self, code: int) -> int | None:
        """Glyph number in the embedded TrueType program for a character code."""
        cache = self.__dict__.setdefault('_gids', {})
        if code not in cache:
            cache[code] = self._gid_of(code)
        return cache[code]

    def _gid_of(self, code: int) -> int | None:
        ttf = self.ttf
        if ttf is None:
            return None
        if self.kind == 'cid':
            cid = self.cid_of(code)
            if cid is None:
                return None
            if self.cid_to_gid is not None:
                return self.cid_to_gid[cid] if cid < len(self.cid_to_gid) else None
            return cid
        # Simple TrueType: symbolic fonts map codes through (3,0), others via names.
        sub30 = ttf.subtable(3, 0)
        if sub30:
            return sub30.get(0xF000 + code) or sub30.get(code)
        sub10 = ttf.subtable(1, 0)
        text = self.unicode.get(code)
        sub31 = ttf.subtable(3, 1)
        if sub31 and text and len(text) == 1:
            gid = sub31.get(ord(text))
            if gid:
                return gid
        if sub10:
            return sub10.get(code)
        return None

    def can_draw(self, code: int, text: str) -> bool:
        """True if the font program really has a glyph for this code."""
        if text in (' ', ' '):
            return True
        if self.kind == 'type3':
            procs = _get(self.dict, '/CharProcs')
            name = self.names.get(code)
            return bool(procs is not None and name and _get(procs, '/' + name) is not None)
        if not self.embedded:
            return self.kind == 'simple' and code in self.unicode
        ttf = self.ttf
        if ttf is not None:
            gid = self.gid_of(code)
            return bool(gid) and ttf.has_glyph(gid) and ttf.has_outline(gid)
        return code in self.used_codes

    def width_of_code(self, code: int) -> float:
        if self.kind == 'cid':
            cid = self.cid_of(code)
            return self.widths.get(cid, self.default_width) if cid is not None else self.default_width
        return self.widths.get(code, self.default_width)

    def encode(self, text: str) -> list[Glyph] | None:
        """Glyphs for new text in this font, or None if any letter is missing."""
        if self.problem or self.vertical:
            return None
        if self._reverse is None:
            reverse: dict[str, int] = {}
            for code, value in self.unicode.items():
                if value and value not in reverse:
                    reverse[value] = code
                elif value and value in reverse and code in self.used_codes and reverse[value] not in self.used_codes:
                    reverse[value] = code
            self._reverse = reverse
        out = []
        ttf = self.ttf
        for ch in text:
            code = self._reverse.get(ch)
            if code is None and 0xF0000 <= ord(ch) < 0xFFFFE and (ord(ch) - 0xF0000) in self.used_codes:
                code = ord(ch) - 0xF0000   # a glyph of this font whose meaning the PDF never gave
            if code is None and ch == ' ':
                code = self._reverse.get(' ')
            if code is None and self.kind == 'cid' and ttf is not None and self.cmap is None:
                gid = ttf.cmap().get(ord(ch))
                if gid and self.cid_to_gid is None and ttf.has_outline(gid):
                    code = gid
            if code is None or not self.can_draw(code, ch):
                return None
            if self.kind == 'cid':
                nbytes = 2
                if self.cmap is not None:
                    nbytes = next((n for n, lo, hi in self.cmap.ranges if lo <= code <= hi), 2)
                raw = code.to_bytes(nbytes, 'big')
            else:
                raw = bytes([code])
            width = self.width_of_code(code)
            if width <= 0 and ch.strip():
                if ttf is not None and self.gid_of(code):
                    width = ttf.width1000(self.gid_of(code))
                else:
                    return None
            out.append(Glyph(code, raw, width, ch, len(raw) == 1 and code == 32))
        return out


# ------------------------------------------------------------------ names and families

SANS_FAMILIES = {'arial', 'helvetica', 'calibri', 'carlito', 'verdana', 'tahoma', 'segoeui', 'liberationsans',
                 'dejavusans', 'opensans', 'roboto', 'aptos', 'trebuchetms', 'gillsans', 'centurygothic', 'lato',
                 'sourcesanspro', 'notosans', 'freesans', 'candara', 'corbel', 'franklingothic'}
SERIF_FAMILIES = {'times', 'timesnewroman', 'timesnewromanps', 'georgia', 'cambria', 'caladea', 'garamond',
                  'liberationserif', 'dejavuserif', 'bookantiqua', 'palatino', 'palatinolinotype', 'constantia',
                  'centuryschoolbook', 'baskerville', 'notoserif', 'freeserif', 'minionpro', 'sourceserifpro'}

_STYLE_WORDS = re.compile(r'(?i)[-,_ ]?(bold|italic|oblique|regular|roman|light|medium|semibold|demibold|black|heavy|'
                          r'condensed|narrow|book|normal|ps|mt|bd|it|bi)+$')


def family_key(base: str) -> str:
    name = _SUBSET.sub('', base or '')
    name = name.split(',')[0]
    head = name.split('-')[0]
    head = re.sub(r'(PSMT|PS|MT)$', '', head)
    return re.sub(r'[^a-z]', '', head.lower())


_PRETTY = {
    'arial': 'Arial', 'helvetica': 'Helvetica', 'times': 'Times', 'timesnewroman': 'Times New Roman',
    'courier': 'Courier', 'couriernew': 'Courier New', 'calibri': 'Calibri', 'cambria': 'Cambria',
    'carlito': 'Carlito', 'caladea': 'Caladea', 'segoeui': 'Segoe UI', 'liberationsans': 'Liberation Sans',
    'liberationserif': 'Liberation Serif', 'liberationmono': 'Liberation Mono', 'dejavusans': 'DejaVu Sans',
    'dejavuserif': 'DejaVu Serif', 'dejavusansmono': 'DejaVu Sans Mono', 'trebuchetms': 'Trebuchet MS',
    'georgia': 'Georgia', 'verdana': 'Verdana', 'tahoma': 'Tahoma', 'consolas': 'Consolas', 'aptos': 'Aptos',
    'symbol': 'Symbol', 'zapfdingbats': 'Zapf Dingbats', 'opensans': 'Open Sans', 'roboto': 'Roboto',
}


def pretty_family(base: str) -> str:
    key = family_key(base)
    if key in _PRETTY:
        return _PRETTY[key]
    name = _SUBSET.sub('', base or '').split(',')[0].split('-')[0]
    name = re.sub(r'(PSMT|PS|MT)$', '', name)
    name = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', name)
    return name.strip()


# ------------------------------------------------------------------ fonts we can add

SYSTEM_FAMILIES = [
    # (display name, regular, bold, italic, bold italic, kind)
    ('Arial', 'arial.ttf', 'arialbd.ttf', 'ariali.ttf', 'arialbi.ttf', 'sans'),
    ('Calibri', 'calibri.ttf', 'calibrib.ttf', 'calibrii.ttf', 'calibriz.ttf', 'sans'),
    ('Aptos', 'aptos.ttf', 'aptos-bold.ttf', 'aptos-italic.ttf', 'aptos-bold-italic.ttf', 'sans'),
    ('Segoe UI', 'segoeui.ttf', 'segoeuib.ttf', 'segoeuii.ttf', 'segoeuiz.ttf', 'sans'),
    ('Verdana', 'verdana.ttf', 'verdanab.ttf', 'verdanai.ttf', 'verdanaz.ttf', 'sans'),
    ('Tahoma', 'tahoma.ttf', 'tahomabd.ttf', None, None, 'sans'),
    ('Trebuchet MS', 'trebuc.ttf', 'trebucbd.ttf', 'trebucit.ttf', 'trebucbi.ttf', 'sans'),
    ('Times New Roman', 'times.ttf', 'timesbd.ttf', 'timesi.ttf', 'timesbi.ttf', 'serif'),
    ('Cambria', 'cambria.ttc', 'cambriab.ttf', 'cambriai.ttf', 'cambriaz.ttf', 'serif'),
    ('Georgia', 'georgia.ttf', 'georgiab.ttf', 'georgiai.ttf', 'georgiaz.ttf', 'serif'),
    ('Courier New', 'cour.ttf', 'courbd.ttf', 'couri.ttf', 'courbi.ttf', 'mono'),
    ('Consolas', 'consola.ttf', 'consolab.ttf', 'consolai.ttf', 'consolaz.ttf', 'mono'),
    # Free look-alikes (found on Linux test machines; harmless on Windows).
    ('Liberation Sans', 'LiberationSans-Regular.ttf', 'LiberationSans-Bold.ttf', 'LiberationSans-Italic.ttf', 'LiberationSans-BoldItalic.ttf', 'sans'),
    ('Liberation Serif', 'LiberationSerif-Regular.ttf', 'LiberationSerif-Bold.ttf', 'LiberationSerif-Italic.ttf', 'LiberationSerif-BoldItalic.ttf', 'serif'),
    ('Carlito', 'Carlito-Regular.ttf', 'Carlito-Bold.ttf', 'Carlito-Italic.ttf', 'Carlito-BoldItalic.ttf', 'sans'),
    ('Caladea', 'Caladea-Regular.ttf', 'Caladea-Bold.ttf', 'Caladea-Italic.ttf', 'Caladea-BoldItalic.ttf', 'serif'),
    ('DejaVu Sans', 'DejaVuSans.ttf', 'DejaVuSans-Bold.ttf', None, None, 'sans'),
]

STANDARD_FAMILIES = {
    'Helvetica': ('Helvetica', 'Helvetica-Bold', 'Helvetica-Oblique', 'Helvetica-BoldOblique', 'sans'),
    'Times': ('Times-Roman', 'Times-Bold', 'Times-Italic', 'Times-BoldItalic', 'serif'),
    'Courier': ('Courier', 'Courier-Bold', 'Courier-Oblique', 'Courier-BoldOblique', 'mono'),
}

# Which installed family to use instead of a font that cannot draw the new text.
LOOKALIKES = {
    'arial': ['Arial', 'Liberation Sans', 'Helvetica'], 'helvetica': ['Arial', 'Liberation Sans', 'Helvetica'],
    'liberationsans': ['Liberation Sans', 'Arial', 'Helvetica'], 'freesans': ['Arial', 'Liberation Sans', 'Helvetica'],
    'calibri': ['Calibri', 'Carlito', 'Arial'], 'carlito': ['Carlito', 'Calibri', 'Arial'],
    'cambria': ['Cambria', 'Caladea', 'Times New Roman'], 'caladea': ['Caladea', 'Cambria', 'Times New Roman'],
    'times': ['Times New Roman', 'Liberation Serif', 'Times'], 'timesnewroman': ['Times New Roman', 'Liberation Serif', 'Times'],
    'liberationserif': ['Liberation Serif', 'Times New Roman', 'Times'],
    'courier': ['Courier New', 'Courier'], 'couriernew': ['Courier New', 'Courier'],
    'segoeui': ['Segoe UI', 'Arial'], 'verdana': ['Verdana', 'Arial'], 'tahoma': ['Tahoma', 'Arial'],
    'georgia': ['Georgia', 'Times New Roman'], 'trebuchetms': ['Trebuchet MS', 'Arial'], 'aptos': ['Aptos', 'Calibri', 'Arial'],
    'consolas': ['Consolas', 'Courier New'], 'dejavusans': ['DejaVu Sans', 'Arial', 'Liberation Sans'],
}


def font_dirs() -> list[str]:
    dirs = []
    extra = os.environ.get('FILEFLOW_FONT_DIRS')
    if extra:
        dirs.extend(p for p in extra.split(os.pathsep) if p)
    windir = os.environ.get('WINDIR') or os.environ.get('SystemRoot')
    if windir:
        dirs.append(os.path.join(windir, 'Fonts'))
    local = os.environ.get('LOCALAPPDATA')
    if local:
        dirs.append(os.path.join(local, 'Microsoft', 'Windows', 'Fonts'))
    if sys.platform.startswith('linux'):
        for root in ('/usr/share/fonts/truetype',):
            if os.path.isdir(root):
                for sub in sorted(os.listdir(root)):
                    path = os.path.join(root, sub)
                    if os.path.isdir(path):
                        dirs.append(path)
    return dirs


class SystemFonts:
    """Finds installed fonts by family name (cached)."""

    _files: dict[str, str] | None = None
    _loaded: dict[str, TrueType] = {}

    @classmethod
    def _index(cls) -> dict[str, str]:
        if cls._files is None:
            files = {}
            for folder in font_dirs():
                try:
                    for name in os.listdir(folder):
                        files.setdefault(name.lower(), os.path.join(folder, name))
                except OSError:
                    continue
            cls._files = files
        return cls._files

    @classmethod
    def reset(cls):
        cls._files = None
        cls._loaded = {}

    @classmethod
    def path(cls, filename: str | None) -> str | None:
        if not filename:
            return None
        return cls._index().get(filename.lower())

    @classmethod
    def available(cls) -> list[dict]:
        out = []
        for family, regular, bold, italic, bold_italic, kind in SYSTEM_FAMILIES:
            if cls.path(regular):
                out.append({'name': family, 'kind': kind, 'bold': bool(cls.path(bold)), 'italic': bool(cls.path(italic))})
        for family, (regular, *_rest, kind) in STANDARD_FAMILIES.items():
            out.append({'name': family, 'kind': kind, 'bold': True, 'italic': True, 'standard': True})
        return out

    @classmethod
    def load(cls, family: str, bold: bool, italic: bool):
        """Returns (TrueType, synthetic_bold, synthetic_italic, file_key) or None."""
        for name, regular, bold_file, italic_file, bold_italic_file, _kind in SYSTEM_FAMILIES:
            if name != family:
                continue
            choices = []
            if bold and italic:
                choices.append((bold_italic_file, False, False))
                choices.append((bold_file, False, True))
                choices.append((italic_file, True, False))
            elif bold:
                choices.append((bold_file, False, False))
            elif italic:
                choices.append((italic_file, False, False))
            choices.append((regular, bold, italic))
            for filename, fake_bold, fake_italic in choices:
                path = cls.path(filename)
                if not path:
                    continue
                font = cls._loaded.get(path)
                if font is None:
                    try:
                        with open(path, 'rb') as handle:
                            font = TrueType(handle.read())
                    except (OSError, FontFileError):
                        continue
                    if font.is_cff:
                        continue
                    cls._loaded[path] = font
                return font, fake_bold, fake_italic, path
        return None

    @classmethod
    def lookalikes(cls, base: str, serif: bool, mono: bool) -> list[str]:
        key = family_key(base)
        names = list(LOOKALIKES.get(key, []))
        if not names:
            if mono:
                names = ['Courier New', 'Liberation Mono', 'Courier']
            elif serif:
                names = ['Times New Roman', 'Liberation Serif', 'Times']
            else:
                names = ['Arial', 'Liberation Sans', 'Helvetica']
        return names


class NewFont:
    """A font the editor adds to the PDF (standard font or embedded Windows font)."""

    def __init__(self, family: str, bold: bool, italic: bool):
        self.family = family
        self.bold = bold
        self.italic = italic
        self.fake_bold = False
        self.fake_italic = False
        self.ttf = None
        self.std = None
        self.used: dict[int, str] = {}
        if family in STANDARD_FAMILIES:
            regular, b, i, bi, _kind = STANDARD_FAMILIES[family]
            self.std = bi if bold and italic else b if bold else i if italic else regular
            self.widths = core_widths(self.std)
            desc = core_descriptor(self.std)
            self.ascent = desc.ascent if desc else 750
            self.descent = desc.descent if desc else -250
        else:
            loaded = SystemFonts.load(family, bold, italic)
            if loaded is None:
                raise FontFileError(f'{family} is not installed')
            self.ttf, self.fake_bold, self.fake_italic, self.path = loaded
            self.ascent = self.ttf.ascent * 1000.0 / self.ttf.units
            self.descent = self.ttf.descent * 1000.0 / self.ttf.units

    @property
    def key(self) -> tuple:
        return ('new', self.family, self.bold, self.italic)

    def encode(self, text: str) -> list[Glyph] | None:
        out = []
        if self.std:
            if self.std in ('Symbol', 'ZapfDingbats'):
                return None
            for ch in text:
                if ch == ' ':
                    ch = ' '
                try:
                    code = ch.encode('cp1252')[0]
                except UnicodeEncodeError:
                    return None
                if len(ch.encode('cp1252')) != 1:
                    return None
                width = self.widths.get(ch, self.widths.get('default', 500))
                out.append(Glyph(code, bytes([code]), width, ch, code == 32))
            return out
        cmap = self.ttf.cmap()
        for ch in text:
            gid = cmap.get(ord(ch))
            if not gid and ch == ' ':
                gid = cmap.get(32)
            if not gid:
                return None
            if ch.strip() and not self.ttf.has_outline(gid):
                return None
            self.used[gid] = ch
            out.append(Glyph(gid, gid.to_bytes(2, 'big'), self.ttf.width1000(gid), ch, False))
        return out

    def can_encode(self, text: str) -> bool:
        if self.std:
            return all(_cp1252(ch) for ch in text)
        cmap = self.ttf.cmap()
        return all(ch in '\n ' or (cmap.get(ord(ch)) and (not ch.strip() or self.ttf.has_outline(cmap[ord(ch)]))) for ch in text)

    def pdf_objects(self, writer):
        """Builds the PDF font dictionary (pypdf objects) and returns a reference."""
        from pypdf.generic import (ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject,
                                   StreamObject, TextStringObject)
        if self.std:
            font = DictionaryObject({
                NameObject('/Type'): NameObject('/Font'),
                NameObject('/Subtype'): NameObject('/Type1'),
                NameObject('/BaseFont'): NameObject('/' + self.std),
                NameObject('/Encoding'): NameObject('/WinAnsiEncoding'),
            })
            return writer._add_object(font)
        ttf = self.ttf
        gids = sorted(set(self.used) | {0})
        data = ttf.subset(set(gids))
        font_file = StreamObject()
        font_file.set_data(zlib.compress(data, 6))
        font_file[NameObject('/Filter')] = NameObject('/FlateDecode')
        font_file[NameObject('/Length1')] = NumberObject(len(data))
        tag = _subset_tag(self.family, self.bold, self.italic, gids)
        base = re.sub(r'[^A-Za-z0-9]', '', ttf.family_name() or self.family) or 'Font'
        style = ('Bold' if self.bold else '') + ('Italic' if self.italic else '')
        base_name = f'{tag}+{base}' + (f'-{style}' if style else '')
        scale = 1000.0 / ttf.units
        flags = 32 | (64 if self.italic else 0) | (1 if ttf.fixed_pitch else 0)
        descriptor = DictionaryObject({
            NameObject('/Type'): NameObject('/FontDescriptor'),
            NameObject('/FontName'): NameObject('/' + base_name),
            NameObject('/Flags'): NumberObject(flags),
            NameObject('/FontBBox'): ArrayObject([NumberObject(int(v * scale)) for v in ttf.bbox]),
            NameObject('/ItalicAngle'): FloatObject(round(ttf.italic_angle, 2)),
            NameObject('/Ascent'): NumberObject(int(ttf.ascent * scale)),
            NameObject('/Descent'): NumberObject(int(ttf.descent * scale)),
            NameObject('/CapHeight'): NumberObject(int(ttf.cap_height * scale)),
            NameObject('/StemV'): NumberObject(120 if self.bold else 80),
            NameObject('/FontWeight'): NumberObject(700 if self.bold else 400),
            NameObject('/FontFile2'): writer._add_object(font_file),
        })
        widths = ArrayObject()
        for gid in gids:
            widths.append(NumberObject(gid))
            widths.append(ArrayObject([FloatObject(round(ttf.width1000(gid), 2))]))
        cid_font = DictionaryObject({
            NameObject('/Type'): NameObject('/Font'),
            NameObject('/Subtype'): NameObject('/CIDFontType2'),
            NameObject('/BaseFont'): NameObject('/' + base_name),
            NameObject('/CIDSystemInfo'): DictionaryObject({
                NameObject('/Registry'): TextStringObject('Adobe'),
                NameObject('/Ordering'): TextStringObject('Identity'),
                NameObject('/Supplement'): NumberObject(0),
            }),
            NameObject('/FontDescriptor'): writer._add_object(descriptor),
            NameObject('/DW'): NumberObject(1000),
            NameObject('/W'): widths,
            NameObject('/CIDToGIDMap'): NameObject('/Identity'),
        })
        to_unicode = StreamObject()
        to_unicode.set_data(_to_unicode_cmap({gid: ch for gid, ch in self.used.items()}))
        font = DictionaryObject({
            NameObject('/Type'): NameObject('/Font'),
            NameObject('/Subtype'): NameObject('/Type0'),
            NameObject('/BaseFont'): NameObject('/' + base_name),
            NameObject('/Encoding'): NameObject('/Identity-H'),
            NameObject('/DescendantFonts'): ArrayObject([writer._add_object(cid_font)]),
            NameObject('/ToUnicode'): writer._add_object(to_unicode),
        })
        return writer._add_object(font)


def _cp1252(ch: str) -> bool:
    if ch in '\n ':
        return True
    try:
        return len(ch.encode('cp1252')) == 1
    except UnicodeEncodeError:
        return False


def _subset_tag(*parts) -> str:
    value = zlib.crc32(repr(parts).encode('utf-8'))
    letters = []
    for _ in range(6):
        letters.append(chr(ord('A') + value % 26))
        value //= 26
    return ''.join(letters)


def _to_unicode_cmap(mapping: dict[int, str]) -> bytes:
    lines = [
        '/CIDInit /ProcSet findresource begin', '12 dict begin', 'begincmap',
        '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def',
        '/CMapName /Adobe-Identity-UCS def', '/CMapType 2 def',
        '1 begincodespacerange', '<0000> <FFFF>', 'endcodespacerange',
    ]
    items = sorted(mapping.items())
    for i in range(0, len(items), 100):
        chunk = items[i:i + 100]
        lines.append(f'{len(chunk)} beginbfchar')
        for gid, ch in chunk:
            lines.append('<%04X> <%s>' % (gid, ch.encode('utf-16-be').hex().upper()))
        lines.append('endbfchar')
    lines += ['endcmap', 'CMapName currentdict /CMap defineresource pop', 'end', 'end']
    return '\n'.join(lines).encode('ascii')
