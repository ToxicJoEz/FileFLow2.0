"""What on a sheet is joined to what: which line an instrument sits on, and where lines stop short."""
from __future__ import annotations

import heapq
import math
import re
from collections import defaultdict

import numpy as np
from shapely.geometry import LineString, Point
from shapely.strtree import STRtree

from .check import Finding, zone_name

TOUCH_LETTERS = 0.25
RING_MIN_LETTERS = 1.2
RING_MAX_LETTERS = 3.5
RING_COVER = 0.5
VALVE_LETTERS = 2.5
FLANGE_LETTERS = 0.7
STEM_STRAIGHT = 0.97
BYPASS_LETTERS = 70.0
CONTROL_VALVES = {"FV", "LV", "PV", "TV", "AV", "FCV", "LCV", "PCV", "TCV"}
FAIL_ACTION = re.compile(r"\b(FO|FC|FL|FLO|FLC|FAIL\s*(OPEN|CLOSED?|LAST|LOCK)|AO|AC)\b")
MARK_REACH_LETTERS = 14.0
CAP_PER_KIND = 12


class Network:
    """Lines grouped by touching: each one is a run a person could trace with a finger without lifting it."""

    def __init__(self, lines, skip=()):
        self.polys = [np.asarray(pts, float) for i, (_e, pts) in enumerate(lines) if i not in skip and len(pts) >= 2]
        self.geoms = [LineString(p) for p in self.polys]
        self.tree = STRtree(self.geoms)
        self.parent = list(range(len(self.polys)))

    def find(self, i):
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def join_touching(self, reach):
        for i, geom in enumerate(self.geoms):
            for j in self.tree.query(geom.buffer(reach)):
                j = int(j)
                if j > i and self.geoms[j].distance(geom) <= reach:
                    self.parent[self.find(i)] = self.find(j)

    def near(self, x, y, reach):
        p = Point(x, y)
        return [int(j) for j in self.tree.query(p.buffer(reach)) if self.geoms[int(j)].distance(p) <= reach]


def _fit_circle(pts):
    x, y = pts[:, 0], pts[:, 1]
    (a, b, c), *_ = np.linalg.lstsq(np.column_stack([x, y, np.ones_like(x)]), x * x + y * y, rcond=None)
    rx, ry = a / 2, b / 2
    return rx, ry, math.sqrt(max(c + rx * rx + ry * ry, 0.0))


def _ring_at(polys, cx, cy, letter):
    """A bubble round a point: (x, y, radius, indexes of its parts), or None."""
    lo, hi = RING_MIN_LETTERS * letter, RING_MAX_LETTERS * letter
    pieces = []
    for i, pts in polys:
        if len(pts) < 4:
            continue
        d = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy)
        # a piece of a ring keeps much the same distance from the middle; a line or a letter does not
        if d.max() <= hi and d.min() >= 0.4 * lo and np.ptp(d) <= 0.5 * d.mean():
            pieces.append((len(pts), i, pts))
    pieces.sort(key=lambda t: -t[0])
    # the piece with the most points settles the circle, then whatever else lies on it is the rest of the ring
    for _n, _i, first in pieces[:3]:
        rx, ry, r = _fit_circle(first)
        if not lo <= r <= hi or np.abs(np.hypot(first[:, 0] - rx, first[:, 1] - ry) - r).max() > 0.08 * r:
            continue
        kept = [(i, pts) for _n2, i, pts in pieces if np.abs(np.hypot(pts[:, 0] - rx, pts[:, 1] - ry) - r).max() <= 0.12 * r]
        pts = np.vstack([q for _i2, q in kept])
        slots = np.zeros(36, bool)
        slots[((np.arctan2(pts[:, 1] - ry, pts[:, 0] - rx) + math.pi) / (2 * math.pi) * 35.999).astype(int)] = True
        if slots.mean() >= RING_COVER:
            return rx, ry, r, [i for i, _q in kept]
    return None


def read_connections(lines, labels, instruments, letter):
    """Bubbles, the lines they touch, and the networks of the sheet."""
    indexed = [(i, np.asarray(pts, float)) for i, (_e, pts) in enumerate(lines) if len(pts) >= 2]
    box = defaultdict(list)
    cell = RING_MAX_LETTERS * letter * 2
    for i, pts in indexed:
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        if max(hi - lo) <= 2 * RING_MAX_LETTERS * letter:
            box[(int(lo[0] // cell), int(lo[1] // cell))].append((i, pts))
    bubbles = []
    rings = set()
    for inst in instruments:
        x, y = inst["at"]
        cx, cy = int(x // cell), int(y // cell)
        here = [item for ax in (cx - 1, cx, cx + 1) for ay in (cy - 1, cy, cy + 1) for item in box.get((ax, ay), ())]
        # the number is the lower line of the two in a bubble: the middle is just above it
        ring = _ring_at(here, x + inst.get("w", 0) / 2, y + 1.2 * inst.get("h", letter), letter)
        bubbles.append({**inst, "ring": ring})
        if ring:
            rings.update(ring[3])
    net = Network(lines, rings)
    reach = TOUCH_LETTERS * letter
    net.join_touching(reach)
    for b in bubbles:
        b["network"] = None
        if not b["ring"]:
            continue
        rx, ry, r, _parts = b["ring"]
        p = Point(rx, ry)
        ring_area = p.buffer(r + reach).exterior
        touching = [int(j) for j in net.tree.query(ring_area.buffer(reach)) if net.geoms[int(j)].distance(ring_area) <= reach and net.geoms[int(j)].length > 0.5 * letter]
        b["touching"] = len(touching)
        if touching:
            b["network"] = net.find(touching[0])
    return bubbles, net


def valve_bypass(bubble, bubbles, net, letter):
    """Can flow get round this control valve? True, False, or None when the valve can't be made out."""
    x, y, r, _parts = bubble["ring"]
    reach = TOUCH_LETTERS * letter
    ring_line = Point(x, y).buffer(r + reach).exterior
    # the stem leaves the bubble heading straight out from its middle and comes down onto the valve
    stems = []
    for j in net.tree.query(ring_line.buffer(reach)):
        j = int(j)
        ends = net.polys[j][[0, -1]]
        off = np.hypot(ends[:, 0] - x, ends[:, 1] - y)
        near, far = ends[np.argmin(off)], ends[np.argmax(off)]
        run = far - near
        size = float(np.hypot(*run))
        if size > letter and abs(off.min() - r) <= 2 * reach:
            out_way = (near - (x, y)) / max(off.min(), 1e-6)
            if float(np.dot(run / size, out_way)) >= STEM_STRAIGHT:
                stems.append((size, far))
    if not stems:
        return None
    far = max(stems, key=lambda t: t[0])[1]
    body = Point(*far).buffer(VALVE_LETTERS * letter)
    # signal lines don't carry flow: nothing that touches a bubble counts
    gone = set()
    for other in bubbles:
        if not other["ring"]:
            continue
        ox, oy, orad, _p = other["ring"]
        around = Point(ox, oy).buffer(orad + reach).exterior
        gone.update(int(j) for j in net.tree.query(around.buffer(reach)) if net.geoms[int(j)].distance(around) <= reach)
    inside = {int(j) for j in net.tree.query(body) if body.contains(net.geoms[int(j)])}
    gone |= inside
    entering = [int(j) for j in net.tree.query(body) if int(j) not in gone and net.geoms[int(j)].intersects(body)
                and net.geoms[int(j)].length > VALVE_LETTERS * letter]
    if len(entering) < 2:
        return None
    # walk out from the first line without passing through the valve, only so far: a bypass is local, and on most
    # plants any two pipes join up somewhere if you walk far enough. A flange pair is a small gap the flow crosses.
    step = FLANGE_LETTERS * letter
    limit = BYPASS_LETTERS * letter
    walked = {entering[0]: 0.0}
    todo = [(0.0, entering[0])]
    while todo:
        so_far, here = heapq.heappop(todo)
        if so_far > walked.get(here, math.inf):
            continue
        total = so_far + net.geoms[here].length
        if total > limit:
            continue
        for j in net.tree.query(net.geoms[here].buffer(step)):
            j = int(j)
            if j not in gone and total < walked.get(j, math.inf) and net.geoms[j].distance(net.geoms[here]) <= step:
                walked[j] = total
                heapq.heappush(todo, (total, j))
    return any(j in walked for j in entering[1:])


def near_text(x, y, labels, reach):
    return [lab.text for lab in labels if math.hypot(lab.x + lab.w / 2 - x, lab.y + lab.h / 2 - y) <= reach]


def check_valve_marks(bubbles, labels, letter, add):
    """A control valve says beside it what it does when it fails."""
    reach = MARK_REACH_LETTERS * letter
    for b in bubbles:
        if not b["ring"]:
            continue
        x, y = b["ring"][0], b["ring"][1]
        if b["code"] in CONTROL_VALVES and not any(FAIL_ACTION.search(t.upper()) for t in near_text(x, y, labels, reach)):
            add("marks", f"Control valve {b['tag']} shows no fail action", "No FO, FC or FL was found near it. Confirm what it does when it loses air or signal, unless it is self-acting.", x, y)


def check_connections(lines, labels, instruments, area, out):
    if len(instruments) < 3:
        return
    letter = float(np.median([lab.h for lab in labels]))
    bubbles, net = read_connections(lines, labels, instruments, letter)

    def add(kind, title, guide, x, y):
        pad = 6.0
        out.append(Finding(kind, title, guide, (x, y), (x - pad, y - pad, x + pad, y + pad), zone=zone_name(x, y, area)))

    floating = [b for b in bubbles if b["ring"] and not b.get("touching")]
    for b in floating[:CAP_PER_KIND]:
        add("connections", f"Instrument {b['tag']} is not joined to anything",
            "No line reaches this bubble. If it is measured on a pipe or wired to a loop, draw the connection.", b["ring"][0], b["ring"][1])
    for b in bubbles:
        if b["ring"] and b["code"] in CONTROL_VALVES and valve_bypass(b, bubbles, net, letter) is False:
            add("connections", f"Control valve {b['tag']} has no bypass on this sheet",
                "Many specs ask for a bypass with block valves round a control valve. Confirm this one is meant to have none.",
                b["ring"][0], b["ring"][1])
    check_valve_marks(bubbles, labels, letter, add)
