"""Tables drawn with lines: rows and cells, and cells left empty where the rows around them are filled."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from .check import Finding, zone_name

TOL = 0.4
MIN_ROWS = 4
MIN_COLUMNS = 3
ROW_MM = (2.0, 20.0)
SKIP_ROWS = ("DELETED", "VOID", "SPARE", "NOT USED", "N/A")


def _segments(lines):
    flat, upright = [], []
    for _e, pts in lines:
        for a, b in zip(pts, pts[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            if abs(dy) < 0.15 and abs(dx) >= 3:
                flat.append((min(a[0], b[0]), max(a[0], b[0]), (a[1] + b[1]) / 2))
            elif abs(dx) < 0.15 and abs(dy) >= 2:
                upright.append(((a[0] + b[0]) / 2, min(a[1], b[1]), max(a[1], b[1])))
    return _join(flat), [(x, a, b) for a, b, x in _join([(a, b, x) for x, a, b in upright])]


def _join(pieces):
    """Collinear pieces as one: (start, end, position)."""
    by_place = defaultdict(list)
    for a, b, at in pieces:
        by_place[round(at / TOL)].append((a, b, at))
    out = []
    for group in by_place.values():
        group.sort()
        ca, cb, cat = group[0]
        for a, b, at in group[1:]:
            if a <= cb + TOL:
                cb = max(cb, b)
            else:
                out.append((ca, cb, cat))
                ca, cb, cat = a, b, at
        out.append((ca, cb, cat))
    return out


def _rows(x0, x1, ys, upright, labels):
    rows = []
    for lo, hi in zip(ys, ys[1:]):
        if not ROW_MM[0] <= hi - lo <= ROW_MM[1]:
            continue
        cuts = sorted({round(x, 1) for x, a, b in upright
                       if x0 + TOL < x < x1 - TOL and a <= lo + TOL and b >= hi - TOL})
        bounds = [x0] + cuts + [x1]
        cells = []
        for a, b in zip(bounds, bounds[1:]):
            inside = [lab for lab in labels if lo < lab.poly.centroid.y < hi
                      and min(b, lab.poly.bounds[2]) - max(a, lab.poly.bounds[0]) >= 0.3 * (lab.poly.bounds[2] - lab.poly.bounds[0])]
            inside.sort(key=lambda lab: (-round(lab.poly.centroid.y, 1), lab.poly.bounds[0]))
            cells.append(((a + b) / 2, " ".join(" ".join(lab.text.split()) for lab in inside).strip()))
        rows.append((lo, hi, cells))
    return rows


def read_tables(labels, lines):
    """[(rows of one shape)] where a row is (bottom, top, [(cell centre x, text)])."""
    flat, upright = _segments(lines)
    labels = [lab for lab in labels if lab.text.strip() and lab.poly is not None]
    by_ends = defaultdict(set)
    for a, b, y in flat:
        if b - a >= 20:
            by_ends[(round(a), round(b))].add(round(y, 2))
    out = []
    for (x0, x1), ys in by_ends.items():
        if len(ys) < MIN_ROWS + 1:
            continue
        shapes = defaultdict(list)
        for row in _rows(x0, x1, sorted(ys), upright, labels):
            shapes[tuple(round(x) for x, _t in row[2])].append(row)
        out += [group for shape, group in shapes.items() if len(shape) >= MIN_COLUMNS and len(group) >= MIN_ROWS]
    return out


def find_empty_cells(labels, lines, area, res):
    for group in read_tables(labels, lines):
        width = len(group[0][2])
        # a column hardly anyone filled in is spare, so it doesn't count against a row
        used = [j for j in range(width) if sum(1 for row in group if row[2][j][1]) >= 0.5 * len(group)] or list(range(width))
        live = sorted((row for row in group
                       if sum(1 for j in used if row[2][j][1]) >= 0.5 * len(used)
                       and not any(w in " ".join(t for _x, t in row[2]).upper() for w in SKIP_ROWS)), key=lambda r: r[0])
        for j in range(width):
            for k in range(1, len(live) - 1):
                if live[k][2][j][1] or not live[k - 1][2][j][1] or not live[k + 1][2][j][1]:
                    continue
                lo, hi, cells = live[k]
                x = cells[j][0]
                first = next((t for _x, t in cells if t), "")
                res.findings.append(Finding(
                    "tables", f'Empty cell in the row of "{first[:24]}"',
                    "The rows above and below have this column filled. Fill it in, or mark it as not applicable.",
                    (x, (lo + hi) / 2), (x - 4, lo, x + 4, hi), zone=zone_name(x, (lo + hi) / 2, area)))


def tables_to_excel(dxf_paths, out_path):
    """Every table on the drawings, one worksheet each, top row first. Returns how many tables were written."""
    import ezdxf
    import xlsxwriter
    from .check import read_labels, read_lines
    book = None
    count = 0
    for path in dxf_paths:
        doc = ezdxf.readfile(path)
        hidden = {lay.dxf.name.upper() for lay in doc.layers if lay.is_off() or lay.is_frozen()}
        msp = doc.modelspace()
        tables = read_tables(read_labels(msp, hidden), read_lines(msp, hidden))
        tables.sort(key=lambda rows: (-max(r[1] for r in rows), min(c[0] for r in rows for c in r[2])))
        for rows in tables:
            if book is None:
                book = xlsxwriter.Workbook(str(out_path))
                wrap = book.add_format({"text_wrap": True, "valign": "top", "border": 1})
            count += 1
            name = f"{Path(path).stem[:20]} {count}".replace(":", " ")
            ws = book.add_worksheet(name[:31])
            widths = {}
            for r, (_lo, _hi, cells) in enumerate(sorted(rows, key=lambda row: -row[1])):
                for c, (_x, text) in enumerate(cells):
                    value = text
                    try:
                        value = float(text) if text and text.replace(".", "", 1).isdigit() else text
                    except ValueError:
                        pass
                    ws.write(r, c, value, wrap)
                    widths[c] = max(widths.get(c, 6), min(len(text) + 2, 50))
            for c, w in widths.items():
                ws.set_column(c, c, w)
    if book is not None:
        book.close()
    return count
