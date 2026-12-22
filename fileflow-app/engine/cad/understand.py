"""Read a sheet the way a drafter does: what it is, what is on it, and whether its parts agree."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

from .check import Finding, read_labels, zone_name
from .profiles import drawn_layer

LINE_RE = re.compile(r'^(\d+(?:[ -]?\d/\d)?)"\s*-\s*([A-Z]{1,5})\s*-\s*(\d{3,6})(?:\s*-\s*([0-9A-Z]{3,10}))?$')
EQUIP_RE = re.compile(r"^\d{3}-[A-Z]{1,3}-\d{3,5}[A-Z]?(?:/[A-Z])?$")
DRAWING_RE = re.compile(r"^[A-Z]{2}-\d{6}(?:-\d{3})?$")
FUNC_RE = re.compile(r"^[A-Z]{2,5}$")
LOOP_RE = re.compile(r"^(\d{4,6})(?:\s*([A-Z]))?$")
NOTE_REF_RE = re.compile(r"\bNOTES?\s+((?:\d{1,3}\s*[,&]?\s*)+)", re.I)
NOTE_ITEM_RE = re.compile(r"^\s*(\d{1,3})\s*(?:[.)]\s*|-\s+)(\S.*)$")
DELETED_RE = re.compile(r"^\s*(deleted|not used|reserved|void)\b", re.I)
REV_RE = re.compile(r"^\d{1,2}[A-Z]?$")
DATE_RE = re.compile(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$")
DETAIL_TITLE_RE = re.compile(r"^(?:SECTION|SECT\.?|DETAIL|DET\.?|VIEW)\s+[\"'\u201c]?([A-Z0-9]{1,3})(?:\s*-\s*[A-Z0-9]{1,3})?[\"'\u201d]?$", re.I)
SECTION_TITLE_RE = re.compile(r"^(?:SECTION|SECT\.?|VIEW)\s+([\"'\u201c]?)([A-Z]{1,3})[\"'\u201d]?\s*-\s*[\"'\u201c]?\2[\"'\u201d]?(?![A-Z0-9])(.*)$", re.I)
SECTION_MARK_RE = re.compile(r"^([\"'\u201c]?)([A-Z]{1,3})[\"'\u201d]?$")
DETAIL_REF_RE = re.compile(r"\b(?:SEE|REFER TO|REF\.?|PER)\s+(?:THE\s+)?((?:SECTION|SECT\.?|DETAIL|DET\.?|VIEW)\s+[\"'\u201c]?([A-Z0-9]{1,3})(?:\s*-\s*[A-Z0-9]{1,3})?[\"'\u201d]?)(?![A-Za-z0-9-])", re.I)
ELSEWHERE_RE = re.compile(r"\b(?:ON|DWG|DRAWING|SHT|SHEET)\b|[A-Z]{1,3}-\d{3,}", re.I)

INSTRUMENT_WORDS = {"F": "flow", "L": "level", "P": "pressure", "T": "temperature", "A": "analyser",
                    "X": "special", "H": "hand", "Z": "position", "S": "speed", "V": "vibration", "W": "weight"}
NOT_FUNCTIONS = {"MIN", "MAX", "NOTE", "NOTES", "THE", "AND", "FOR", "FROM", "NTS", "TYP", "SET", "TO"}
DRAWING_TYPES = {"PID": "Piping and instrumentation diagram", "ILD": "Instrument loop diagram",
                 "IDT": "Instrument detail", "LDT": "Loop detail", "CBL": "Cable layout", "ISO": "Isometric"}
SIGN_OFF = ("ENGG./DATE", "CERT. BY/DATE", "CONST. AGENCY/DATE", "DRAWN BY", "CHECKED BY", "APPROVED BY")
NAMED_FILE_RE = re.compile(r"^(\d{3})-[A-Z]-([A-Z]{2,4})-[A-Z]{2}-\d{6}")
FINAL_ELEMENTS = {"FV", "LV", "PV", "TV", "AV", "XV", "FCV", "LCV", "PCV", "TCV"}


CLOUD_JOIN_MM = 3.0
REV_MARK_RE = re.compile(r"^(\d{1,2}[A-Z]?|[A-Z])$")
TRIANGLE_MM = (3.0, 20.0)
CLOUD_TRIANGLE_REACH_MM = 30.0


def _bbox(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def read_clouds(msp, hidden, labels):
    """Revision clouds as boxes, and the revision triangles near them with the revision written inside."""
    boxes = []
    for e in msp:
        if drawn_layer(e).upper() != "REVISION_CLOUDS" or e.dxf.layer.upper() in hidden:
            continue
        try:
            if e.dxftype() == "LWPOLYLINE":
                boxes.append(list(_bbox([(p[0], p[1]) for p in e.get_points("xy")])))
            elif e.dxftype() == "ARC":
                c, r = e.dxf.center, e.dxf.radius
                boxes.append([c.x - r, c.y - r, c.x + r, c.y + r])
        except Exception:
            continue
    # pieces of one cloud touch: join them
    merged = True
    while merged:
        merged = False
        out = []
        for b in boxes:
            for o in out:
                if b[0] <= o[2] + CLOUD_JOIN_MM and o[0] <= b[2] + CLOUD_JOIN_MM and b[1] <= o[3] + CLOUD_JOIN_MM and o[1] <= b[3] + CLOUD_JOIN_MM:
                    o[:] = [min(o[0], b[0]), min(o[1], b[1]), max(o[2], b[2]), max(o[3], b[3])]
                    merged = True
                    break
            else:
                out.append(list(b))
        boxes = out
    clouds = [tuple(b) for b in boxes if max(b[2] - b[0], b[3] - b[1]) >= 10.0]
    # the revision mark: a short label (1, 01B) inside a triangle or diamond, often drawn as separate edges
    near_clouds = [lab for lab in labels if REV_MARK_RE.match(" ".join(lab.text.split())) and any(
        c[0] - CLOUD_TRIANGLE_REACH_MM <= lab.x <= c[2] + CLOUD_TRIANGLE_REACH_MM and
        c[1] - CLOUD_TRIANGLE_REACH_MM <= lab.y <= c[3] + CLOUD_TRIANGLE_REACH_MM for c in clouds)]
    segments = []
    if near_clouds:
        for e in msp:
            if e.dxftype() != "LWPOLYLINE" or e.dxf.layer.upper() in hidden:
                continue
            pts = [(p[0], p[1]) for p in e.get_points("xy")]
            # a mark's straight edges can be taken in with the cloud beside it; its scallops are curves
            if drawn_layer(e).upper() == "REVISION_CLOUDS" and len(pts) > 2:
                continue
            for (ax, ay), (bx, by) in zip(pts, pts[1:] + (pts[:1] if e.closed else [])):
                if 0.8 <= ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5 <= TRIANGLE_MM[1]:
                    segments.append((ax, ay, bx, by))
    triangles = []
    for lab in near_clouds:
        cx, cy = lab.x + lab.w / 2, lab.y + lab.h / 2
        reach = max(3.0 * lab.h, TRIANGLE_MM[0])
        around = [sg for sg in segments if all(abs(x - cx) <= reach and abs(y - cy) <= reach for x, y in (sg[:2], sg[2:]))]
        # the mark's edges reach out on both sides of the label (a diamond's corners can be level with its ends)
        left = any(min(sg[0], sg[2]) < cx - 0.3 * lab.w for sg in around)
        right = any(max(sg[0], sg[2]) > cx + 0.3 * lab.w for sg in around)
        if len(around) >= 3 and left and right:
            xs = [v for sg in around for v in (sg[0], sg[2])]
            ys = [v for sg in around for v in (sg[1], sg[3])]
            triangles.append({"box": (min(xs), min(ys), max(xs), max(ys)), "rev": " ".join(lab.text.split())})
    return clouds, triangles


HOLD_ITEM_RE = re.compile(r"^HOLD\s+(\d{1,3})\s*[:.\-]")
HOLD_REF_RE = re.compile(r"\bHOLDS?\s*((?:\d{1,3}\s*(?:,|&|AND)?\s*)+)")


def read_holds(labels):
    """Holds the hold list names, and the holds the rest of the sheet refers to: {number: position}."""
    listed, refs = {}, {}
    for lab in labels:
        text = " ".join(lab.text.upper().split())
        m = HOLD_ITEM_RE.match(text)
        if m:
            listed[int(m.group(1))] = (lab.x, lab.y)
            continue
        for m in HOLD_REF_RE.finditer(text):
            for n in re.findall(r"\d{1,3}", m.group(1)):
                refs.setdefault(int(n), (lab.x, lab.y))
    return listed, refs


FEET_INCHES_RE = re.compile(r"^(?:R\s*)?(?:(\d+)\s*'\s*-?\s*)?(\d+)?(?:\s*(\d+)\s*/\s*(\d+))?\s*\"$")
BRACKET_MM_RE = re.compile(r"^\[\s*(\d+(?:\.\d+)?)\s*\]$")
DUAL_TOLERANCE = (1.0, 0.003)  # mm, share: a millimetre figure further off than both is wrong


def _inches(text):
    m = FEET_INCHES_RE.match(text)
    if not m or not any(m.groups()):
        return None
    feet, inch, num, den = m.groups()
    value = float(feet or 0) * 12 + float(inch or 0)
    if num and den and float(den) > 0:
        value += float(num) / float(den)
    return value or None


def read_dual_dimensions(labels):
    """Dimensions written twice, feet and inches over millimetres in brackets: [(imperial label, inches, mm label, mm)]."""
    import math
    out = []
    imperial = [(lab, _inches(" ".join(lab.text.split()))) for lab in labels]
    imperial = [(lab, v) for lab, v in imperial if v]
    for b in labels:
        m = BRACKET_MM_RE.match(" ".join(b.text.split()))
        if not m:
            continue
        bc = (b.poly.centroid.x, b.poly.centroid.y)
        a = math.radians(b.angle)
        best, gap = None, float("inf")
        for lab, v in imperial:
            if abs((lab.angle - b.angle + 180) % 360 - 180) > 5:
                continue
            c = (lab.poly.centroid.x, lab.poly.centroid.y)
            up = -(c[0] - bc[0]) * math.sin(a) + (c[1] - bc[1]) * math.cos(a)
            side = (c[0] - bc[0]) * math.cos(a) + (c[1] - bc[1]) * math.sin(a)
            if not (0.5 * b.h <= up <= 2.5 * max(b.h, lab.h)) or abs(side) > max(b.w, lab.w):
                continue
            d = math.dist(c, bc)
            if d < gap:
                best, gap = (lab, v), d
        if best:
            out.append({"imperial": " ".join(best[0].text.split()), "inches": best[1], "mm_text": " ".join(b.text.split()),
                        "mm": float(m.group(1)), "mm_number": m.group(1), "at": (b.x + b.w, b.y),
                        "handle": b.entity.dxf.handle, "pair_handle": best[0].entity.dxf.handle})
    return out


ELEVATION_RE = re.compile(r"^(?:EL|ELEV)\.?\s*([+-]?)\s*(\d+(?:[.,]\d+)?)$")
ELEVATION_SCALES = (1, 2, 5, 10, 20, 25, 50, 75, 100, 200, 250, 500, 1000)
ELEVATION_COLUMN_MM = 2.0   # labels this close across the sheet are one column of levels
ELEVATION_FIT_MM = 0.6      # labels this close to the line through the column fit it
ELEVATION_OFF_MM = 2.0      # a label further off than this is at the wrong height or has the wrong value
ELEVATION_MIN_FIT = 4
ELEVATION_SPLIT_STEPS = 3.0
ELEVATION_SPLIT_MM = 15.0


def _elevation_mm(text):
    m = ELEVATION_RE.match(" ".join(text.split()).upper())
    if not m:
        return None
    sign, value = m.groups()
    value = value.replace(",", ".")
    mm = float(value) * 1000 if "." in value else float(value)
    if "." not in value and mm < 1000:
        return None
    return -mm if sign == "-" else mm


def read_elevation_columns(labels):
    """Level labels stacked one above the other in a section: [[(label, mm), ...]] by column."""
    levels = [(lab, _elevation_mm(lab.text)) for lab in labels if abs(((lab.angle + 180) % 360) - 180) < 1]
    levels = sorted([(lab, v) for lab, v in levels if v is not None], key=lambda lv: lv[0].x)
    columns, current = [], []
    for lab, v in levels:
        if current and lab.x - current[-1][0].x > ELEVATION_COLUMN_MM:
            columns.append(current)
            current = []
        current.append((lab, v))
    if current:
        columns.append(current)
    # two views can share a column on the sheet: a gap far wider than the usual step starts another one
    split = []
    for column in columns:
        column = sorted(column, key=lambda lv: lv[0].y)
        steps = [b[0].y - a[0].y for a, b in zip(column, column[1:])]
        usual = sorted(steps)[len(steps) // 2] if steps else 0
        part = column[:1]
        for (lab, v), step in zip(column[1:], steps):
            if step > max(ELEVATION_SPLIT_STEPS * usual, ELEVATION_SPLIT_MM):
                split.append(part)
                part = []
            part.append((lab, v))
        split.append(part)
    # a qualifier under a level such as (T.O.S.) belongs to it; a tag or a size in between is another entry in a list
    others = [lab for lab in labels if _elevation_mm(lab.text) is None and any(ch.isdigit() for ch in lab.text)]

    def listed(column):
        """Levels in a list or a callout box, one line in every other, are not drawn at their height."""
        left = sorted(lab.x for lab, _v in column)[len(column) // 2]
        y0, y1 = column[0][0].y, column[-1][0].y
        between = sum(1 for o in others if y0 < o.y < y1 and abs(o.x - left) <= ELEVATION_COLUMN_MM)
        return between >= len(column) - 1

    return [c for c in split if len({v for _l, v in c}) >= ELEVATION_MIN_FIT and not listed(c)]


def _drawn_scale(column):
    """The scale the column is drawn at, if its levels fit one: (mm of level per mm of paper, offset) or None."""
    import statistics
    ratios = []
    for i, (a, va) in enumerate(column):
        for b, vb in column[i + 1:]:
            if abs(a.y - b.y) > 5 and va != vb:
                ratios.append((va - vb) / (a.y - b.y))
    if len(ratios) < 3:
        return None
    ratio = statistics.median(ratios)
    nice = min(ELEVATION_SCALES, key=lambda k: abs(ratio - k))
    if ratio <= 0 or abs(ratio - nice) > 0.03 * nice:
        return None
    offset = statistics.median(v / nice - lab.y for lab, v in column)
    fits = [lab for lab, v in column if abs(v / nice - offset - lab.y) <= ELEVATION_FIT_MM]
    if len(fits) < ELEVATION_MIN_FIT or len(fits) < 0.7 * len(column):
        return None
    return nice, offset


# nominal pipe sizes in inches
PIPE_SIZES = {0.125, 0.25, 0.375, 0.5, 0.75, 1, 1.25, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28,
              30, 32, 34, 36, 38, 40, 42, 44, 46, 48, 52, 54, 56, 60, 64, 66, 68, 72, 76, 80, 84, 88, 96}
SIZE_PATTERN = r"\d+(?:[ -]?\d/\d)?"
REDUCER_RE = re.compile(r"(?<![\d/.-])(" + SIZE_PATTERN + r')"\s*[xX×]\s*(' + SIZE_PATTERN + r')"')


def _size_inches(text):
    m = re.fullmatch(r"(?:(\d+)[ -])?(?:(\d+)/(\d+)|(\d+))", text.strip())
    if not m:
        return None
    whole, num, den, alone = m.groups()
    if alone:
        return float(alone)
    if float(den) == 0:
        return None
    return float(whole or 0) + float(num) / float(den)


def read_reducers(labels):
    out = []
    for lab in labels:
        text = " ".join(lab.text.split())
        for m in REDUCER_RE.finditer(text):
            out.append({"text": m.group(0), "big": _size_inches(m.group(1)), "small": _size_inches(m.group(2)),
                        "at": (lab.x + lab.w, lab.y)})
    return out


# unit: (quantity, gauge or absolute, factor to the base unit); temperature is worked out on its own
UNITS = {
    "psi": ("pressure", "", 6.894757), "psig": ("pressure", "g", 6.894757), "psia": ("pressure", "a", 6.894757),
    "kpa": ("pressure", "", 1.0), "kpag": ("pressure", "g", 1.0), "kpaa": ("pressure", "a", 1.0),
    "mpa": ("pressure", "", 1000.0), "mpag": ("pressure", "g", 1000.0), "mpaa": ("pressure", "a", 1000.0),
    "bar": ("pressure", "", 100.0), "barg": ("pressure", "g", 100.0), "bara": ("pressure", "a", 100.0),
    "kg/cm2": ("pressure", "", 98.0665), "kg/cm2g": ("pressure", "g", 98.0665), "kg/cm2a": ("pressure", "a", 98.0665),
    "°f": ("temperature", "", "F"), "°c": ("temperature", "", "C"),
    "lb": ("mass", "", 0.45359237), "lbs": ("mass", "", 0.45359237), "kg": ("mass", "", 1.0), "kgs": ("mass", "", 1.0),
    "lb/h": ("mass flow", "", 0.45359237), "lb/hr": ("mass flow", "", 0.45359237), "kg/h": ("mass flow", "", 1.0),
    "kg/hr": ("mass flow", "", 1.0),
    "gpm": ("flow", "", 0.2271247), "m3/h": ("flow", "", 1.0), "m3/hr": ("flow", "", 1.0),
    "ft": ("length", "", 0.3048), "m": ("length", "", 1.0), "mm": ("length", "", 0.001),
}
UNIT_PATTERN = (r"(?:°|º|deg\.?)\s*[FC]|psi[ga]?|[km]pa\s*(?:\(\s*[ga]\s*\)|[ga])?|bar\s*(?:\(\s*[ga]\s*\)|[ga])?"
                r"|kg\s*/\s*cm[2²]\s*(?:\(\s*[ga]\s*\)|[ga])?|lb\s*/\s*hr?|kg\s*/\s*hr?|lbs?|kg|gpm|m[3³]\s*/\s*hr?|ft|mm|m")
NUMBER_PATTERN = r"[-+]?\d+(?:[.,]\d+)?"
QUANTITY_RE = re.compile(r"((?:(?:" + NUMBER_PATTERN + r"|-)\s*/\s*)*" + NUMBER_PATTERN + r")\s*(" + UNIT_PATTERN + r")(?![A-Za-z0-9])",
                         re.I)
INTERLEAVED_RE = re.compile(r"((?:" + NUMBER_PATTERN + r")\s*\[\s*" + NUMBER_PATTERN + r"\s*\](?:\s*/\s*" + NUMBER_PATTERN
                            + r"\s*\[\s*" + NUMBER_PATTERN + r"\s*\])*)\s*(" + UNIT_PATTERN + r")\s*\[\s*(" + UNIT_PATTERN
                            + r")\s*\]", re.I)
UNIT_TOLERANCE = 0.005  # share; at least one step of the last written decimal


def _unit_key(unit):
    u = re.sub(r"[\s()]", "", unit.lower()).replace("º", "°").replace("²", "2").replace("³", "3")
    u = re.sub(r"^deg\.?", "°", u)
    return u if u in UNITS else None


def _unit_name(key):
    for a, b in (("kpa", "kPa"), ("mpa", "MPa"), ("°f", "°F"), ("°c", "°C"), ("gpm", "GPM"), ("cm2", "cm²"), ("m3", "m³")):
        key = key.replace(a, b)
    return key


def _number(text):
    text = text.strip()
    if text == "-":
        return None
    if re.fullmatch(r"[-+]?\d{1,3},\d{3}", text):
        text = text.replace(",", "")
    return text.replace(",", ".")


def _quantities(text):
    out = []
    for m in QUANTITY_RE.finditer(text):
        key = _unit_key(m.group(2))
        if not key:
            continue
        for part in m.group(1).split("/"):
            out.append((_number(part), key))
    return out


def _converted(value, unit, other):
    kind, _ga, factor = UNITS[unit]
    if kind == "temperature":
        c = (value - 32) * 5 / 9 if factor == "F" else value
        return c * 9 / 5 + 32 if UNITS[other][2] == "F" else c
    return value * factor / UNITS[other][2]


def _unit_pair(first, second):
    """Values written in one unit and again in another, in the same order: [(value, unit, written, unit)]."""
    out = []
    for kind in {UNITS[u][0] for _v, u in first}:
        a = [(v, u) for v, u in first if UNITS[u][0] == kind]
        b = [(v, u) for v, u in second if UNITS[u][0] == kind]
        if len(a) != len(b):
            return []
        for (va, ua), (vb, ub) in zip(a, b):
            if ua == ub or UNITS[ua][2] == UNITS[ub][2] or {UNITS[ua][1], UNITS[ub][1]} == {"g", "a"}:
                return []
            if (va is None) != (vb is None):
                return []
            if va is not None:
                out.append((va, ua, vb, ub))
    return out


def read_unit_pairs(labels):
    """Values written twice, in two units, one of them in brackets: [{written, want, ...}]."""
    out = []
    for lab in labels:
        text = " ".join(lab.text.split())
        pairs = []
        m = INTERLEAVED_RE.search(text)
        if m and _unit_key(m.group(2)) and _unit_key(m.group(3)):
            ua, ub = _unit_key(m.group(2)), _unit_key(m.group(3))
            for va, vb in re.findall(r"(" + NUMBER_PATTERN + r")\s*\[\s*(" + NUMBER_PATTERN + r")\s*\]", m.group(1)):
                pairs += _unit_pair([(_number(va), ua)], [(_number(vb), ub)])
        else:
            start = 0
            for b in re.finditer(r"\(([^()]*)\)|\[([^\[\]]*)\]", text):
                inside = b.group(1) if b.group(1) is not None else b.group(2)
                before, after = _quantities(text[start:b.start()]), _quantities(inside)
                if before and after:
                    pairs += _unit_pair(before, after)
                start = b.end()
        for va, ua, vb, ub in pairs:
            want = _converted(float(va), ua, ub)
            places = len(vb.split(".")[1]) if "." in vb else 0
            out.append({"value": va, "unit": ua, "written": vb, "other": ub, "want": want, "places": places,
                        "text": text, "at": (lab.x + lab.w, lab.y), "handle": lab.entity.dxf.handle})
    return out


def read_facts(doc):
    """Everything a checker or a reader needs to know about the sheet, as plain data."""
    msp = doc.modelspace()
    hidden = {lay.dxf.name.upper() for lay in doc.layers if lay.is_off() or lay.is_frozen()} | {"CHECK_CHANGES"}
    labels = [lab for lab in read_labels(msp, hidden) if lab.text and lab.poly is not None]
    title = [lab for lab in labels if lab.layer == "TITLE_BLOCK_TEXT"]
    body = [lab for lab in labels if lab.layer != "TITLE_BLOCK_TEXT"]
    facts = {"title_block": read_title_block(title), "lines": [], "equipment": [], "instruments": [],
             "drawing_refs": [], "note_refs": defaultdict(list), "notes": {},
             "all_text": [(lab.x, lab.y, " ".join(lab.text.split())) for lab in body if len(lab.text.strip()) > 2],
             "detail_titles": {}, "detail_refs": [], "section_titles": {}, "section_marks": []}
    facts["clouds"], facts["rev_triangles"] = read_clouds(msp, hidden, body)
    facts["holds_listed"], facts["hold_refs"] = read_holds(body)
    facts["dual_dimensions"] = read_dual_dimensions(body)
    facts["unit_pairs"] = read_unit_pairs(labels)
    facts["reducers"] = read_reducers(body)
    facts["elevation_columns"] = read_elevation_columns(body)

    for lab in labels:
        text = " ".join(lab.text.split())
        m = LINE_RE.match(text)
        if m:
            facts["lines"].append({"text": text, "size": m.group(1), "service": m.group(2), "number": m.group(3),
                                   "spec": m.group(4) or "", "at": (lab.x, lab.y)})
        if EQUIP_RE.match(text):
            facts["equipment"].append({"tag": text, "at": (lab.x, lab.y)})
        if DRAWING_RE.match(text) and lab.layer != "TITLE_BLOCK_TEXT":
            facts["drawing_refs"].append({"drawing": text, "at": (lab.x, lab.y)})
        for m in NOTE_REF_RE.finditer(text):
            for n in re.findall(r"\d{1,3}", m.group(1)):
                facts["note_refs"][int(n)].append((lab.x, lab.y))
        m = DETAIL_TITLE_RE.match(text)
        if m:
            facts["detail_titles"][m.group(1).upper()] = (lab.x, lab.y)
        m = SECTION_TITLE_RE.match(text)
        if m and (m.group(1) or len(m.group(2)) >= 2):
            facts["section_titles"][m.group(2).upper()] = {"at": (lab.x, lab.y), "elsewhere": bool(re.search(r"DWG|DRAWING", m.group(3), re.I))}
        m = SECTION_MARK_RE.match(text)
        if m and (m.group(1) or len(m.group(2)) >= 2):
            facts["section_marks"].append(m.group(2).upper())
        if not ELSEWHERE_RE.search(text):
            for m in DETAIL_REF_RE.finditer(text):
                facts["detail_refs"].append({"text": m.group(1), "mark": m.group(2).upper(), "at": (lab.x, lab.y)})
        m = NOTE_ITEM_RE.match(text)
        if m and abs(lab.angle) < 1 and int(m.group(1)) < 200:
            dropped = bool(DELETED_RE.search(m.group(2)))
            if dropped or (len(text) >= 15 and len(m.group(2).split()) >= 2):
                facts["notes"][int(m.group(1))] = {"text": m.group(2).strip(), "at": (lab.x, lab.y), "deleted": dropped}
    facts["instruments"] = read_instruments(body)
    facts["note_refs"] = dict(facts["note_refs"])
    return facts


def read_instruments(labels):
    """A function code above a loop number, centred on each other: the two lines inside a tag bubble."""
    numbers = []
    functions = []
    for lab in labels:
        text = lab.text.strip()
        m = LOOP_RE.match(text)
        if m:
            numbers.append((lab, m.group(1), m.group(2) or ""))
        elif FUNC_RE.match(text) and text not in NOT_FUNCTIONS:
            functions.append(lab)
    found = []
    for lab, number, suffix in numbers:
        cx = lab.x + lab.w / 2
        best = None
        for f in functions:
            dy = f.y - lab.y
            if 0.5 * lab.h < dy < 3.0 * lab.h and abs(f.x + f.w / 2 - cx) < 1.5 * lab.h:
                if best is None or dy < best[0]:
                    best = (dy, f)
        if best:
            code = best[1].text.strip()
            found.append({"tag": f"{code}-{number}{suffix}", "code": code, "loop": number, "at": (lab.x, lab.y), "w": lab.w, "h": lab.h})
    return found


def read_title_block(labels):
    """Values sit under or beside their captions; caption positions differ per template."""
    by_text = {" ".join(lab.text.upper().split()): lab for lab in labels}
    # "SHT. NO." and "SHT.NO" are the same caption, but "REV" over a table column is not "REV."
    plain = lambda text: re.sub(r"[\s.]", "", text.upper())
    by_plain = {plain(lab.text): lab for lab in labels if len(plain(lab.text)) >= 5}
    block = {}
    places = {}

    def under(caption, pattern=None, reach=2.5, field=None):
        cap = by_text.get(caption) or by_plain.get(plain(caption))
        if not cap:
            return ""
        if field:
            places[field] = cap.poly.bounds
        best = None
        for lab in labels:
            if lab is cap or (pattern and not re.fullmatch(pattern, lab.text.strip())):
                continue
            dy = lab.y - cap.y
            if -0.3 * cap.h < abs(dy) < reach * max(cap.h, lab.h) * 2 and abs(lab.x - cap.x) < 3 * cap.w + 15:
                d = abs(dy) + 0.3 * abs(lab.x - cap.x)
                if best is None or d < best[0]:
                    best = (d, lab)
        if best and field:
            places[field] = best[1].poly.bounds
        return best[1].text.strip() if best else ""

    block["drawing_number"] = under("DRAWING NUMBER", r"[A-Z]{1,2}-?\d{6}|[A-Z]{2}-\d{6}", field="drawing_number")
    # sheets can carry a prefix, such as FS3 on the front sheets of a list
    sheet = r"[A-Z]{0,3}\d{1,4}[A-Z]?"
    block["sheet"] = (under("SHT. NO.", sheet, field="sheet") or under("SHEET NO.", sheet, field="sheet")
                      or under("SHEET", r"\d{1,4}", field="sheet"))
    block["revision"] = under("REV. NO.", r"\d{1,2}[A-Z]?", field="revision") or under("REV.", r"\d{1,2}[A-Z]?", field="revision")
    block["plant"] = under("PLANT NO.", r"\d{2,4}")
    block["type"] = under("DRAWING TYPE", r"[A-Z]{2,5}")
    named = DRAWING_TYPES.get(block["type"], "")
    if named:
        block["title"] = named
    for lab in labels:
        t = lab.text.upper()
        if not named and ("DIAGRAM" in t or "LAYOUT" in t or "ARRANGEMENT" in t or "DETAIL" in t) and len(t) > 10:
            block.setdefault("title", lab.text.strip())
    revs = []
    dates = sorted((lab for lab in labels if DATE_RE.match(lab.text.strip())), key=lambda lab: lab.y)
    for d in dates:
        same = [lab for lab in labels if abs(lab.y - d.y) < 0.6 * d.h and lab.x < d.x and REV_RE.match(lab.text.strip())]
        if same:
            rev = max(same, key=lambda lab: lab.x)
            desc = [lab.text.strip() for lab in labels if abs(lab.y - d.y) < 0.6 * d.h and lab.x > d.x and len(lab.text) > 8]
            revs.append({"rev": rev.text.strip(), "date": d.text.strip(), "description": desc[0] if desc else ""})
    block["revisions"] = revs
    block["unsigned"] = []
    for lab in labels:
        caption = plain(lab.text)
        # the construction box is filled in on site, so it is empty on every issued sheet
        if caption in {plain(c) for c in SIGN_OFF} and not caption.startswith("CONST"):
            below = [o for o in labels if o is not lab and 0.3 * lab.h < lab.y - o.y < 4.0 * lab.h
                     and abs((o.x + o.w / 2) - (lab.x + lab.w / 2)) < 0.6 * max(lab.w, o.w) and any(ch.isalnum() for ch in o.text)]
            if not below:
                block["unsigned"].append((" ".join(lab.text.split()), lab.poly.bounds))
    block["places"] = places
    return block


def _finding(kind, title, guide, at, area, box=None):
    x, y = at
    pad = 8.0
    return Finding(kind, title, guide, (x, y), box or (x - pad, y - pad, x + pad, y + pad), zone=zone_name(x, y, area))


def check_notes(facts, area, out):
    notes, refs = facts["notes"], facts["note_refs"]
    if not notes:
        return
    for n, places in sorted(refs.items()):
        if n not in notes:
            out.append(_finding("notes", f"NOTE {n} is called up but is not in the notes list",
                                "Add the note, or correct the reference on the drawing.", places[0], area))
        elif notes[n].get("deleted"):
            out.append(_finding("notes", f"NOTE {n} is called up, but that note is deleted",
                                "Remove the callout, or restore the note if it still applies. "
                                "Something on the sheet may be relying on it.", places[0], area))
    idle = [n for n, note in sorted(notes.items()) if n not in refs and not note.get("deleted")]
    if idle and len(refs) >= 3:
        out.append(_finding("notes", f"Notes never called up: {', '.join(map(str, idle))}",
                            "General notes need no callout. If one of these should point at something, add it.",
                            notes[idle[0]]["at"], area))


def check_details(facts, area, out):
    for ref in facts.get("detail_refs", []):
        if ref["mark"] not in facts["detail_titles"]:
            out.append(_finding("notes", f'"{ref["text"]}" is referred to, but it is not on this sheet',
                                "Add the detail, or add the drawing number it is on.", ref["at"], area))


def check_lines(facts, area, out):
    lines = facts["lines"]
    specs = [ln["spec"] for ln in lines if ln["spec"]]
    if len(specs) < 3:
        return
    shape = Counter(re.sub(r"[A-Z]", "A", re.sub(r"\d", "9", s)) for s in specs)
    common, _count = shape.most_common(1)[0]
    by_number = defaultdict(list)
    for ln in lines:
        by_number[ln["number"]].append(ln)
    for number, group in by_number.items():
        kinds = {g["spec"] for g in group if g["spec"]}
        if len(kinds) > 1:
            out.append(_finding("lines", f"Line {number} has two pipe specs: {', '.join(sorted(kinds))}",
                                "A spec break needs a marker on the line. If there is none, one label is wrong.",
                                group[0]["at"], area))
        services = {g["service"] for g in group}
        if len(services) > 1:
            out.append(_finding("lines", f"Line {number} has two service codes: {', '.join(sorted(services))}",
                                "One line number should carry one service. Check both labels.", group[0]["at"], area))
    for ln in lines:
        if not ln["spec"]:
            out.append(_finding("lines", f'Line label "{ln["text"]}" has no pipe spec',
                                "Complete the label, or check that the spec did not split onto another text.",
                                ln["at"], area))
        elif re.sub(r"[A-Z]", "A", re.sub(r"\d", "9", ln["spec"])) != common:
            out.append(_finding("lines", f'Line label "{ln["text"]}" has an unusual spec format',
                                f"Most specs on this sheet look like {specs[0]}. Check this one for a typing slip.",
                                ln["at"], area))


def check_instruments(facts, area, out):
    items = facts["instruments"]
    counts = Counter(i["tag"] for i in items)
    first = {}
    for i in items:
        first.setdefault(i["tag"], i)
    for tag, c in counts.items():
        if c > 1:
            out.append(_finding("tags", f"Tag {tag} appears {c} times",
                                "A tag should be unique unless it is the same device drawn twice. Check the copies.",
                                first[tag]["at"], area))
    loops = defaultdict(set)
    for i in items:
        loops[i["loop"]].add(i["code"])
    for i in first.values():
        if i["code"] in FINAL_ELEMENTS and len(loops[i["loop"]]) == 1:
            out.append(_finding("tags", f"Valve {i['tag']} has nothing else in loop {i['loop']} on this sheet",
                                "A control valve normally has a controller or transmitter in its loop. "
                                "It may be on another sheet: confirm the loop is complete.", i["at"], area))


def check_title_block(facts, source_name, area, out):
    block = facts["title_block"]
    corner = (area[2] - 10, area[1] + 10)
    places = block.get("places", {})

    def at(field):
        """A mark goes on the field it is about; with no field to point at, it marks the corner without a box."""
        box = places.get(field)
        return ((box[2], box[3]), box) if box else (corner, (corner[0], corner[1], corner[0], corner[1]))

    number = block.get("drawing_number", "")
    digits = re.sub(r"\D", "", number)
    # a loop sheet is often filed under its loop number, not its drawing number: only a file named like a drawing is compared
    if digits and re.search(r"\d{6}", Path(source_name).stem) and digits not in re.sub(r"\D", "", source_name):
        where, box = at("drawing_number")
        out.append(_finding("title", f"Title block says {number}, but the file is named {source_name}",
                            "Check the file belongs to this drawing.", where, area, box))
    revs = block.get("revisions") or []
    current = block.get("revision", "")
    if current and revs and current not in [r["rev"] for r in revs]:
        where, box = at("revision")
        out.append(_finding("title", f"Title block revision {current} is not in the revision table",
                            "Add the revision row, or correct the revision in the title block.", where, area, box))
    check_revision_rows(revs, current, at, area, out)
    for caption, box in block.get("unsigned", []):
        out.append(_finding("title", f"Title block: {caption} is empty", "Add the name or initials and the date for this revision.",
                            (box[2], box[3]), area, box))
    named = NAMED_FILE_RE.match(Path(source_name).name)
    if named:
        plant, kind = named.groups()
        if block.get("plant") and block["plant"] != plant:
            where, box = at("plant")
            out.append(_finding("title", f"Title block says plant {block['plant']}, but the file name says {plant}",
                                "Check the file belongs to this plant.", where, area, box))
        if block.get("type") and block["type"] != kind:
            where, box = at("type")
            out.append(_finding("title", f"Title block says drawing type {block['type']}, but the file name says {kind}",
                                "Check the file belongs to this drawing.", where, area, box))
    missing = [(c, k) for c, k in (("drawing number", "drawing_number"), ("sheet number", "sheet"), ("revision", "revision"))
               if not block.get(k)]
    if number and missing:
        where, box = at(missing[0][1])
        out.append(_finding("title", f"Title block: could not find the {' and '.join(c for c, _k in missing)}",
                            "Check these fields are filled in.", where, area, box))
    elif not number:
        where, box = at("drawing_number")
        out.append(_finding("title", "Title block layout not recognised, so its fields were not checked",
                            "Check the drawing number, sheet and revision by eye.", where, area, box))


def _date_values(text):
    """A date can be month first or day first. Returns every way it can be read, as comparable numbers."""
    a, b, y = (int(x) for x in re.split(r"[/-]", text))
    y = y + 2000 if y < 100 else y
    return [y * 10000 + m * 100 + d for m, d in ((a, b), (b, a)) if 1 <= m <= 12 and 1 <= d <= 31]


def check_revision_rows(revs, current, at, area, out):
    dates = defaultdict(set)
    for row in revs:
        dates[row["rev"]].add(row["date"])
    for rev, seen in dates.items():
        if len(seen) > 1:
            where, box = at("revision")
            out.append(_finding("title", f"Revision {rev} appears twice in the revision table, dated {' and '.join(sorted(seen))}",
                                "One row is out of date or has the wrong revision.", where, area, box))
    own = [row for row in revs if row["rev"] == current]
    if not own:
        return
    latest = max(max(_date_values(row["date"]) or [0]) for row in own)
    for row in revs:
        if row["rev"] != current and min(_date_values(row["date"]) or [0]) > latest:
            where, box = at("revision")
            out.append(_finding("title", f"Title block says revision {current}, but revision {row['rev']} in the table is later ({row['date']})",
                                "Bring the title block up to the latest revision.", where, area, box))
            return


def _rev_form(text):
    return re.sub(r"[A-Z]", "A", re.sub(r"\d", "9", text))


def check_revision_clouds(facts, area, out):
    """Each revision cloud needs a revision mark beside it, showing the revision it belongs to.

    Only on sheets that mark their clouds at all: elsewhere what looks like a cloud may be something else drawn in scallops.
    """
    current = facts["title_block"].get("revision", "")
    marks = [t for t in facts.get("rev_triangles", []) if not current or _rev_form(t["rev"]) == _rev_form(current)]
    if not marks:
        return
    for cloud in facts.get("clouds", []):
        x0, y0, x1, y1 = cloud
        near = [t for t in marks
                if t["box"][0] <= x1 + CLOUD_TRIANGLE_REACH_MM and t["box"][2] >= x0 - CLOUD_TRIANGLE_REACH_MM
                and t["box"][1] <= y1 + CLOUD_TRIANGLE_REACH_MM and t["box"][3] >= y0 - CLOUD_TRIANGLE_REACH_MM]
        if not near:
            out.append(_finding("revisions", "Revision cloud without a revision mark",
                                "Add the revision triangle beside the cloud, showing the revision.", (x1, y1), area, cloud))
        elif current and facts["title_block"].get("revisions") and all(t["rev"] != current for t in near):
            out.append(_finding("revisions", f"Revision cloud marked {near[0]['rev']}, but the sheet is at revision {current}",
                                "Old clouds are removed at the next revision, or the mark is updated.", (x1, y1), area, cloud))


def check_holds(facts, area, out):
    """A hold the sheet refers to must be in its hold list."""
    listed = facts.get("holds_listed", {})
    if not listed:
        return
    for n, (x, y) in sorted(facts.get("hold_refs", {}).items()):
        if n not in listed:
            out.append(_finding("holds", f"HOLD {n} is referred to but is not in the hold list",
                                "Add the hold to the hold list, or correct the reference.", (x, y), area))


def check_dual_dimensions(facts, area, out):
    """Feet and inches and the millimetres written under them must be the same length."""
    for d in facts.get("dual_dimensions", []):
        want = d["inches"] * 25.4
        if abs(want - d["mm"]) > max(DUAL_TOLERANCE[0], DUAL_TOLERANCE[1] * want):
            f = _finding("calculation", f'{d["imperial"]} is {want:.1f} mm, but {d["mm_text"]} is written under it',
                         "Check which figure is right and correct the other.", d["at"], area)
            old = d.get("mm_number", "")
            places = len(old.split(".")[1]) if "." in old else 0
            new = f"{want:.{places}f}"
            if d.get("handle") and old and new != old:
                f.fix = {"handle": d["handle"], "old": old, "new": new, "cloud_with": [d.get("pair_handle")],
                         "label": f'Write {d["mm_text"].replace(old, new, 1)}'}
            out.append(f)


def check_elevations(facts, area, out):
    """In a section drawn to scale, a level label must sit at the height its value says."""
    for column in facts.get("elevation_columns", []):
        fit = _drawn_scale(column)
        if not fit:
            continue
        scale, offset = fit
        repeated = {v for v, n in Counter(v for _l, v in column).items() if n > 1}
        for lab, v in column:
            # a level written twice is a callout or a legend as well as the level itself
            if v in repeated:
                continue
            off = v / scale - offset - lab.y
            if abs(off) > ELEVATION_OFF_MM:
                text = " ".join(lab.text.split())
                gap = round(abs(off) * scale, -1)
                out.append(_finding("calculation", f"{text} is drawn {gap:,.0f} mm {'lower' if off > 0 else 'higher'} than its value",
                                    f"The other levels in this column are drawn at 1:{scale}. Check the level, or move it to its height.",
                                    (lab.x + lab.w, lab.y), area))


def check_pipe_sizes(facts, area, out):
    """Line and reducer sizes must be nominal pipe sizes, and a reducer must change the size."""
    for ln in facts["lines"]:
        size = _size_inches(ln["size"])
        if size is not None and size not in PIPE_SIZES:
            out.append(_finding("lines", f'Line label "{ln["text"]}" has a size that is not a pipe size',
                                "Check the size against the line list.", ln["at"], area))
    for r in facts.get("reducers", []):
        if r["big"] is None or r["small"] is None:
            continue
        odd = [v for v in (r["big"], r["small"]) if v not in PIPE_SIZES]
        if odd:
            out.append(_finding("lines", f'Reducer {r["text"]} has a size that is not a pipe size',
                                "Check the reducer sizes against the lines on both sides.", r["at"], area))
        elif r["big"] == r["small"]:
            out.append(_finding("lines", f'Reducer {r["text"]} has the same size at both ends',
                                "Check the reducer sizes against the lines on both sides.", r["at"], area))


def check_unit_pairs(facts, area, out):
    """A value written in two units must be the same value in both."""
    for d in facts.get("unit_pairs", []):
        written = float(d["written"])
        if abs(d["want"] - written) <= max(UNIT_TOLERANCE * abs(d["want"]), 10 ** -d["places"]):
            continue
        unit, other = _unit_name(d["unit"]), _unit_name(d["other"])
        f = _finding("calculation", f'{d["value"]} {unit} is {d["want"]:.{d["places"]}f} {other}, but {d["written"]} {other} is written beside it',
                     "Check which figure is right and correct the other.", d["at"], area)
        new = f'{d["want"]:.{d["places"]}f}'
        if d.get("handle") and new != d["written"] and d["text"].count(d["written"]) == 1:
            f.fix = {"handle": d["handle"], "old": d["written"], "new": new, "label": f"Write {new} {other}"}
        out.append(f)


def check_sheet(facts, source_name, area):
    out = []
    check_unit_pairs(facts, area, out)
    check_pipe_sizes(facts, area, out)
    check_elevations(facts, area, out)
    check_dual_dimensions(facts, area, out)
    check_holds(facts, area, out)
    check_revision_clouds(facts, area, out)
    check_notes(facts, area, out)
    check_details(facts, area, out)
    check_lines(facts, area, out)
    check_instruments(facts, area, out)
    check_title_block(facts, source_name, area, out)
    return out


def describe(facts, source_name):
    """A few plain sentences saying what the sheet is and what is on it."""
    block = facts["title_block"]
    parts = []
    head = block.get("title") or Path(source_name).stem
    ident = " ".join(x for x in (block.get("drawing_number"), f"sheet {block['sheet']}" if block.get("sheet") else "",
                                 f"revision {block['revision']}" if block.get("revision") else "") if x)
    parts.append(f"{head}{', ' + ident if ident else ''}.")
    if facts["equipment"]:
        tags = sorted({e["tag"] for e in facts["equipment"]})
        parts.append(f"Equipment: {', '.join(tags[:8])}{' and more' if len(tags) > 8 else ''}.")
    if facts["lines"]:
        numbers = {ln["number"] for ln in facts["lines"]}
        services = Counter(ln["service"] for ln in facts["lines"])
        top = ", ".join(s for s, _c in services.most_common(4))
        parts.append(f"{len(numbers)} line numbers, mostly service {top}.")
    if facts["instruments"]:
        kinds = Counter(INSTRUMENT_WORDS.get(i["code"][0], "other") for i in facts["instruments"])
        loops = {i["loop"] for i in facts["instruments"]}
        kind_text = ", ".join(f"{c} {k}" for k, c in kinds.most_common(4))
        parts.append(f"{len(facts['instruments'])} instrument tags in {len(loops)} loops ({kind_text}).")
    if facts["notes"]:
        live = sum(1 for n in facts["notes"].values() if not n.get("deleted"))
        parts.append(f"{live} numbered notes, {len(facts['note_refs'])} called up on the sheet.")
    refs = sorted({r["drawing"] for r in facts["drawing_refs"]})
    if refs:
        parts.append(f"Refers to {len(refs)} other drawing{'s' if len(refs) > 1 else ''}: {', '.join(refs[:5])}{' and more' if len(refs) > 5 else ''}.")
    return " ".join(parts)


def check_set(sheets):
    """Across sheets. sheets: [(source name, facts, area)]. Returns {source name: [Finding]}."""
    out = defaultdict(list)
    by_drawing = {}
    for name, facts, area in sheets:
        number = facts["title_block"].get("drawing_number", "")
        sheet = facts["title_block"].get("sheet", "")
        if number:
            by_drawing[f"{number}-{sheet}" if sheet else number] = (name, facts, area)
    for key, (name, facts, area) in by_drawing.items():
        for ref in facts["drawing_refs"]:
            target = by_drawing.get(ref["drawing"])
            if not target or target[0] == name:
                continue
            back = {r["drawing"] for r in target[1]["drawing_refs"]}
            if key not in back:
                out[name].append(_finding("across", f"Points to {ref['drawing']}, but that sheet does not point back",
                                          "Off-page connectors should match on both sheets. Check the line carries on.",
                                          ref["at"], area))
    # sheets of one drawing go out together: they should carry the same revision and the same issue status
    family = defaultdict(list)
    for name, facts, area in sheets:
        block = facts["title_block"]
        if block.get("drawing_number"):
            revs = block.get("revisions") or []
            family[block["drawing_number"]].append((name, block.get("revision", ""), revs[-1]["description"] if revs else "", area, block))
    # a section drawn on one sheet is cut on another: across all sheets of the drawing, every section needs its cut
    by_number = defaultdict(list)
    for name, facts, area in sheets:
        number = facts["title_block"].get("drawing_number")
        if number:
            by_number[number].append((name, facts, area))
    for number, members in by_number.items():
        if len(members) < 2:
            continue
        cuts = {c for _n, f, _a in members for c in f.get("section_marks", [])}
        for name, facts, area in members:
            for letters, title in sorted(facts.get("section_titles", {}).items()):
                if letters not in cuts and not title["elsewhere"]:
                    out[name].append(_finding("across", f"Section {letters}-{letters} has no section cut on any sheet of {number}",
                                              "Add the cut marks where the section is taken, or say which drawing it is cut on.",
                                              title["at"], area))
    for number, members in family.items():
        if len(members) < 2:
            continue
        for index, label in ((1, "revision"), (2, "status")):
            values = Counter(m[index] for m in members if m[index])
            if len(values) < 2:
                continue
            usual, _n = values.most_common(1)[0]
            for m in members:
                if m[index] and m[index] != usual:
                    box = m[4].get("places", {}).get("revision")
                    where = (box[2], box[3]) if box else (m[3][2] - 10, m[3][1] + 10)
                    out[m[0]].append(_finding("across", f"This sheet of {number} shows {label} {m[index]}, the other sheets show {usual}",
                                              "Sheets of one drawing are issued together. Bring this one in line, or the others.", where, m[3], box))
    specs = defaultdict(dict)
    for name, facts, area in sheets:
        for ln in facts["lines"]:
            if ln["spec"]:
                specs[ln["number"]].setdefault(ln["spec"], (name, ln, area))
    for number, kinds in specs.items():
        if len(kinds) > 1 and len({v[0] for v in kinds.values()}) > 1:
            names = ", ".join(f"{k} on {Path(v[0]).stem}" for k, v in kinds.items())
            for name, ln, area in kinds.values():
                out[name].append(_finding("across", f"Line {number} changes spec between sheets: {names}",
                                          "Check for a spec break, or correct the wrong sheet.", ln["at"], area))
    seen = defaultdict(set)
    where = {}
    for name, facts, area in sheets:
        for i in facts["instruments"]:
            seen[i["tag"]].add(name)
            where[(i["tag"], name)] = (i["at"], area)
    for tag, names in seen.items():
        if len(names) > 1:
            for name in names:
                at, area = where[(tag, name)]
                others = ", ".join(Path(n).stem for n in names if n != name)
                out[name].append(_finding("across", f"Tag {tag} is also on {others}",
                                          "Fine if it is the same device continued. Otherwise one tag is wrong.", at, area))
    return dict(out)


def text_rows(facts, row_mm=4.0, limit=9000):
    """The sheet's text as reading lines: nearby words on one row, so values stay beside their captions."""
    rows = defaultdict(list)
    for x, y, text in facts["all_text"]:
        rows[round(y / row_mm)].append((x, text))
    out, size = [], 0
    for key in sorted(rows, reverse=True):
        line = " | ".join(t for _x, t in sorted(rows[key]))
        size += len(line)
        if size > limit:
            break
        out.append(line)
    return out


def facts_for_questions(facts, source_name, findings):
    """A compact description of the sheet: the only thing the question box may answer from."""
    block = facts["title_block"]
    return {
        "text_on_sheet_top_to_bottom": text_rows(facts),
        "file": source_name,
        "title_block": {k: v for k, v in block.items() if v and k != "places"},
        "equipment": sorted({e["tag"] for e in facts["equipment"]}),
        "line_numbers": sorted({ln["text"] for ln in facts["lines"]}),
        "instruments": sorted({i["tag"] for i in facts["instruments"]}),
        "notes": {str(n): v["text"] for n, v in sorted(facts["notes"].items())},
        "notes_called_up": sorted(facts["note_refs"]),
        "other_drawings": sorted({r["drawing"] for r in facts["drawing_refs"]}),
        "problems": [{"what": f.title, "zone": f.zone, "fixed": f.fixed} for f in findings if f.kind != "moved"],
    }


def find_text(dxf_paths, query):
    """Every place on the sheets where the text appears, spaces and dashes ignored: [{dxf, text, zone, box}]."""
    import ezdxf
    from .check import find_frame, read_lines
    want = re.sub(r"[^0-9A-Z]", "", query.upper())
    if len(want) < 2:
        return []
    out = []
    for path in dxf_paths:
        try:
            doc = ezdxf.readfile(path) if str(path).lower().endswith(".dxf") else None
        except Exception:
            continue
        if doc is None:
            continue
        hidden = {lay.dxf.name.upper() for lay in doc.layers if lay.is_off() or lay.is_frozen()}
        msp = doc.modelspace()
        labels = [lab for lab in read_labels(msp, hidden) if lab.text and lab.poly is not None]
        hits = [(" ".join(lab.text.split()), lab.x, lab.y, lab.poly.bounds) for lab in labels
                if want in re.sub(r"[^0-9A-Z]", "", lab.text.upper())]
        # an instrument tag is written in two lines inside its bubble, function above loop number
        for ins in read_instruments(labels):
            if want in re.sub(r"[^0-9A-Z]", "", ins["tag"].upper()):
                x, y = ins["at"]
                hits.append((ins["tag"], x, y, (x - ins["h"], y - ins["h"], x + ins["w"] + ins["h"], y + 3 * ins["h"])))
        if not hits:
            continue
        frame, ext = find_frame(read_lines(msp, hidden))
        area = frame or ext or (0, 0, 1, 1)
        for text, x, y, b in hits:
            out.append({"dxf": str(path), "text": text, "zone": zone_name(x, y, area), "box": [round(v, 2) for v in b]})
    return out


TITLE_FIELDS = (("drawing_number", "DRAWING_NO"), ("title", "TITLE"), ("revision", "REVISION"), ("sheet", "SHEET"),
                ("plant", "PLANT"), ("type", "DRAWING_TYPE"))


def write_title_data(dxf_path, doc=None):
    """The title block's fields stored where document systems look for them: the file's own properties and the
    hidden attributes of a TITLE_DATA block. Nothing visible changes. Returns the fields found."""
    import ezdxf
    opened = doc is not None
    doc = doc if opened else ezdxf.readfile(dxf_path)
    msp = doc.modelspace()
    hidden = {lay.dxf.name.upper() for lay in doc.layers if lay.is_off() or lay.is_frozen()}
    labels = [lab for lab in read_labels(msp, hidden) if lab.text and lab.poly is not None and lab.layer == "TITLE_BLOCK_TEXT"]
    if not labels:
        return {}
    block = read_title_block(labels)
    found = {tag: str(block[key]) for key, tag in TITLE_FIELDS if block.get(key)}
    if not found:
        return {}
    for tag, value in found.items():
        doc.header.custom_vars.append(tag, value)
    name = "TITLE_DATA"
    if name not in doc.blocks:
        blk = doc.blocks.new(name)
        for i, (_key, tag) in enumerate(TITLE_FIELDS):
            blk.add_attdef(tag, (0, -i * 3.0), dxfattribs={"height": 2.5, "flags": 1})
    x = min(lab.x for lab in labels)
    y = min(lab.y for lab in labels)
    ref = msp.add_blockref(name, (x, y), dxfattribs={"layer": "TITLE_BLOCK_TEXT"})
    for i, (_key, tag) in enumerate(TITLE_FIELDS):
        if tag in found:
            a = ref.add_attrib(tag, found[tag], (x, y - i * 3.0), dxfattribs={"height": 2.5})
            a.is_invisible = True
    if not opened:
        doc.saveas(dxf_path)
    return found
