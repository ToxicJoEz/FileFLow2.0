"""Layer standards: ReDraft's layers renamed, coloured and weighted the way a company or client draws."""
from __future__ import annotations

import json
import re
from pathlib import Path

LAYERS = [
    ("LINES", "Drawing lines"), ("HIDDEN_LINES", "Hidden lines"), ("CENTER_LINES", "Centre lines"),
    ("TEXT", "Text"), ("LINE_NUMBERS", "Line numbers"), ("TAGS", "Equipment tags"), ("NOTES", "Notes"), ("DIMENSIONS", "Dimensions"),
    ("FILLS", "Filled areas"), ("BORDER", "Border and frame"), ("TITLE_BLOCK", "Title block lines"),
    ("TITLE_BLOCK_TEXT", "Title block text"), ("TABLES", "Table lines"), ("TABLE_TEXT", "Table text"),
    ("REVISION_CLOUDS", "Revision clouds"), ("PICTURES", "Pictures and logos"), ("PDF_COMMENTS", "Review comments"),
]
KEEP_APP = "REDRAFT_LAYER"
# layers Check drawing reads by name: entities on them remember the name when the layer is renamed
KEEP = {"TITLE_BLOCK", "TITLE_BLOCK_TEXT", "TABLES", "TABLE_TEXT", "BORDER", "REVISION_CLOUDS", "PDF_COMMENTS"}
LINEWEIGHTS = (0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211)
BAD_NAME = re.compile(r'[<>/\\":;?*|=`]')


def _clean(rows):
    out = {}
    for layer, _label in LAYERS:
        r = rows.get(layer) or {}
        name = str(r.get("name") or "").strip()
        if BAD_NAME.search(name):
            raise ValueError(f'A layer name cannot contain < > / \\ " : ; ? * | = or `: "{name}"')
        colour = r.get("colour")
        colour = int(colour) if str(colour or "").strip() not in ("", "0") else None
        if colour is not None and not 1 <= colour <= 255:
            raise ValueError(f"Colour numbers run from 1 to 255 (AutoCAD colour index), not {colour}.")
        weight = r.get("weight_mm")
        weight = float(weight) if str(weight or "").strip() not in ("",) else None
        linetype = str(r.get("linetype") or "").strip().upper()
        if name or colour or weight is not None or linetype:
            out[layer] = {"name": name, "colour": colour, "weight_mm": weight, "linetype": linetype}
    return out


def save_profile(folder: Path, name: str, rows: dict):
    name = name.strip()
    if not name or BAD_NAME.search(name):
        raise ValueError("Give the standard a name without < > / \\ \" : ; ? * | = or `.")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.json"
    path.write_text(json.dumps({"name": name, "layers": _clean(rows)}, indent=1), encoding="utf-8")
    return str(path)


def load_profile(folder: Path, name: str):
    path = folder / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if name and path.exists() else None


def list_profiles(folder: Path):
    return sorted(p.stem for p in folder.glob("*.json")) if folder.exists() else []


def _weight(mm):
    hundredths = int(round(mm * 100))
    return min(LINEWEIGHTS, key=lambda w: abs(w - hundredths))


def apply_profile(doc, profile):
    """Renames and restyles the layers in place; entities on a restyled layer take the layer's colour, weight and line type."""
    if not profile:
        return 0
    msp = doc.modelspace()
    changed = 0
    rules = dict(profile.get("layers", {}))
    # a standard written before text was sorted by meaning puts that text with the rest of the text
    for kind in ("LINE_NUMBERS", "TAGS", "NOTES"):
        if kind not in rules and "TEXT" in rules:
            rules[kind] = rules["TEXT"]
    for old, rule in rules.items():
        if old not in doc.layers:
            continue
        layer = doc.layers.get(old)
        new = rule.get("name") or old
        if new != old and old in KEEP:
            if KEEP_APP not in doc.appids:
                doc.appids.new(KEEP_APP)
            for e in msp.query(f'*[layer=="{old}"]'):
                e.set_xdata(KEEP_APP, [(1000, old)])
        if new != old:
            if new in doc.layers:
                for e in msp.query(f'*[layer=="{old}"]'):
                    e.dxf.layer = new
                doc.layers.remove(old)
                layer = doc.layers.get(new)
            else:
                layer.rename(new)
        on_layer = list(msp.query(f'*[layer=="{new}"]'))
        if rule.get("colour"):
            layer.color = int(rule["colour"])
            for e in on_layer:
                e.dxf.discard("true_color")
                e.dxf.color = 256
        if rule.get("weight_mm") is not None:
            layer.dxf.lineweight = _weight(float(rule["weight_mm"]))
            for e in on_layer:
                e.dxf.lineweight = -1
        if rule.get("linetype"):
            lt = rule["linetype"]
            if lt not in doc.linetypes:
                from ezdxf.tools.standards import setup_linetypes
                setup_linetypes(doc)
            if lt in doc.linetypes:
                layer.dxf.linetype = lt
                for e in on_layer:
                    e.dxf.linetype = "BYLAYER"
        changed += 1
    return changed


def drawn_layer(e):
    """The ReDraft layer an entity was written on, even after a layer standard renamed it."""
    if e.has_xdata(KEEP_APP):
        return e.get_xdata(KEEP_APP)[0].value
    return e.dxf.get("layer", "0")
