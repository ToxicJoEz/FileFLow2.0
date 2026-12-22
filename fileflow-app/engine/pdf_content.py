"""Reads and writes PDF page content streams (the drawing instructions).

The PDF editor changes existing items "surgically": it reads the page's
drawing instructions, finds the few that draw the item the user edited and
replaces only those bytes. Everything else on the page stays byte-for-byte
the same, so the rest of the page looks exactly as before.

This module only knows the syntax: it splits a content stream into
operations (operands + operator) with their byte ranges, and it writes new
operations back out. It does not know what they mean (see pdf_existing.py).
"""

from __future__ import annotations

import re

WHITESPACE = b'\x00\t\n\x0c\r '
DELIMS = b'()<>[]{}/%'

_SPACE = re.compile(rb'(?:[\x00\t\n\x0c\r ]+|%[^\r\n]*)+')
_NUMBER = re.compile(rb'[+-]?(?:\d+\.?\d*|\.\d+)')
_REGULAR = re.compile(rb'[^\x00\t\n\x0c\r ()<>\[\]{}/%]+')
_HEX = re.compile(rb'<([0-9A-Fa-f\x00\t\n\x0c\r ]*)>')
_NAME_ESC = re.compile(rb'#([0-9A-Fa-f]{2})')


class ContentError(ValueError):
    pass


class Name(str):
    """A PDF name such as /F1 (stored without the slash)."""

    __slots__ = ()

    def __repr__(self):
        return '/' + str(self)


class PdfStr(bytes):
    """A PDF string. `hex` remembers how it was written."""

    is_hex = False


class Op:
    """One operation: operands, operator, and where it sits in the stream."""

    __slots__ = ('operands', 'op', 'start', 'end')

    def __init__(self, operands, op, start, end):
        self.operands = operands
        self.op = op
        self.start = start
        self.end = end

    def __repr__(self):
        return f'Op({self.op} {self.operands!r} @{self.start}-{self.end})'


def _read_string(data: bytes, pos: int):
    """Reads a literal string starting just after '('. Returns (bytes, end)."""
    out = bytearray()
    depth = 1
    n = len(data)
    i = pos
    while i < n:
        c = data[i]
        if c == 0x5C:  # backslash
            i += 1
            if i >= n:
                break
            c = data[i]
            if c in b'nrtbf':
                out.append({0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12}[c])
                i += 1
            elif 0x30 <= c <= 0x37:
                j = i
                value = 0
                while j < n and j < i + 3 and 0x30 <= data[j] <= 0x37:
                    value = value * 8 + data[j] - 0x30
                    j += 1
                out.append(value & 0xFF)
                i = j
            elif c == 0x0D:  # line continuation
                i += 1
                if i < n and data[i] == 0x0A:
                    i += 1
            elif c == 0x0A:
                i += 1
            else:
                out.append(c)
                i += 1
            continue
        if c == 0x28:
            depth += 1
        elif c == 0x29:
            depth -= 1
            if depth == 0:
                return bytes(out), i + 1
        elif c == 0x0D:  # end-of-line in a string is always \n
            out.append(10)
            i += 1
            if i < n and data[i] == 0x0A:
                i += 1
            continue
        out.append(c)
        i += 1
    raise ContentError('unterminated string')


def _hex_bytes(text: bytes) -> bytes:
    digits = bytes(ch for ch in text if ch not in WHITESPACE)
    if len(digits) % 2:
        digits += b'0'
    return bytes.fromhex(digits.decode('ascii'))


def _inline_image_end(data: bytes, pos: int) -> int:
    """Finds the 'EI' that ends inline image data starting at `pos`."""
    n = len(data)
    i = pos
    while True:
        i = data.find(b'EI', i)
        if i < 0:
            raise ContentError('inline image without EI')
        before = data[i - 1] if i > 0 else 0x20
        after = data[i + 2] if i + 2 < n else 0x20
        if before in WHITESPACE and (after in WHITESPACE or after in DELIMS):
            # Make sure what follows looks like content, not more binary data.
            tail = data[i + 2:i + 60]
            if _looks_like_content(tail):
                return i
        i += 2


def _looks_like_content(tail: bytes) -> bool:
    if not tail.strip():
        return True
    try:
        sample = tail.decode('latin-1')
    except Exception:  # pragma: no cover - latin-1 never fails
        return False
    printable = sum(1 for ch in sample if 32 <= ord(ch) < 127 or ch in '\r\n\t')
    return printable >= len(sample) * 0.9


def parse(data: bytes) -> list[Op]:
    """Splits a content stream into operations."""
    ops: list[Op] = []
    stack: list[list] = [[]]  # operand list, plus nested arrays/dicts
    kinds: list[str] = ['ops']
    op_start = None
    n = len(data)
    pos = 0
    space = _SPACE.match
    number = _NUMBER.match
    regular = _REGULAR.match
    while True:
        m = space(data, pos)
        if m:
            pos = m.end()
        if pos >= n:
            break
        if op_start is None:
            op_start = pos
        c = data[pos]
        target = stack[-1]
        if c == 0x2F:  # /name
            m = regular(data, pos + 1)
            raw = m.group(0) if m else b''
            pos = pos + 1 + len(raw)
            if b'#' in raw:
                raw = _NAME_ESC.sub(lambda x: bytes([int(x.group(1), 16)]), raw)
            target.append(Name(raw.decode('latin-1')))
            continue
        if c == 0x28:  # (string)
            value, pos = _read_string(data, pos + 1)
            target.append(PdfStr(value))
            continue
        if c == 0x3C:  # < hex or << dict
            if pos + 1 < n and data[pos + 1] == 0x3C:
                stack.append([])
                kinds.append('dict')
                pos += 2
                continue
            m = _HEX.match(data, pos)
            if not m:
                raise ContentError('bad hex string')
            value = PdfStr(_hex_bytes(m.group(1)))
            value.is_hex = True
            target.append(value)
            pos = m.end()
            continue
        if c == 0x3E:  # >> end of dict
            if pos + 1 < n and data[pos + 1] == 0x3E and kinds[-1] == 'dict':
                items = stack.pop()
                kinds.pop()
                stack[-1].append(_to_dict(items))
                pos += 2
                continue
            raise ContentError('unexpected >')
        if c == 0x5B:  # [
            stack.append([])
            kinds.append('array')
            pos += 1
            continue
        if c == 0x5D:  # ]
            if kinds[-1] != 'array':
                raise ContentError('unexpected ]')
            items = stack.pop()
            kinds.pop()
            stack[-1].append(items)
            pos += 1
            continue
        if c in b'{}':
            pos += 1  # PostScript braces never appear in valid page content
            continue
        if c == 0x29:
            raise ContentError('unexpected )')
        m = number(data, pos)
        if m and (m.end() >= n or data[m.end()] in WHITESPACE or data[m.end()] in DELIMS):
            text = m.group(0)
            value = float(text) if (b'.' in text) else int(text)
            target.append(value)
            pos = m.end()
            continue
        m = regular(data, pos)
        word = m.group(0)
        pos = m.end()
        if len(stack) > 1:
            # A keyword inside an array or dict: true/false/null.
            target.append({b'true': True, b'false': False, b'null': None}.get(word, Name(word.decode('latin-1'))))
            continue
        if word in (b'true', b'false', b'null'):
            target.append({b'true': True, b'false': False, b'null': None}[word])
            continue
        operator = word.decode('latin-1')
        if operator == 'BI':
            pos = _inline_image(data, pos, ops, op_start)
            op_start = None
            stack = [[]]
            kinds = ['ops']
            continue
        ops.append(Op(stack[0], operator, op_start, pos))
        stack = [[]]
        kinds = ['ops']
        op_start = None
    return ops


def _inline_image(data: bytes, pos: int, ops: list, op_start: int) -> int:
    """Reads BI <dict> ID <data> EI as one 'BI' operation."""
    sub = data.find(b'ID', pos)
    while sub >= 0:
        after = data[sub + 2] if sub + 2 < len(data) else 0x20
        before = data[sub - 1]
        if after in WHITESPACE and (before in WHITESPACE or before in DELIMS):
            break
        sub = data.find(b'ID', sub + 2)
    if sub < 0:
        raise ContentError('inline image without ID')
    items = _parse_operands(data[pos:sub])
    start_data = sub + 3
    end = _inline_image_end(data, start_data)
    ops.append(Op([_to_dict(items), data[start_data:end]], 'BI', op_start, end + 2))
    return end + 2


def _parse_operands(chunk: bytes) -> list:
    ops = parse(chunk + b' __end__')
    return ops[0].operands if ops else []


def _to_dict(items: list) -> dict:
    out = {}
    for i in range(0, len(items) - 1, 2):
        key = items[i]
        if isinstance(key, Name):
            out[str(key)] = items[i + 1]
    return out


# ---------------------------------------------------------------- writing

def fmt_num(value: float) -> str:
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, int):
        return str(value)
    if value != value or value in (float('inf'), float('-inf')):
        return '0'
    if abs(value - round(value)) < 1e-7:
        return str(int(round(value)))
    text = f'{value:.5f}'.rstrip('0').rstrip('.')
    return text if text not in ('-0', '') else '0'


def _name_text(name: str) -> str:
    out = []
    for ch in name:
        code = ord(ch)
        if code < 33 or code > 126 or ch in '()<>[]{}/%#':
            out.append('#%02X' % (code & 0xFF))
        else:
            out.append(ch)
    return '/' + ''.join(out)


def _string_text(value: bytes) -> str:
    if getattr(value, "is_hex", False):
        return "<" + bytes.hex(value).upper() + ">"
    out = ['(']
    for b in value:
        if b in (0x28, 0x29, 0x5C):
            out.append('\\' + chr(b))
        elif b == 10:
            out.append('\\n')
        elif b == 13:
            out.append('\\r')
        elif 32 <= b < 127:
            out.append(chr(b))
        else:
            out.append('\\%03o' % b)
    out.append(')')
    return ''.join(out)


def fmt(value) -> str:
    if isinstance(value, Name):
        return _name_text(value)
    if isinstance(value, (bytes, bytearray)):
        return _string_text(value)
    if isinstance(value, bool) or value is None:
        return {True: 'true', False: 'false', None: 'null'}[value]
    if isinstance(value, (int, float)):
        return fmt_num(value)
    if isinstance(value, (list, tuple)):
        return '[' + ' '.join(fmt(v) for v in value) + ']'
    if isinstance(value, dict):
        return '<<' + ' '.join(_name_text(k) + ' ' + fmt(v) for k, v in value.items()) + '>>'
    raise TypeError(f'cannot write {type(value).__name__}')


def op(operator: str, *operands) -> bytes:
    """Writes one operation, e.g. op('Tf', Name('F1'), 12)."""
    parts = [fmt(v) for v in operands]
    parts.append(operator)
    return (' '.join(parts)).encode('latin-1')


def hex_string(raw: bytes) -> PdfStr:
    value = PdfStr(raw)
    value.is_hex = True
    return value


def splice(data: bytes, replacements: list[tuple[int, int, bytes]]) -> bytes:
    """Replaces byte ranges [start, end) with new bytes (ranges must not overlap)."""
    out = []
    last = 0
    for start, end, new in sorted(replacements, key=lambda r: (r[0], r[1])):
        if start < last:
            raise ContentError('overlapping edits')
        out.append(data[last:start])
        out.append(b' ' + new + b' ' if new else b' ')
        last = end
    out.append(data[last:])
    return b''.join(out)
