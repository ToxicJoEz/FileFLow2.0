"""Instrument symbols drawn again and again become one block, inserted at each place with its tag as attributes,
so a drafter can select, count or swap them like any CAD symbol."""
from __future__ import annotations

import math
from collections import defaultdict

from ezdxf import bbox
from ezdxf.math import Matrix44

LINE_LAYERS = {"LINES", "GEOMETRY"}
REACH = 2.6          # the symbol around a tag lies within this many text heights of the tag's middle
MIN_REPEATS = 2      # a symbol drawn once stays as it is
SHAPE_MM = 0.3       # symbols whose pieces match this closely are the same symbol


def _box(e):
    ext = bbox.extents([e], fast=True)
    return (ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y) if ext.has_data else None


def make_symbol_blocks(doc, instruments, labels):
    """instruments: read_facts' instrument list; labels: check.read_labels for the same sheet.
    Returns how many tags became block inserts."""
    msp = doc.modelspace()
    by_text = defaultdict(list)
    for lab in labels:
        by_text[" ".join(lab.text.split())].append(lab)
    cell = 10.0
    grid = defaultdict(list)
    for e in msp:
        if e.dxftype() in ("TEXT", "MTEXT", "INSERT", "HATCH", "IMAGE") or e.dxf.layer.upper() not in LINE_LAYERS:
            continue
        b = _box(e)
        if b:
            grid[(int((b[0] + b[2]) / 2 // cell), int((b[1] + b[3]) / 2 // cell))].append((e, b))
    taken = set()
    found = []
    for ins in instruments:
        loop = next((lab for lab in by_text.get(f'{ins["loop"]}', []) + by_text.get(ins["tag"].split("-", 1)[1], [])
                     if abs(lab.x - ins["at"][0]) < 1e-6 and abs(lab.y - ins["at"][1]) < 1e-6), None)
        func = None
        if loop is not None:
            cands = [lab for lab in by_text.get(ins["code"], []) if 0.5 * loop.h < lab.y - loop.y < 3.0 * loop.h
                     and abs(lab.x + lab.w / 2 - (loop.x + loop.w / 2)) < 1.5 * loop.h]
            func = min(cands, key=lambda lab: lab.y - loop.y) if cands else None
        if loop is None or func is None or id(loop.entity) in taken or id(func.entity) in taken:
            continue
        cx = (loop.x + loop.w / 2 + func.x + func.w / 2) / 2
        cy = (loop.y + func.y + func.h) / 2
        reach = REACH * loop.h
        pieces = []
        k = int(math.ceil(reach / cell))
        for i in range(int(cx // cell) - k, int(cx // cell) + k + 1):
            for j in range(int(cy // cell) - k, int(cy // cell) + k + 1):
                for e, b in grid.get((i, j), []):
                    if id(e) not in taken and max(abs(b[0] - cx), abs(b[2] - cx), abs(b[1] - cy), abs(b[3] - cy)) <= reach:
                        pieces.append((e, b))
        if not pieces:
            continue
        shape = tuple(sorted((e.dxftype(), round((b[0] - cx) / SHAPE_MM), round((b[1] - cy) / SHAPE_MM),
                              round((b[2] - cx) / SHAPE_MM), round((b[3] - cy) / SHAPE_MM)) for e, b in pieces))
        found.append((shape, (cx, cy), pieces, func, loop))
        taken.update(id(e) for e, _b in pieces)
        taken.update((id(func.entity), id(loop.entity)))
    groups = defaultdict(list)
    for item in found:
        groups[item[0]].append(item)
    made = 0
    for n, (shape, items) in enumerate(sorted(groups.items(), key=lambda kv: -len(kv[1])), 1):
        if len(items) < MIN_REPEATS:
            continue
        _s, (cx, cy), pieces, func, loop = items[0]
        name = f"INSTRUMENT_{n}"
        while name in doc.blocks:
            name += "_"
        blk = doc.blocks.new(name)
        move = Matrix44.translate(-cx, -cy, 0)
        for e, _b in pieces:
            copy = e.copy()
            copy.transform(move)
            copy.dxf.layer = "0"
            blk.add_entity(copy)
        for tag, lab in (("FUNCTION", func), ("LOOP", loop)):
            t = lab.entity
            blk.add_attdef(tag, (t.dxf.insert.x - cx, t.dxf.insert.y - cy), dxfattribs={"height": t.dxf.height})
        for _s, (x, y), pieces, func, loop in items:
            ref = msp.add_blockref(name, (x, y), dxfattribs={"layer": pieces[0][0].dxf.layer})
            for tag, lab in (("FUNCTION", func), ("LOOP", loop)):
                t = lab.entity
                a = ref.add_attrib(tag, t.dxf.text, (t.dxf.insert.x, t.dxf.insert.y))
                for key in ("height", "rotation", "style", "width", "layer", "halign", "valign", "color", "true_color"):
                    if t.dxf.hasattr(key):
                        a.dxf.set(key, t.dxf.get(key))
                if t.dxf.hasattr("align_point"):
                    a.dxf.align_point = t.dxf.align_point
                msp.delete_entity(t)
            for e, _b in pieces:
                msp.delete_entity(e)
            made += 1
    return made


def blocks_for_file(dxf_path, doc=None):
    """Instrument symbols in a written DXF made into blocks in place. Returns how many."""
    import ezdxf
    from .check import read_labels
    from .understand import read_instruments
    opened = doc is not None
    doc = doc if opened else ezdxf.readfile(dxf_path)
    hidden = {lay.dxf.name.upper() for lay in doc.layers if lay.is_off() or lay.is_frozen()}
    labels = [lab for lab in read_labels(doc.modelspace(), hidden) if lab.text and lab.poly is not None]
    made = make_symbol_blocks(doc, read_instruments(labels), labels)
    if made and not opened:
        doc.saveas(dxf_path)
    return made
