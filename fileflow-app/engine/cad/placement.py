"""Compare what the sheet says with what it shows: dimension values and angle labels against the drawing."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from statistics import median

from .check import Finding, zone_name

BRACKET_MM = re.compile(r"\[\s*(\d{2,6}(?:\.\d+)?)\s*\]")
FEET_INCH = re.compile(r"(?:(\d+)\s*'\s*-?\s*)?(\d+)?(?:\s*-?\s*(\d+)/(\d+))?\s*\"")
PLAIN_MM = re.compile(r"^\d{3,6}$")
ANGLE = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*(?:°|DEG\b)", re.I)
NOT_TO_SCALE = re.compile(r"\b(NTS|N\.T\.S|NOT TO SCALE)\b", re.I)
MIN_DISTINCT = 4       # different lengths that must agree before a scale counts as proven
SCALE_BAND = 0.02      # how closely they must agree
TOLERANCE = 0.08       # value against drawn length, after the view's scale
MIN_JUDGED_SPAN = 15.0  # mm on the sheet: smaller features are often drawn oversize on purpose


PURE_DIMENSION = re.compile(r"""^(?:\d+\s*'\s*(?:-\s*)?)?(?:\d+\s*)?(?:-?\s*\d+/\d+\s*)?"?\s*(?:\[\s*\d+(?:\.\d+)?\s*\])?$""")


def dimension_value(text):
    """Value in mm for a label that is only a length, or None."""
    t = text.strip()
    if not PURE_DIMENSION.match(t) or not re.search(r"\d", t):
        return None
    m = BRACKET_MM.search(t)
    if m:
        value = float(m.group(1))
    elif PLAIN_MM.match(t):
        if t.startswith("0"):
            return None
        value = float(t)
    else:
        m = FEET_INCH.search(t)
        if not m or not (m.group(1) or m.group(2)):
            return None
        feet = float(m.group(1) or 0)
        inch = float(m.group(2) or 0)
        frac = float(m.group(3)) / float(m.group(4)) if m.group(3) and float(m.group(4)) else 0.0
        value = (feet * 12 + inch + frac) * 25.4
    return value if value >= 100 else None


def straight_segments(lines):
    """(kind, fixed, lo, hi) for horizontal and vertical pieces."""
    segs = []
    for _e, pts in lines:
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if abs(ay - by) < 0.05 and abs(ax - bx) > 0.5:
                segs.append(("h", (ay + by) / 2, min(ax, bx), max(ax, bx)))
            elif abs(ax - bx) < 0.05 and abs(ay - by) > 0.5:
                segs.append(("v", (ax + bx) / 2, min(ay, by), max(ay, by)))
    return segs


def drawn_length(lab, by_kind):
    span = drawn_span(lab, by_kind)
    return span[3] - span[2] if span else None


def drawn_span(lab, by_kind):
    """The dimension beside a label, between the nearest witness lines either side of the text: (kind, row, start, end)."""
    a = lab.angle % 180
    if a < 1 or a > 179:
        kind, other, across, along0 = "h", "v", lab.y + lab.h / 2, lab.x
    elif abs(a - 90) < 1:
        kind, other, across, along0 = "v", "h", lab.x - lab.h / 2, lab.y
    else:
        return None
    centre = along0 + lab.w / 2
    reach = 2.2 * lab.h
    candidates = sorted((abs(fixed - across), fixed, lo, hi) for fixed, lo, hi in by_kind[kind]
                        if abs(fixed - across) <= reach and lo - 2 * lab.h <= centre <= hi + 2 * lab.h)
    for _d, fixed, lo, hi in candidates[:3]:
        lefts, rights = [], []
        for pos, low, high in by_kind[other]:
            if low - 0.5 <= fixed <= high + 0.5 and high - low >= 1.5 * lab.h:
                # a witness line stops near the dimension line; a centre line runs on through it
                if min(fixed - low, high - fixed) <= 3.0 * lab.h:
                    (lefts if pos < centre else rights).append(pos)
        if lefts and rights:
            left, right = max(lefts), min(rights)
            # the dimension line itself must reach both witness lines
            if lo <= left + 2 * lab.h + lab.w and hi >= right - 2 * lab.h - lab.w and right - left > 1.0:
                return kind, fixed, left, right
    return None


DECIMAL_INCH = re.compile(r"(\d+\.\d+)\s*\"")


def imperial_mm(text):
    """Feet, inches and fractions in mm. Only for text that is nothing but that."""
    t = text.strip()
    m = DECIMAL_INCH.fullmatch(t)
    if m:
        return float(m.group(1)) * 25.4
    m = re.fullmatch(r"""(?:(\d+)\s*'\s*-?\s*)?(?:(\d+)(?:\s+|-)?)?(?:(\d+)/(\d+))?\s*"?""", t)
    if not m or not (m.group(1) or m.group(2) or m.group(3)):
        return None
    feet, inch = float(m.group(1) or 0), float(m.group(2) or 0)
    frac = float(m.group(3)) / float(m.group(4)) if m.group(3) and float(m.group(4)) else 0.0
    return (feet * 12 + inch + frac) * 25.4


def units_differ(imperial, metric):
    return metric > 0 and abs(imperial - metric) > max(0.015 * metric, 1.5)


def units_disagree(text):
    """Both units on one label: returns (feet-inch in mm, bracket mm) when they differ."""
    t = text.strip()
    m = BRACKET_MM.search(t)
    if not m or t[m.end():].strip():
        return None
    imperial = imperial_mm(t[:m.start()])
    if imperial is None:
        return None
    metric = float(m.group(1))
    return (imperial, metric) if units_differ(imperial, metric) else None


def stacked_units_disagree(labels, area, res):
    """Feet-inch directly above or below a bracketed metric value: the same length written twice."""
    usable = [lab for lab in labels if lab.poly is not None and lab.layer not in ("TABLE_TEXT", "TITLE_BLOCK_TEXT", "BORDER")]
    metric = [lab for lab in usable if re.fullmatch(r"\[\s*[\d.]+\s*\]", lab.text.strip()) and BRACKET_MM.search(lab.text)
              and float(BRACKET_MM.search(lab.text).group(1)) >= 100]
    imperial = [lab for lab in usable if "[" not in lab.text and re.search(r"['\"]", lab.text) and imperial_mm(lab.text)]
    found = 0
    for mlab in metric:
        cx = mlab.poly.centroid.x
        cy = mlab.poly.centroid.y
        partners = [i for i in imperial if abs(i.poly.centroid.x - cx) < 0.35 * max(i.w, mlab.w) + 0.5
                    and abs(i.poly.centroid.y - cy) < 2.6 * max(i.h, mlab.h) and abs(i.angle - mlab.angle) < 1]
        if not partners:
            continue
        other = min(partners, key=lambda i: abs(i.poly.centroid.y - cy))
        value = float(BRACKET_MM.search(mlab.text).group(1))
        lengths = [imperial_mm(i.text) for i in partners]
        lengths = [v for v in lengths if v is not None]
        # rows of dimensions stack tightly: it is only wrong if no neighbour says the same length
        mm = imperial_mm(other.text)
        if mm is not None and lengths and all(units_differ(v, value) for v in lengths):
            res.findings.append(Finding(
                "placement", f'"{other.text[:20]}" and "{mlab.text[:14]}" are different lengths',
                f"The feet and inches come to {mm:,.0f} mm, the bracket says {value:,.0f} mm. One of them is wrong.",
                (mlab.x, mlab.y), mlab.poly.bounds, zone=zone_name(mlab.x, mlab.y, area)))
            found += 1
    return found


def proven_scales(samples):
    """Scales that several different lengths agree on. A sheet with none is not drawn to scale."""
    ordered = sorted(samples, key=lambda s: s[3])
    groups, cur = [], []
    for s in ordered:
        if cur and s[3] > cur[0][3] * (1 + SCALE_BAND):
            groups.append(cur)
            cur = []
        cur.append(s)
    if cur:
        groups.append(cur)
    out = []
    for g in groups:
        if len({round(s[1]) for s in g}) >= MIN_DISTINCT:
            out.append((median(s[3] for s in g), g))
    return out


def find_dimension_errors(labels, lines, area, res, schematic=False):
    found = 0
    for lab in labels:
        if lab.poly is None or not lab.text or lab.layer in ("TITLE_BLOCK_TEXT", "BORDER"):
            continue
        bad = units_disagree(lab.text)
        if bad:
            res.findings.append(Finding(
                "placement", f'"{lab.text[:30]}": the two units disagree',
                f"{bad[0]:,.0f} mm from the feet and inches, {bad[1]:,.0f} mm in the brackets. One of them is wrong.",
                (lab.x, lab.y), lab.poly.bounds, zone=zone_name(lab.x, lab.y, area)))
            found += 1
    found += stacked_units_disagree(labels, area, res)
    if schematic or any(NOT_TO_SCALE.search(lab.text) for lab in labels if lab.poly is not None):
        return found
    segs = straight_segments(lines)
    by_kind = {"h": [(f, a, b) for k, f, a, b in segs if k == "h"], "v": [(f, a, b) for k, f, a, b in segs if k == "v"]}
    samples = []
    for lab in labels:
        if lab.poly is None or not lab.text or lab.layer in ("TITLE_BLOCK_TEXT", "TABLE_TEXT", "BORDER"):
            continue
        value = dimension_value(lab.text)
        if not value:
            continue
        drawn = drawn_length(lab, by_kind)
        if drawn and drawn > 2.0:
            samples.append((lab, value, drawn, value / drawn))
    scales = proven_scales(samples)
    agreeing = sum(len(g) for _s, g in scales)
    if not scales or agreeing < 0.3 * len(samples):
        return found

    w = area[2] - area[0]
    for lab, value, drawn, ratio in samples:
        if any(abs(ratio - scale) <= max(TOLERANCE * scale, 2.0 * scale / drawn) for scale, _g in scales):
            continue
        if drawn < MIN_JUDGED_SPAN:
            continue
        # only judge it inside a view whose scale is proven: at least 3 lengths nearby agree on one
        local = [(scale, sum(1 for s in g if s[0] is not lab and math.hypot(s[0].x - lab.x, s[0].y - lab.y) < 0.15 * w))
                 for scale, g in scales]
        scale, near = max(local, key=lambda t: t[1])
        if near < 3:
            continue
        res.findings.append(Finding(
            "placement", f'Dimension "{lab.text[:30]}" does not match the drawing',
            f"This view is drawn at about 1:{scale:.0f}, which makes this length about {drawn * scale:,.0f} mm, but it says "
            f"{value:,.0f} mm. Either the value or the drawn position is wrong, unless it is marked not to scale.",
            (lab.x, lab.y), lab.poly.bounds, zone=zone_name(lab.x, lab.y, area)))
        found += 1
    return found


CHAIN_LINE_UP = 0.8    # mm on the sheet: how closely the ends of a chain meet each other and the total
CHAIN_ROUNDING = 0.002  # share of the total allowed for rounding
CHAIN_MIN_ROUNDING = 3.0  # mm


def dimension_chains(labels, lines):
    """Rows of dimensions, end to end, that span exactly what one other dimension spans: (total, parts)."""
    segs = straight_segments(lines)
    by_kind = {"h": [(f, a, b) for k, f, a, b in segs if k == "h"], "v": [(f, a, b) for k, f, a, b in segs if k == "v"]}
    spans = {}
    for lab in labels:
        if lab.poly is None or not lab.text or lab.layer in ("TITLE_BLOCK_TEXT", "TABLE_TEXT", "BORDER"):
            continue
        value = dimension_value(lab.text)
        span = drawn_span(lab, by_kind) if value else None
        if span:
            # feet-inch and metric on the same dimension count once
            spans.setdefault((span[0], round(span[1], 0), round(span[2], 0), round(span[3], 0)), (lab, value, span))
    rows = defaultdict(list)
    for item in spans.values():
        rows[(item[2][0], round(item[2][1], 0))].append(item)
    chains = []
    for (kind, row), items in rows.items():
        items.sort(key=lambda t: t[2][2])
        for i, first in enumerate(items):
            parts = [first]
            for nxt in items[i + 1:]:
                if abs(nxt[2][2] - parts[-1][2][3]) > CHAIN_LINE_UP:
                    break
                parts.append(nxt)
                if len(parts) < 2:
                    continue
                for total in spans.values():
                    t = total[2]
                    if t[0] == kind and abs(t[1] - row) > 1.0 and abs(t[2] - first[2][2]) <= CHAIN_LINE_UP and abs(t[3] - nxt[2][3]) <= CHAIN_LINE_UP:
                        chains.append((total, list(parts)))
    return chains


def find_chain_errors(labels, lines, area, res):
    """Dimensions end to end must add up to the overall dimension across them."""
    found = 0
    for total, parts in dimension_chains(labels, lines):
        added = sum(p[1] for p in parts)
        if abs(added - total[1]) <= max(CHAIN_MIN_ROUNDING, CHAIN_ROUNDING * total[1]):
            continue
        lab = total[0]
        boxes = [lab.poly.bounds] + [p[0].poly.bounds for p in parts]
        box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
        listed = " + ".join(f"{p[1]:,.0f}" for p in parts)
        res.findings.append(Finding(
            "placement", f'Dimensions do not add up to "{lab.text[:30]}"',
            f"{listed} comes to {added:,.0f} mm, but the overall dimension says {total[1]:,.0f} mm. One of them is wrong.",
            (lab.x, lab.y), box, zone=zone_name(lab.x, lab.y, area)))
        found += 1
    return found


PURE_ANGLE = re.compile(r"^(\d{1,3}(?:\.\d+)?)\s*(?:\u00b0|DEG)$", re.I)
ARC_WRONG = 3.0        # degrees: label and drawing disagree
MIN_ANGLE = 3.0        # below this it is a slope or a tolerance, not a placement


def merged_arcs(lines):
    """Arcs sharing a centre and radius, joined across small breaks (the break for the text)."""
    groups = defaultdict(list)
    for e, _pts in lines:
        if e.dxftype() != "ARC":
            continue
        c = e.dxf.center
        groups[(round(c.x, 0), round(c.y, 0), round(e.dxf.radius, 0))].append(e)
    out = []
    for (_x, _y, _r), arcs in groups.items():
        spans = sorted((a.dxf.start_angle % 360, (a.dxf.end_angle - a.dxf.start_angle) % 360) for a in arcs)
        first = arcs[0]
        runs = []
        for start, sweep in spans:
            if runs and (start - (runs[-1][0] + runs[-1][1])) % 360 < 12:
                runs[-1][1] = (start + sweep - runs[-1][0]) % 360
            else:
                runs.append([start, sweep])
        for start, sweep in runs:
            out.append((first.dxf.center.x, first.dxf.center.y, first.dxf.radius, start, sweep))
    return out


def radial_bearings(lines, x, y, r):
    """Bearings of straight lines that point at the centre and reach this radius: the arc's witness lines."""
    out = []
    for _e, pts in lines:
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            da, db = math.hypot(ax - x, ay - y), math.hypot(bx - x, by - y)
            length = math.hypot(bx - ax, by - ay)
            if length < 1.0 or min(da, db) > r + 1.5 or max(da, db) < r - 1.5:
                continue
            off = abs((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / length
            if off > 0.6 + 0.004 * r:
                continue
            far = (ax, ay) if da > db else (bx, by)
            out.append(math.degrees(math.atan2(far[1] - y, far[0] - x)) % 360)
    return sorted(set(round(b, 1) for b in out))


def find_angle_errors(labels, lines, area, res):
    """An angle label sits on an arc dimension: the sector it spans should equal the number."""
    arcs = merged_arcs(lines)
    if not arcs:
        return 0
    cache = {}
    found = 0
    for lab in labels:
        if lab.poly is None or lab.layer in ("TITLE_BLOCK_TEXT", "TABLE_TEXT", "BORDER"):
            continue
        m = PURE_ANGLE.match(lab.text.strip())
        if not m:
            continue
        value = float(m.group(1))
        if value < MIN_ANGLE or value >= 180:
            continue
        cx, cy = lab.poly.centroid.x, lab.poly.centroid.y
        sectors = []
        seen = []
        on_arc = False
        for x, y, r, start, sweep in arcs:
            d = math.hypot(cx - x, cy - y)
            if d < 3 * lab.h or abs(d - r) > 0.5 * d:
                continue
            bearing = math.degrees(math.atan2(cy - y, cx - x)) % 360
            if not ((bearing - start) % 360 <= sweep + 3.0 or (start - bearing) % 360 <= 3.0):
                continue
            seen.append(sweep)
            key = (round(x, 1), round(y, 1), round(r, 1))
            if key not in cache:
                cache[key] = radial_bearings(lines, x, y, r)
            # a centre line can run through the label itself: it is not one of the sector's sides
            walls = [w for w in cache[key] if min((w - bearing) % 360, (bearing - w) % 360) > 3.0]
            if len(walls) >= 2:
                span = min((w - bearing) % 360 for w in walls) + min((bearing - w) % 360 for w in walls)
                seen.append(span)
                if abs(d - r) <= 1.2 * lab.h:
                    sectors.append(span)
                    on_arc = True
        if not on_arc or any(abs(v - value) <= ARC_WRONG for v in seen):
            continue
        best = min(sectors, key=lambda v: abs(v - value))
        res.findings.append(Finding(
            "placement", f'Angle "{lab.text.strip()}" could not be confirmed',
            f"The nearest lines either side of it are about {best:.0f} degrees apart. "
            "Check the angle and where the item is placed.",
            (lab.x, lab.y), lab.poly.bounds, zone=zone_name(lab.x, lab.y, area)))
        found += 1
    return found
