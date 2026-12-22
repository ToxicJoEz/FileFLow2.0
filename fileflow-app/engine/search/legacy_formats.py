"""Readers for older and mail formats: Word 97-2003 (.doc), RTF, .eml and Outlook .msg.

Each reader yields (location, text) blocks like the other extractors. Only the
standard library and olefile (a small pure-Python OLE reader) are used.
"""
import email
import html
import re
import struct
from email import policy

PASSWORD_MESSAGE = 'This document requires a password, so it was skipped.'

_CONTROL = re.compile(r'[\x00-\x08\x0e-\x1f]')


def _clean(text):
    return ' '.join(_CONTROL.sub(' ', text).split())


# ---------------------------------------------------------------- Word 97-2003

def _strip_fields(text):
    """Word fields are \\x13 code \\x14 shown result \\x15; keep only the shown result."""
    out = []
    stack = []   # True while inside a field's code part.
    for char in text:
        if char == '\x13':
            stack.append(True)
        elif char == '\x14':
            if stack:
                stack[-1] = False
        elif char == '\x15':
            if stack:
                stack.pop()
        elif not any(stack):
            out.append(char)
    return ''.join(out)


def _doc_text(word, table):
    if len(word) < 0x200 or struct.unpack_from('<H', word, 0)[0] != 0xA5EC:
        raise ValueError('This is not a valid Word 97-2003 document (corrupt file).')
    flags = struct.unpack_from('<H', word, 0x0A)[0]
    if flags & 0x0100:
        raise ValueError(PASSWORD_MESSAGE)
    # FIB: fixed base, then variable-length word / long / fc-lcb arrays.
    position = 32
    csw = struct.unpack_from('<H', word, position)[0]
    position += 2 + csw * 2
    cslw = struct.unpack_from('<H', word, position)[0]
    position += 2 + cslw * 4
    position += 2   # cbRgFcLcb
    fc_clx, lcb_clx = struct.unpack_from('<II', word, position + 33 * 8)
    clx = table[fc_clx:fc_clx + lcb_clx]
    if not clx:
        raise ValueError('The text table of this Word document is missing (corrupt file).')
    index = 0
    while index < len(clx) and clx[index] == 0x01:   # Prc: formatting, skipped.
        index += 3 + struct.unpack_from('<h', clx, index + 1)[0]
    if index >= len(clx) or clx[index] != 0x02:
        raise ValueError('The piece table of this Word document is damaged (corrupt file).')
    size = struct.unpack_from('<I', clx, index + 1)[0]
    plc = clx[index + 5:index + 5 + size]
    count = (len(plc) - 4) // 12
    cps = struct.unpack_from(f'<{count + 1}I', plc, 0)
    parts = []
    for piece in range(count):
        fc = struct.unpack_from('<I', plc, (count + 1) * 4 + piece * 8 + 2)[0]
        length = cps[piece + 1] - cps[piece]
        if length <= 0:
            continue
        if fc & 0x40000000:   # 8-bit text stored at half the offset.
            start = (fc & 0xBFFFFFFF) // 2
            parts.append(word[start:start + length].decode('cp1252', errors='replace'))
        else:
            parts.append(word[fc:fc + length * 2].decode('utf-16-le', errors='replace'))
    return _strip_fields(''.join(parts))


def doc_blocks(path):
    with open(path, 'rb') as stream:
        head = stream.read(8)
    if head.startswith(b'{\\rtf'):
        yield from rtf_blocks(path)   # RTF saved with a .doc name.
        return
    if head.startswith(b'PK'):
        raise ValueError('This file is a newer Word document saved with a .doc name; rename it to .docx.')
    import olefile
    if not olefile.isOleFile(str(path)):
        raise ValueError('This is not a valid Word 97-2003 document (corrupt file).')
    with olefile.OleFileIO(str(path)) as ole:
        if not ole.exists('WordDocument'):
            raise ValueError('This is not a valid Word 97-2003 document (corrupt file).')
        word = ole.openstream('WordDocument').read()
        flags = struct.unpack_from('<H', word, 0x0A)[0] if len(word) > 12 else 0
        table_name = '1Table' if flags & 0x0200 else '0Table'
        table = ole.openstream(table_name).read() if ole.exists(table_name) else b''
    text = _doc_text(word, table)
    page = 1
    for chunk in re.split(r'([\r\x0c])', text):
        if chunk == '\x0c':
            page += 1
            continue
        line = _clean(chunk.replace('\x07', ' | ').replace('\x0b', ' '))
        line = line.strip(' |')
        if line:
            yield f'Page ~{page}', line


# ------------------------------------------------------------------------ RTF

_RTF_TOKEN = re.compile(r"\\([a-z]{1,32})(-?\d{1,10})? ?|\\'([0-9a-f]{2})|\\([^a-z])|([{}])|[\r\n]+|(.)", re.I | re.S)
_RTF_SKIP = frozenset('''
aftncn aftnsep aftnsepc annotation atnauthor atndate atnicn atnid atnparent atnref atntime atrfend
atrfstart author background bkmkend bkmkstart blipuid buptim category colorschememapping colortbl
comment company creatim datafield datastore defchp defpap do doccomm docvar dptxbxtext ebcend
ebcstart factoidname falt fchars ffdeftext ffentrymcr ffexitmcr ffformat ffhelptext ffl ffname
ffstattext fldinst fontemb fontfile fonttbl ftncn ftnsep ftnsepc g generator gridtbl hl hlfr
hlinkbase hlloc hlsrc hsv htmltag info keycode keywords latentstyles lchars levelnumbers leveltext
lfolevel linkval list listlevel listname listoverride listoverridetable listpicture liststylename
listtable listtext lsdlockedexcept macc maccPr mailmerge manager mmath mmathPict mmathPr
nesttableprops nextfile nonesttables objalias objclass objdata object objname objsect objtime
oldcprops oldpprops oldsprops oldtprops oleclsid operator panose password passwordhash pgp pgptbl
picprop pict pn pnseclvl pntext pntxta pntxtb printim private propname protend protstart
protusertbl pxe result revtbl revtim rsidtbl rxe shp shpgrp shpinst shppict shprslt shptxt sn sp
staticval stylesheet subject sv svb tc template themedata title txe ud upr userprops
wgrffmtfilter windowcaption writereservation writereservhash xe xform xmlattrname xmlattrvalue
xmlclose xmlname xmlnstbl xmlopen
'''.split())
_RTF_CHARS = {'par': '\n', 'sect': '\n', 'page': '\n', 'line': '\n', 'row': '\n', 'tab': '\t',
              'cell': ' | ', 'nestcell': ' | ', 'emdash': '\u2014', 'endash': '\u2013',
              'emspace': '\u2003', 'enspace': '\u2002', 'qmspace': '\u2005', 'bullet': '\u2022',
              'lquote': '\u2018', 'rquote': '\u2019', 'ldblquote': '\u201c', 'rdblquote': '\u201d'}
_CHARSETS = {0: None, 128: 'cp932', 129: 'cp949', 134: 'gbk', 136: 'big5', 161: 'cp1253', 162: 'cp1254',
             163: 'cp1258', 177: 'cp1255', 178: 'cp1256', 186: 'cp1257', 204: 'cp1251', 222: 'cp874', 238: 'cp1250'}


def rtf_to_text(raw):
    """Plain text from RTF bytes. \\'hh bytes use the current font's charset (Arabic RTF
    commonly sets fcharset178 on a font while the document code page stays 1252)."""
    data = raw.decode('latin-1')
    page = re.search(r'\\ansicpg(\d+)', data)
    default = f'cp{page.group(1)}' if page else 'cp1252'
    try:
        ''.encode(default)
    except LookupError:
        default = 'cp1252'
    fonts = {}
    for number, charset in re.findall(r'\\f(\d+)[^;{}]*?\\fcharset(\d+)', data):
        codec = _CHARSETS.get(int(charset))
        if codec:
            fonts[number] = codec
    out = []
    pending = bytearray()
    state = {'codec': default}

    def flush():
        if pending:
            out.append(pending.decode(state['codec'], errors='replace'))
            pending.clear()

    stack = []
    ignorable = False
    uc_skip = 1
    skip = 0
    for match in _RTF_TOKEN.finditer(data):
        word, arg, hexcode, char, brace, plain = match.groups()
        if hexcode:
            if skip:
                skip -= 1
            elif not ignorable:
                pending.append(int(hexcode, 16))
            continue
        flush()
        if brace:
            skip = 0
            if brace == '{':
                stack.append((uc_skip, ignorable, state['codec']))
            elif stack:
                uc_skip, ignorable, state['codec'] = stack.pop()
        elif char:
            skip = 0
            if char == '~' and not ignorable:
                out.append('\xa0')
            elif char in '{}\\' and not ignorable:
                out.append(char)
            elif char == '*':
                ignorable = True
        elif word:
            skip = 0
            if word in _RTF_SKIP:
                ignorable = True
            elif ignorable:
                pass
            elif word in _RTF_CHARS:
                out.append(_RTF_CHARS[word])
            elif word == 'f' and arg is not None:
                state['codec'] = fonts.get(arg, default)
            elif word == 'uc' and arg is not None:
                uc_skip = int(arg)
            elif word == 'u' and arg is not None:
                value = int(arg)
                out.append(chr(value + 0x10000 if value < 0 else value))
                skip = uc_skip
        elif plain:
            if skip:
                skip -= 1
            elif not ignorable:
                out.append(plain)
    flush()
    return ''.join(out)


def rtf_blocks(path):
    with open(path, 'rb') as stream:
        raw = stream.read()
    if not raw.lstrip().startswith(b'{\\rtf'):
        raise ValueError('This is not a valid RTF document (corrupt file).')
    for number, line in enumerate(rtf_to_text(raw).split('\n'), start=1):
        text = _clean(line).strip(' |')
        if text:
            yield f'Paragraph {number}', text


# ----------------------------------------------------------------------- Mail

def _html_text(markup):
    markup = re.sub(r'(?is)<(script|style|head)[^>]*>.*?</\1>', ' ', markup)
    markup = re.sub(r'(?i)<br\s*/?>|</p>|</div>|</tr>|</li>|</h\d>', '\n', markup)
    return html.unescape(re.sub(r'<[^>]+>', ' ', markup))


def _mail_blocks(headers, body, attachments):
    for label, value in headers:
        value = _clean(str(value or ''))
        if value:
            yield label, value
    for number, line in enumerate(body.splitlines(), start=1):
        text = _clean(line)
        if text:
            yield f'Body \u2022 Line {number}', text
    for name in attachments:
        name = _clean(name or '')
        if name:
            yield 'Attachment', name


def eml_blocks(path):
    with open(path, 'rb') as stream:
        message = email.message_from_binary_file(stream, policy=policy.default)
    headers = [(label, message.get(label)) for label in ('Subject', 'From', 'To', 'Cc', 'Date')]
    body = ''
    part = message.get_body(preferencelist=('plain', 'html'))
    if part is not None:
        try:
            content = part.get_content()
        except (LookupError, UnicodeError):
            content = part.get_payload(decode=True).decode('utf-8', errors='replace')
        body = _html_text(content) if part.get_content_subtype() == 'html' else content
    attachments = [item.get_filename() for item in message.iter_attachments()]
    yield from _mail_blocks(headers, body, attachments)


def _msg_property(ole, prefix, tag):
    for suffix, codec in (('001F', 'utf-16-le'), ('001E', 'cp1252'), ('0102', None)):
        name = f'{prefix}__substg1.0_{tag}{suffix}'
        if ole.exists(name):
            data = ole.openstream(name).read()
            if codec is None:   # Binary HTML body: usually UTF-8 or the declared charset.
                return data.decode('utf-8', errors='replace')
            return data.decode(codec, errors='replace').rstrip('\x00')
    return ''


def msg_blocks(path):
    import olefile
    if not olefile.isOleFile(str(path)):
        raise ValueError('This is not a valid Outlook message (corrupt file).')
    with olefile.OleFileIO(str(path)) as ole:
        headers = [('Subject', _msg_property(ole, '', '0037')),
                   ('From', ' '.join(filter(None, (_msg_property(ole, '', '0C1A'), _msg_property(ole, '', '0C1F'))))),
                   ('To', _msg_property(ole, '', '0E04')),
                   ('Cc', _msg_property(ole, '', '0E03'))]
        body = _msg_property(ole, '', '1000')
        if not body.strip():
            body = _html_text(_msg_property(ole, '', '1013'))
        attachments = []
        for entry in ole.listdir(streams=False, storages=True):
            if len(entry) == 1 and entry[0].startswith('__attach_version1.0_'):
                prefix = entry[0] + '/'
                attachments.append(_msg_property(ole, prefix, '3707') or _msg_property(ole, prefix, '3704'))
    yield from _mail_blocks(headers, body, attachments)
