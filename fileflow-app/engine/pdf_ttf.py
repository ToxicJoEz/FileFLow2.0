"""Minimal TrueType reader and subsetter for the PDF editor.

Used to (1) check which letters an embedded font in a PDF can really draw and
(2) embed a Windows font into a PDF when edited text needs letters the
original font does not have. Only the small part of the format we need.
Subsetting keeps glyph numbers (unused glyphs become empty) so the PDF can
use glyph numbers directly as character codes (Identity-H).
"""

from __future__ import annotations

import struct


class FontFileError(ValueError):
    pass


def _u16(data, off):
    return struct.unpack_from('>H', data, off)[0]


def _i16(data, off):
    return struct.unpack_from('>h', data, off)[0]


def _u32(data, off):
    return struct.unpack_from('>I', data, off)[0]


class TrueType:
    def __init__(self, data: bytes, index: int = 0):
        self.data = data
        base = 0
        if data[:4] == b'ttcf':
            count = _u32(data, 8)
            if index >= count:
                index = 0
            base = _u32(data, 12 + 4 * index)
        tag = data[base:base + 4]
        if tag not in (b'\x00\x01\x00\x00', b'true', b'OTTO'):
            raise FontFileError('not a TrueType font')
        self.is_cff = tag == b'OTTO'
        num = _u16(data, base + 4)
        self.tables: dict[str, tuple[int, int]] = {}
        for i in range(num):
            rec = base + 12 + 16 * i
            name = data[rec:rec + 4].decode('latin-1')
            offset = _u32(data, rec + 8)
            length = _u32(data, rec + 12)
            if offset + length <= len(data):
                self.tables[name] = (offset, length)
        if 'head' not in self.tables or 'maxp' not in self.tables:
            raise FontFileError('font is missing required tables')
        head = self.tables['head'][0]
        self.units = _u16(data, head + 18) or 1000
        self.bbox = tuple(_i16(data, head + 36 + 2 * i) for i in range(4))
        self.mac_style = _u16(data, head + 44)
        self.loca_long = _i16(data, head + 50) == 1
        self.num_glyphs = _u16(data, self.tables['maxp'][0] + 4)
        self._advances = None
        self._loca = None
        self._cmap = None

    # -- tables
    def table(self, name: str) -> bytes | None:
        entry = self.tables.get(name)
        if not entry:
            return None
        off, length = entry
        return self.data[off:off + length]

    # -- metrics
    @property
    def ascent(self) -> int:
        os2 = self.tables.get('OS/2')
        if os2 and os2[1] >= 72:
            value = _i16(self.data, os2[0] + 68)  # sTypoAscender
            if value > 0:
                return value
        hhea = self.tables.get('hhea')
        return _i16(self.data, hhea[0] + 4) if hhea else int(self.units * 0.8)

    @property
    def descent(self) -> int:
        os2 = self.tables.get('OS/2')
        if os2 and os2[1] >= 72:
            value = _i16(self.data, os2[0] + 70)  # sTypoDescender
            if value < 0:
                return value
        hhea = self.tables.get('hhea')
        return _i16(self.data, hhea[0] + 6) if hhea else -int(self.units * 0.2)

    @property
    def cap_height(self) -> int:
        os2 = self.tables.get('OS/2')
        if os2 and os2[1] >= 90:
            value = _i16(self.data, os2[0] + 88)
            if value > 0:
                return value
        return int(self.ascent * 0.9)

    @property
    def weight(self) -> int:
        os2 = self.tables.get('OS/2')
        return _u16(self.data, os2[0] + 4) if os2 else (700 if self.mac_style & 1 else 400)

    @property
    def italic_angle(self) -> float:
        post = self.tables.get('post')
        if not post:
            return -12.0 if self.mac_style & 2 else 0.0
        raw = struct.unpack_from('>i', self.data, post[0] + 4)[0]
        return raw / 65536.0

    @property
    def fixed_pitch(self) -> bool:
        post = self.tables.get('post')
        return bool(post and _u32(self.data, post[0] + 12))

    def advance(self, gid: int) -> int:
        if self._advances is None:
            hhea = self.tables.get('hhea')
            hmtx = self.tables.get('hmtx')
            if not hhea or not hmtx:
                self._advances = []
            else:
                count = _u16(self.data, hhea[0] + 34)
                off = hmtx[0]
                count = min(count, hmtx[1] // 4)
                self._advances = [_u16(self.data, off + 4 * i) for i in range(count)]
        adv = self._advances
        if not adv:
            return self.units // 2
        return adv[gid] if gid < len(adv) else adv[-1]

    def width1000(self, gid: int) -> float:
        return self.advance(gid) * 1000.0 / self.units

    # -- glyph outlines
    def _load_loca(self):
        if self._loca is not None:
            return self._loca
        loca = self.tables.get('loca')
        if not loca or 'glyf' not in self.tables:
            self._loca = []
            return self._loca
        off, length = loca
        n = self.num_glyphs + 1
        if self.loca_long:
            n = min(n, length // 4)
            self._loca = list(struct.unpack_from('>%dI' % n, self.data, off))
        else:
            n = min(n, length // 2)
            self._loca = [v * 2 for v in struct.unpack_from('>%dH' % n, self.data, off)]
        return self._loca

    def has_outline(self, gid: int) -> bool:
        """True if the glyph draws something (empty glyphs: space, removed in subsets)."""
        if self.is_cff:
            return 0 <= gid < self.num_glyphs
        loca = self._load_loca()
        if gid + 1 >= len(loca):
            return False
        return loca[gid + 1] > loca[gid]

    def has_glyph(self, gid: int) -> bool:
        return 0 < gid < self.num_glyphs

    # -- character map
    def cmap(self) -> dict[int, int]:
        """Unicode (or symbol) code point -> glyph id, from the best subtable."""
        if self._cmap is not None:
            return self._cmap
        table = self.tables.get('cmap')
        result: dict[int, int] = {}
        if not table:
            self._cmap = result
            return result
        off = table[0]
        count = _u16(self.data, off + 2)
        subs = {}
        for i in range(count):
            rec = off + 4 + 8 * i
            pid, eid = _u16(self.data, rec), _u16(self.data, rec + 2)
            subs[(pid, eid)] = off + _u32(self.data, rec + 4)
        for key in ((3, 10), (0, 6), (0, 4), (3, 1), (0, 3), (0, 2), (0, 1), (0, 0), (3, 0), (1, 0)):
            if key in subs:
                try:
                    result = self._read_subtable(subs[key])
                except (struct.error, IndexError):
                    result = {}
                if result:
                    self.cmap_kind = key
                    break
        self._cmap = result
        return result

    def subtable(self, pid: int, eid: int) -> dict[int, int]:
        cache = self.__dict__.setdefault('_subtables', {})
        key = (pid, eid)
        if key not in cache:
            cache[key] = self._subtable(pid, eid)
        return cache[key]

    def _subtable(self, pid: int, eid: int) -> dict[int, int]:
        table = self.tables.get('cmap')
        if not table:
            return {}
        off = table[0]
        for i in range(_u16(self.data, off + 2)):
            rec = off + 4 + 8 * i
            if _u16(self.data, rec) == pid and _u16(self.data, rec + 2) == eid:
                try:
                    return self._read_subtable(off + _u32(self.data, rec + 4))
                except (struct.error, IndexError):
                    return {}
        return {}

    def _read_subtable(self, off: int) -> dict[int, int]:
        d = self.data
        fmt = _u16(d, off)
        out: dict[int, int] = {}
        if fmt == 0:
            for code in range(256):
                gid = d[off + 6 + code]
                if gid:
                    out[code] = gid
        elif fmt == 4:
            segs = _u16(d, off + 6) // 2
            ends = off + 14
            starts = ends + 2 * segs + 2
            deltas = starts + 2 * segs
            ranges = deltas + 2 * segs
            for s in range(segs):
                end = _u16(d, ends + 2 * s)
                start = _u16(d, starts + 2 * s)
                delta = _i16(d, deltas + 2 * s)
                roff = _u16(d, ranges + 2 * s)
                if start == 0xFFFF:
                    continue
                for code in range(start, end + 1):
                    if roff == 0:
                        gid = (code + delta) & 0xFFFF
                    else:
                        pos = ranges + 2 * s + roff + 2 * (code - start)
                        gid = _u16(d, pos)
                        if gid:
                            gid = (gid + delta) & 0xFFFF
                    if gid:
                        out[code] = gid
        elif fmt == 6:
            first = _u16(d, off + 6)
            count = _u16(d, off + 8)
            for i in range(count):
                gid = _u16(d, off + 10 + 2 * i)
                if gid:
                    out[first + i] = gid
        elif fmt == 12:
            groups = _u32(d, off + 12)
            for i in range(groups):
                g = off + 16 + 12 * i
                start, end, gid = _u32(d, g), _u32(d, g + 4), _u32(d, g + 8)
                if end - start > 0x30000:
                    continue
                for code in range(start, end + 1):
                    out[code] = gid + code - start
        return out

    def gid_for(self, char: str) -> int:
        return self.cmap().get(ord(char), 0)

    # -- names
    def family_name(self) -> str:
        name = self.tables.get('name')
        if not name:
            return ''
        d = self.data
        off = name[0]
        count = _u16(d, off + 2)
        strings = off + _u16(d, off + 4)
        best = ''
        for i in range(count):
            rec = off + 6 + 12 * i
            pid, eid, lang, nid = (_u16(d, rec + 2 * k) for k in range(4))
            length, soff = _u16(d, rec + 8), _u16(d, rec + 10)
            if nid not in (1, 16):
                continue
            raw = d[strings + soff:strings + soff + length]
            try:
                text = raw.decode('utf-16-be') if pid in (0, 3) else raw.decode('latin-1')
            except UnicodeDecodeError:
                continue
            if nid == 16 or not best:
                best = text
        return best

    # -- subsetting
    def subset(self, keep: set[int]) -> bytes:
        """Returns a TrueType font that only has outlines for `keep` (glyph ids unchanged)."""
        if self.is_cff:
            raise FontFileError('CFF fonts cannot be subset here')
        loca = self._load_loca()
        glyf = self.tables['glyf'][0]
        keep = set(keep) | {0}
        # Composite glyphs pull in their parts.
        pending = list(keep)
        while pending:
            gid = pending.pop()
            if gid + 1 >= len(loca):
                continue
            start, end = loca[gid], loca[gid + 1]
            if end - start < 10:
                continue
            pos = glyf + start
            if _i16(self.data, pos) >= 0:
                continue
            pos += 10
            while True:
                flags = _u16(self.data, pos)
                part = _u16(self.data, pos + 2)
                if part not in keep:
                    keep.add(part)
                    pending.append(part)
                pos += 4
                pos += 4 if flags & 1 else 2
                if flags & 8:
                    pos += 2
                elif flags & 0x40:
                    pos += 4
                elif flags & 0x80:
                    pos += 8
                if not flags & 0x20:
                    break
        new_glyf = bytearray()
        offsets = []
        for gid in range(self.num_glyphs):
            offsets.append(len(new_glyf))
            if gid in keep and gid + 1 < len(loca):
                start, end = loca[gid], loca[gid + 1]
                new_glyf += self.data[glyf + start:glyf + end]
                while len(new_glyf) % 4:
                    new_glyf += b'\0'
        offsets.append(len(new_glyf))
        new_loca = struct.pack('>%dI' % len(offsets), *offsets)
        tables = {}
        for name in ('head', 'hhea', 'hmtx', 'maxp', 'cvt ', 'fpgm', 'prep', 'OS/2', 'name', 'post', 'cmap', 'gasp'):
            data = self.table(name)
            if data is not None:
                tables[name] = data
        head = bytearray(tables['head'])
        head[50:52] = struct.pack('>h', 1)  # long loca offsets
        head[8:12] = b'\0\0\0\0'
        tables['head'] = bytes(head)
        tables['loca'] = new_loca
        tables['glyf'] = bytes(new_glyf)
        if 'post' in tables and len(tables['post']) > 32:
            # Drop glyph names (format 3) to keep the file small.
            post = bytearray(tables['post'][:32])
            post[0:4] = struct.pack('>I', 0x00030000)
            tables['post'] = bytes(post)
        return _build_font(tables)


def _checksum(data: bytes) -> int:
    padded = data + b'\0' * ((4 - len(data) % 4) % 4)
    return sum(struct.unpack('>%dI' % (len(padded) // 4), padded)) & 0xFFFFFFFF


def _build_font(tables: dict[str, bytes]) -> bytes:
    names = sorted(tables)
    count = len(names)
    power = 1
    exponent = 0
    while power * 2 <= count:
        power *= 2
        exponent += 1
    header = struct.pack('>IHHHH', 0x00010000, count, power * 16, exponent, count * 16 - power * 16)
    offset = 12 + 16 * count
    directory = bytearray()
    body = bytearray()
    for name in names:
        data = tables[name]
        directory += struct.pack('>4sIII', name.encode('latin-1'), _checksum(data), offset + len(body), len(data))
        body += data
        while len(body) % 4:
            body += b'\0'
    font = bytearray(header + directory + body)
    total = _checksum(bytes(font))
    head_pos = 12 + 16 * names.index('head')
    head_off = struct.unpack_from('>I', font, head_pos + 8)[0]
    struct.pack_into('>I', font, head_off + 8, (0xB1B0AFBA - total) & 0xFFFFFFFF)
    return bytes(font)
