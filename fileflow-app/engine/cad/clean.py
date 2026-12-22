"""Merge repeated strokes and chain pieces that meet end to end."""
from __future__ import annotations

from collections import defaultdict

SNAP = 0.005  # mm: points this close are the same point


def key_point(p):
    return (round(p[0] / SNAP), round(p[1] / SNAP))


def stroke_key(item):
    pts, closed, rgb, width, dash = item
    k = tuple(key_point(p) for p in pts)
    rk = tuple(reversed(k))
    return (min(k, rk), closed, rgb, round(width, 2), dash)


def dedupe(items):
    """items: (points, closed, rgb, width, dash). Returns (unique items, repeats merged)."""
    seen, out = set(), []
    for it in items:
        k = stroke_key(it)
        if k in seen:
            continue
        seen.add(k)
        out.append(it)
    return out, len(items) - len(out)


def chain(items):
    """Join open polylines per style group; only joints with exactly two ends."""
    groups = defaultdict(list)
    for it in items:
        groups[(it[2], round(it[3], 2), it[4])].append(it)
    out, joined = [], 0
    for (rgb, width, dash), group in groups.items():
        closed_items = [it for it in group if it[1]]
        open_items = [list(it[0]) for it in group if not it[1]]
        out.extend(closed_items)
        ends = defaultdict(list)
        for i, pts in enumerate(open_items):
            ends[key_point(pts[0])].append(i)
            ends[key_point(pts[-1])].append(i)
        used = [False] * len(open_items)
        for i in range(len(open_items)):
            if used[i]:
                continue
            used[i] = True
            line = list(open_items[i])
            for forward in (True, False):
                while True:
                    tip = key_point(line[-1] if forward else line[0])
                    nxt = [j for j in ends[tip] if not used[j]]
                    if len(ends[tip]) != 2 or len(nxt) != 1:
                        break
                    j = nxt[0]
                    seg = open_items[j]
                    if key_point(seg[0]) != tip:
                        seg = seg[::-1]
                    used[j] = True
                    joined += 1
                    if forward:
                        line.extend(seg[1:])
                    else:
                        line[:0] = seg[::-1][:-1]
            closed = len(line) > 2 and key_point(line[0]) == key_point(line[-1])
            out.append((line[:-1] if closed else line, closed, rgb, width, dash))
    return out, joined
