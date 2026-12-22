"""Groups extracted blocks into passage-sized inputs for the semantic worker.

Extractors report text per line, row or cell. Embedding each of those on its
own gives the model almost no context and multiplies preparation cost, so
consecutive blocks are grouped up to roughly one model window. Tables keep
their header with every group so each row is read with its column names.
"""
import re

MAX_CHARS = 400           # About 90-110 E5 tokens: one paragraph or a few rows. Bigger passages
                          # blur a specific fact into its neighbours (tools/semantic_bench).
PARAGRAPH_MIN_CHARS = 100 # A gap in line numbers (a blank line) ends a group once it has this much text.
TABLE_ROWS = 8
SEPARATE_PARAGRAPH_CHARS = 60  # A docx paragraph or slide text this long is a passage of its own (headings are shorter).
PROSE_CELL_WORDS = 6      # A table cell with this many words is a sentence, not a value.
FRAGMENT_CHARS = 150     # Shorter leftovers join the next text instead of standing alone.
MAX_PASSAGES_PER_FILE = 25000  # Bounds preparation time for very large files and tables.
VERSION = 'grouped400-rows8-cap25000-v6'

_LINE = re.compile(r'^Line (\d+)$')
_ROW = re.compile(r'^(?:(Sheet: .*) • )?Row (\d+)$')
_BLOCK = re.compile(r'^Section: (.*) • Block (\d+)$')


def _span(start, end, singular, plural):
    return f'{singular} {start}' if start == end else f'{plural} {start}–{end}'


_SENTENCE_END = re.compile(r'[.!?\u061f\u3002;\u061b](?=\s)')


def _slices(text, limit=None):
    """Split a long block into even pieces of at most `limit`, at a sentence end when one
    is near, else at a space. Even pieces avoid a tiny last fragment ("replayability.")
    that would be searched on its own with no context."""
    limit = limit or MAX_CHARS
    text = text.strip()
    while len(text) > limit:
        pieces = -(-len(text) // limit)
        target = len(text) / pieces
        low = max(1, int(target * 0.6))
        ends = [m.end() for m in _SENTENCE_END.finditer(text, low, limit)]
        cut = min(ends, key=lambda end: abs(end - target)) if ends else text.rfind(' ', low, limit)
        cut = cut if cut > 0 else limit
        yield text[:cut].strip()
        text = text[cut:].strip()
    if text:
        yield text


def _cells(values):
    # csv rows arrive as one 'a | b | c' string, xlsx rows as separate cells.
    return [cell.strip() for value in values for cell in value.split(' | ')]


def _prose_row(cells):
    return any(len(cell.split()) >= PROSE_CELL_WORDS for cell in _cells(cells))


class _Grouper:
    def __init__(self):
        self.out = []
        self.lines = []      # (number, text) for line/block formats
        self.kind = None     # ('line',) or ('block', section)
        self.table = None    # {'key': sheet, 'header': str|None, 'rows': [(n, text)]}
        self.free = None     # [location, text] for page/slide/heading formats
        self.full = False

    def emit(self, location, text):
        if len(self.out) >= MAX_PASSAGES_PER_FILE:
            self.full = True
            return
        self.out.append({'location': location, 'text': text})

    # Line-based prose and code (txt, md, code files, epub blocks)
    def add_line(self, kind, number, text):
        start = number
        if self.lines:
            last = self.lines[-1][0]
            size = sum(len(t) + 1 for _, t in self.lines)
            gap = number > last + 1 and size >= PARAGRAPH_MIN_CHARS
            if kind == self.kind and not gap and size < FRAGMENT_CHARS and size + len(text) > MAX_CHARS:
                # A short fragment ("replayability.") is never searched alone: it joins the long text after it.
                start = self.lines[0][0]
                text = '\n'.join(t for _, t in self.lines) + '\n' + text
                self.lines = []
            elif kind != self.kind or gap or size + len(text) > MAX_CHARS:
                self.flush_lines()
        self.kind = kind
        if len(text) > MAX_CHARS:
            pieces = list(_slices(text))
            for index, piece in enumerate(pieces[:-1]):
                self.lines.append((start if index == 0 else number, piece))
                if index == 0 and start != number:
                    self.lines.append((number, ''))   # keeps the line range in the location
                self.flush_lines()
            text = pieces[-1]
        self.lines.append((number, text))
        if len(text) > MAX_CHARS // 2:
            # The end of a long line is already a good passage; the next line starts its own.
            self.flush_lines()

    def flush_lines(self):
        if not self.lines:
            return
        start, end = self.lines[0][0], self.lines[-1][0]
        if self.kind[0] == 'line':
            location = _span(start, end, 'Line', 'Lines')
        else:
            location = f'Section: {self.kind[1]} • ' + _span(start, end, 'Block', 'Blocks')
        self.emit(location, '\n'.join(t for _, t in self.lines if t))
        self.lines = []

    # Tables (csv rows, xlsx cells grouped by row)
    def add_cell(self, sheet, row, text):
        table = self.table
        if table is None or table['key'] != sheet:
            self.flush_table(final=True)
            table = self.table = {'key': sheet, 'header': None, 'header_row': row, 'rows': [], 'size': 0}
        if table['header'] is None and not table['rows'] and row == table['header_row']:
            table.setdefault('header_cells', []).append(text)
            return
        if table['header'] is None:
            table['header'] = ' | '.join(table.pop('header_cells', []))
            table['size'] = len(table['header']) + 9
        if table['rows'] and table['rows'][-1][0] == row:
            table['rows'][-1][1].append(text)
            table['size'] += len(text) + 3
        else:
            if len(table['rows']) >= TABLE_ROWS or (table['rows'] and table['size'] + len(text) > MAX_CHARS) \
                    or (table['rows'] and _prose_row(table['rows'][-1][1])):
                # Rows that hold sentences (comments, notes, feedback) are passages of their own:
                # eight complaints in one passage blur into "some customers are unhappy".
                self.flush_table()
            table['rows'].append((row, [text]))
            table['size'] += len(text) + 1

    def flush_table(self, final=False):
        table = self.table
        if table is None:
            return
        if table['header'] is None and table.get('header_cells'):
            table['header'] = ' | '.join(table.pop('header_cells'))
            if not table['rows']:
                # A sheet with only one row: embed it on its own.
                table['rows'] = [(table['header_row'], [table['header']])]
                table['header'] = None
        if table['rows']:
            start, end = table['rows'][0][0], table['rows'][-1][0]
            prefix = f"{table['key']} • " if table['key'] else ''
            body = '\n'.join(' | '.join(cells) for _, cells in table['rows'])
            text = f"Columns: {table['header']}\n{body}" if table['header'] else body
            if len(table['rows']) == 1 and table['header'] and _prose_row(table['rows'][0][1]):
                # One row of sentences reads best as "Column: value" pairs, like a form.
                names = _cells([table['header']])
                cells = _cells(table['rows'][0][1])
                if len(names) == len(cells):
                    text = '\n'.join(f'{name}: {cell}' for name, cell in zip(names, cells))
            self.emit(prefix + _span(start, end, 'Row', 'Rows'), text)
            table['rows'] = []
            table['size'] = len(table['header'] or '') + 9
        if final:
            self.table = None

    # Paged formats (pdf page, docx heading, pptx slide): merge within a location
    def add_free(self, location, text):
        if self.free and self.free[0] == location and len(self.free[1]) < FRAGMENT_CHARS \
                and len(self.free[1]) + len(text) + 1 > MAX_CHARS:
            # A page that starts with the end of the last page's sentence ("offers endless
            # replayability.") must not leave that fragment as a passage of its own.
            text = self.free[1] + '\n' + text
            self.free = None
        elif self.free and (self.free[0] != location or len(self.free[1]) + len(text) + 1 > MAX_CHARS
                            or (len(self.free[1]) >= SEPARATE_PARAGRAPH_CHARS and len(text) >= SEPARATE_PARAGRAPH_CHARS)):
            # Two real paragraphs (docx, slides) are separate passages: merging them mixes topics
            # ("our cat" + "our dog") and blurs both. Headings and short lines still join the text after them.
            self.flush_free()
        if len(text) > MAX_CHARS:
            pieces = list(_slices(text))
            for piece in pieces[:-1]:
                self.emit(location, piece)
            text = pieces[-1]
        if self.free:
            self.free[1] += '\n' + text
        else:
            self.free = [location, text]

    def flush_free(self):
        if self.free:
            self.emit(*self.free)
            self.free = None

    def flush_all(self):
        self.flush_lines()
        self.flush_table(final=True)
        self.flush_free()


def group_blocks(items, table=False):
    """Yield worker-ready {'location', 'text'} blocks from extractor output.

    `items` is the (location, text) iterator from extract_text_from_file.
    `table` marks csv/xlsx input, whose rows are grouped with their header.
    Stops after MAX_PASSAGES_PER_FILE groups; check `.truncated` on the result.
    """
    grouper = _Grouper()
    for location, text in items:
        text = str(text).strip()
        if not text:
            continue
        if grouper.full:
            break
        loc = str(location)
        row = _ROW.match(loc) if table else None
        line = _LINE.match(loc)
        block = _BLOCK.match(loc)
        if row:
            grouper.flush_lines(); grouper.flush_free()
            grouper.add_cell(row.group(1), int(row.group(2)), text)
        elif line:
            grouper.flush_table(final=True); grouper.flush_free()
            grouper.add_line(('line',), int(line.group(1)), text)
        elif block:
            grouper.flush_table(final=True); grouper.flush_free()
            grouper.add_line(('block', block.group(1)), int(block.group(2)), text)
        else:
            grouper.flush_lines(); grouper.flush_table(final=True)
            grouper.add_free(location, text)
    if not grouper.full:
        grouper.flush_all()
    return Grouped(grouper.out, grouper.full)


class Grouped(list):
    def __init__(self, blocks, truncated):
        super().__init__(blocks)
        self.truncated = truncated
