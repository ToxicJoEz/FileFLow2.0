"""Convert PDFs to DXF, one file per page.

Usage: python -m redraft_engine.convert <pdf or folder> <out folder>
"""
from __future__ import annotations

import json
import errno
import os
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .images import Picture, page_pictures
from .photo import IMAGE_SUFFIXES, sheet_size_pt, straighten
from .read import Page, read_pdf
from .ocr_text import adopt_outlines, recover_text
from .scan import scan_to_page
from .write import page_transform, write_dxf
from .comments import page_comments
from .output import apply_output, drawing_scale


PLAN_SIDE = 1600
SCAN_LETTERS_PER_UNIT = 1500
LAYER_PROFILE = None   # a layer standard to apply to every drawing written, or None for ReDraft's own layers
SYMBOL_BLOCKS = False  # repeated instrument symbols written as blocks with the tag as attributes
NOTE_PARAGRAPHS = False  # each numbered note written as one paragraph of text
DIMENSION_OBJECTS = False  # dimensions drawn as arrows, lines and a value rebuilt as dimension objects
SMALL_FILES = False    # touching segments joined and coordinates written to the precision that matters, for smaller files


def is_scan(page, pictures):
    """A page that is mostly one picture with little vector content."""
    return (any(p.page_area > 0.5 for p in pictures)
            and sum(1 for t in page.texts if not t.invisible) < 5 and len(page.paths) < 50)


def _opens(pdf: Path) -> bool:
    from pdfminer.pdfdocument import PDFDocument
    from pdfminer.pdfparser import PDFParser
    try:
        with open(pdf, "rb") as f:
            PDFDocument(PDFParser(f))
        return True
    except Exception:
        return False


def _rebuilt(pdf: Path, out: str) -> bool:
    """A damaged PDF (cut short, broken index) saved again by the PDF renderer, which mends what it can."""
    import re

    import pypdfium2 as pdfium
    try:
        doc = pdfium.PdfDocument(str(pdf))
        if len(doc) > 0:
            doc.save(out)
            doc.close()
            if _opens(Path(out)):
                return True
    except Exception:
        pass
    # cut short before its closing index: the catalogue is still inside, so point a new trailer at it
    data = Path(pdf).read_bytes()
    root = re.search(rb"(\d+)\s+(\d+)\s+obj\s*<<(?:(?!endobj).){0,400}?/Type\s*/Catalog", data, re.S)
    if not root:
        return False
    Path(out).write_bytes(data + b"\ntrailer\n<< /Root %s %s R >>\n%%%%EOF\n" % (root.group(1), root.group(2)))
    return _opens(Path(out))


@contextmanager
def readable(pdf: Path):
    """The PDF to read: a temporary copy when web upload headers sit around the real file, or when it is damaged."""
    data = pdf.read_bytes()
    start, end = data.find(b"%PDF"), data.rfind(b"%%EOF")
    end = end + 5 if end >= 0 else len(data)
    trimmed = start > 0 or (start == 0 and bool(data[end:].strip()))
    if start < 0 or (not trimmed and _opens(pdf)):
        yield pdf
        return
    handle, name = tempfile.mkstemp(suffix=".pdf", prefix="redraft_")
    with os.fdopen(handle, "wb") as f:
        f.write(data[start:end] + b"\n" if trimmed else data)
    fixed = name + ".fixed.pdf"
    try:
        if not _opens(Path(name)) and _rebuilt(Path(name), fixed):
            os.replace(fixed, name)
        yield Path(name)
    finally:
        for leftover in (name, fixed):
            if os.path.exists(leftover):
                os.unlink(leftover)


def is_picture(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_SUFFIXES


def picture_frames(path: Path):
    """Each picture in a file: TIFF scans can hold many pages."""
    from PIL import Image, ImageSequence
    with Image.open(path) as im:
        for frame in ImageSequence.Iterator(im):
            copy = frame.copy()
            copy.info.update(im.info)
            yield copy


def page_count(pdf: Path) -> int:
    if is_picture(pdf):
        return sum(1 for _f in picture_frames(pdf))
    import pypdfium2 as pdfium
    with readable(pdf) as source:
        doc = pdfium.PdfDocument(str(source))
        try:
            return len(doc)
        finally:
            doc.close()


def page_plan(pdf: Path):
    """For the time estimate: rough work for each page. A scan costs most where it is full of lettering; a drawn page by its object count."""
    import numpy as np
    if is_picture(pdf):
        works = []
        for frame in picture_frames(pdf):
            gray = np.asarray(frame.convert("L").resize((PLAN_SIDE, max(int(PLAN_SIDE * frame.height / frame.width), 1))))
            works.append(_scan_work(gray))
        return works or [1.0], [True] * max(len(works), 1)
    import pypdfium2 as pdfium
    import pypdfium2.raw as pdfium_c
    with readable(pdf) as source:
        doc = pdfium.PdfDocument(str(source))
        try:
            works, scans = [], []
            for page in doc:
                w, h = page.get_size()
                biggest, objects = 0.0, 0
                for obj in page.get_objects(max_depth=4):
                    objects += 1
                    if obj.type == pdfium_c.FPDF_PAGEOBJ_IMAGE:
                        left, bottom, right, top = obj.get_bounds()
                        share = (right - left) * (top - bottom) / max(w * h, 1.0)
                        biggest = max(biggest, share)
                if biggest > 0.5 and page.get_textpage().count_chars() < 20:
                    gray = np.asarray(page.render(scale=PLAN_SIDE / max(w, h)).to_pil().convert("L"))
                    works.append(_scan_work(gray))
                    scans.append(True)
                else:
                    works.append(0.06 + objects / 60000)
                    scans.append(False)
            return works, scans
        finally:
            doc.close()


def _scan_work(gray):
    """Letter-sized marks on a small copy of the page: reading them is most of the time a scan takes."""
    import cv2
    import numpy as np
    _n, _labels, stats, _c = cv2.connectedComponentsWithStats((gray < 160).astype(np.uint8))
    tall = stats[1:, cv2.CC_STAT_HEIGHT]
    letters = int(((tall >= 3) & (tall <= PLAN_SIDE / 60)).sum())
    return 1.0 + letters / SCAN_LETTERS_PER_UNIT


def _move_into_place(part: Path, out: Path):
    """The finished DXF takes its name, but never replaces a file: one that appeared under that name while
    the page was being made stays as it is, and the page fails with FileExistsError."""
    if os.name == "nt":
        os.rename(part, out)          # Windows refuses when the name is taken
        return
    try:
        os.link(part, out)            # refuses when the name is taken
    except FileExistsError:
        raise
    except OSError:                   # a drive without hard links
        if out.exists():
            raise FileExistsError(errno.EEXIST, "A file with this name already exists", str(out))
        os.replace(part, out)
        return
    os.unlink(part)


def _finish(out, page, colours, scale, scale_factor, stats, comments=None):
    """The user's colour and scale choices, applied to the written page, and the PDF's own comments added."""
    comments = list(comments or []) + list(getattr(page, "markup", []) or [])
    if getattr(page, "markup", None):
        stats["pen_marks"] = len(page.markup)
    factor = 1.0
    if scale == "drawing":
        n = drawing_scale(page.texts)
        factor = float(n) if n else 1.0
        stats["drawing_scale"] = f"1:{n}" if n else "not found"
    elif scale == "factor":
        factor = float(scale_factor or 1.0)
    doc = stats.pop("doc", None)
    apply_output(str(out), colours, factor, comments, page_transform(page)[0], LAYER_PROFILE, doc=doc, note_paragraphs=NOTE_PARAGRAPHS,
                 dimension_objects=DIMENSION_OBJECTS)
    stats["scale_factor"] = factor
    try:
        from .understand import write_title_data
        stats["title_data"] = len(write_title_data(out, doc=doc))
    except Exception:
        stats["title_data"] = 0
    if SYMBOL_BLOCKS:
        from .blocks import blocks_for_file
        try:
            stats["symbol_blocks"] = blocks_for_file(out, doc=doc)
        except Exception:
            stats["symbol_blocks"] = 0
    if doc is not None:
        # how the page maps onto the drawing, so review marks can be written back onto the PDF
        doc.header.custom_vars.append("REDRAFT_PAGE", f"{page.width:.4f} {page.height:.4f} {page.rotation} {factor:.6g}")
        if SMALL_FILES:
            from .shrink import shrink_doc
            try:
                stats["shrink"] = shrink_doc(doc)
            except Exception:
                stats["shrink"] = None
        # written under a temporary name first, so a stopped or failed save never leaves half a drawing
        part = Path(str(out) + ".part")
        try:
            doc.saveas(part)
            _move_into_place(part, out)
        finally:
            if part.exists():
                part.unlink()
    if comments:
        stats["comments"] = len(comments)


def _count(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def outline_picture(path: Path, out_dir: Path, outline=None):
    """A logo, lettering or part to cut: closed outlines at true size, and a short note of what a cutter would trip over."""
    from .outline import trace_outlines
    opts = outline or {}
    t0 = time.perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{path.stem} - outlines.dxf"
    tool = float(opts.get("tool_mm") or 0) or None
    bridge = float(opts.get("bridge_mm") or 0) or None
    report = trace_outlines(path, out, colours=int(opts.get("colours") or 2), width_mm=float(opts.get("width_mm") or 0) or None,
                            tool_mm=tool, bridge_mm=bridge, paper=opts.get("paper") or None,
                            detail=opts.get("detail") or "normal", kerf_mm=float(opts.get("kerf_mm") or 0) or None,
                            keep=opts.get("keep") or "parts")
    lines = [f"{path.name}: outlines {report['size_mm'][0]} x {report['size_mm'][1]} mm", ""]
    if opts.get("kerf_mm"):
        side = "outside the parts" if (opts.get("keep") or "parts") == "parts" else "inside the openings"
        lines[1:1] = [f"Cut paths moved {float(opts['kerf_mm']) / 2:g} mm {side}, half the {float(opts['kerf_mm']):g} mm kerf."]
    if report.get("paper_found") is False and not opts.get("width_mm"):
        lines[2:2] = ["The sheet of paper was not found in the photo, so this size is not true.",
                      "Photograph the whole sheet on a darker surface, or type the width in mm.", ""]
    elif report.get("paper_found"):
        lines[2:2] = [f"Size taken from the {opts.get('paper')} sheet the part lies on.", ""]
    for layer in report["layers"]:
        lines.append(f"{layer['layer']}: {_count(layer['outlines'], 'outline')}, {_count(layer['holes'], 'hole')}")
        if layer.get("bridged"):
            lines.append(f"  {_count(layer['bridged'], 'inner piece')} held by two {bridge:g} mm bridges each")
        if layer["islands"] and not opts.get("paper"):
            lines.append(f"  {_count(layer['islands'], 'inner piece')} {'falls' if layer['islands'] == 1 else 'fall'} out when cut (the centres of O, A, R and the like): add bridges if they must stay"
                         if not bridge else f"  {_count(layer['islands'], 'inner piece')} too small for {bridge:g} mm bridges, so not held")
        if tool:
            lines.append(f"  {_count(layer['too_thin'], 'place')} narrower than the {tool:g} mm tool" if layer["too_thin"] else f"  nothing narrower than the {tool:g} mm tool")
            if layer.get("tight_gaps"):
                lines.append(f"  {_count(layer['tight_gaps'], 'gap or slot')} too tight for the {tool:g} mm tool to get into")
    note = out_dir / f"{path.stem} - cut check.txt"
    note.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [{"page": 1, "dxf": str(out), "outline": report["layers"], "cut_note": str(note), "pictures": 0, "texts": 0,
             "seconds": round(time.perf_counter() - t0, 2)}]


def convert_picture(path: Path, out_dir: Path, on_page=None, stop=None, colours="smart", scale="paper", scale_factor=1.0, name=None,
                    frames=None):
    """A scan or photo saved as a picture file: squared up, then traced like a scanned page. frames limits it to those pictures (1 is the first)."""
    results = []
    for i, frame in enumerate(picture_frames(path), 1):
        if frames and i not in frames:
            continue
        if stop is not None and stop():
            break
        t0 = time.perf_counter()
        pil, was_photo = straighten(frame)
        width, height = sheet_size_pt(pil, was_photo)
        page = Page(width, height, 0)
        bounds = (0.0, 0.0, width, height)
        scan = scan_to_page(pil, bounds, page)
        out = out_dir / output_name(path, i, name)
        stats = write_dxf(page, str(out), [Picture(pil, bounds, 1.0)], keep_open=True)
        _finish(out, page, colours, scale, scale_factor, stats)
        stats.update(scan)
        stats.update({"page": i, "dxf": str(out), "scan_photo": was_photo, "seconds": round(time.perf_counter() - t0, 2)})
        results.append(stats)
        if on_page is not None:
            on_page(i, stats)
    return results


def _stroke_text():
    from . import ocr_text
    return ocr_text.STROKE_TEXT


def _settings():
    """The switches a page conversion reads, so a helper process converts exactly as this one would."""
    from . import scan
    return {"LAYER_PROFILE": LAYER_PROFILE, "SYMBOL_BLOCKS": SYMBOL_BLOCKS, "SMALL_FILES": SMALL_FILES, "NOTE_PARAGRAPHS": NOTE_PARAGRAPHS, "DIMENSION_OBJECTS": DIMENSION_OBJECTS,
            "STROKE_TEXT": _stroke_text(),
            "READ_PEN": scan.READ_PEN, "CAREFUL_READ": scan.CAREFUL_READ}


def _page_job(pdf, out_dir, number, options, settings):
    """One page, in a helper process."""
    from . import scan
    global LAYER_PROFILE, SYMBOL_BLOCKS, SMALL_FILES, NOTE_PARAGRAPHS, DIMENSION_OBJECTS
    LAYER_PROFILE, SYMBOL_BLOCKS = settings["LAYER_PROFILE"], settings["SYMBOL_BLOCKS"]
    SMALL_FILES = settings.get("SMALL_FILES", False)
    NOTE_PARAGRAPHS = settings.get("NOTE_PARAGRAPHS", False)
    DIMENSION_OBJECTS = settings.get("DIMENSION_OBJECTS", False)
    from . import ocr_text
    ocr_text.STROKE_TEXT = settings.get("STROKE_TEXT", True)
    scan.READ_PEN, scan.CAREFUL_READ = settings["READ_PEN"], settings["CAREFUL_READ"]
    got = convert(Path(pdf), Path(out_dir), pages=[number], **options)
    return got[0] if got else None


def worker_count():
    """Helper processes to use: most of the cores, leaving two for the window and the system, at most eight."""
    return max(1, min(8, (os.cpu_count() or 2) - 2))


_pool = {"executor": None, "size": 0}
_pool_lock = threading.Lock()
SCAN_LOCK = threading.Lock()   # scanned pages share one reader on the graphics card, and the PDF library one thread, one at a time


def _executor(size):
    from concurrent.futures import ProcessPoolExecutor
    with _pool_lock:
        if _pool["executor"] is None or _pool["size"] != size:
            if _pool["executor"] is not None:
                _pool["executor"].shutdown(wait=False, cancel_futures=True)
            _pool["executor"] = ProcessPoolExecutor(max_workers=size)
            _pool["size"] = size
        return _pool["executor"]


def shutdown_helpers():
    """Ends the helper processes, so a run from the command line closes cleanly."""
    with _pool_lock:
        if _pool["executor"] is not None:
            _pool["executor"].shutdown(wait=True)
            _pool["executor"], _pool["size"] = None, 0


def _convert_parallel(pdf, out_dir, on_page, stop, workers, options):
    """Drawn pages go to helper processes side by side; scanned pages stay here, one at a time."""
    from concurrent.futures import FIRST_COMPLETED, wait
    # the PDF library underneath is not safe for two threads at once, so pages are counted under the same lock
    with SCAN_LOCK:
        count = page_count(pdf)
        try:
            _works, scans = page_plan(pdf)
        except Exception:
            scans = []
    if len(scans) != count:
        scans = [False] * count
    numbers = list(range(1, count + 1))
    drawn = [n for n in numbers if not (scans and scans[n - 1] and options.get("read_scans", True))]
    scanned = [n for n in numbers if n not in drawn]
    settings = _settings()
    pool = _executor(workers)
    futures = {pool.submit(_page_job, str(pdf), str(out_dir), n, options, settings): n for n in drawn}
    results = []
    done_count = 0

    def finished(stats):
        nonlocal done_count
        if stats:
            results.append(stats)
            done_count += 1
            if on_page is not None:
                on_page(stats["page"], stats)

    for n in scanned:
        if stop is not None and stop():
            break
        with SCAN_LOCK:
            got = convert(pdf, out_dir, pages=[n], **options)
        finished(got[0] if got else None)
    pending = set(futures)
    while pending:
        if stop is not None and stop():
            for f in pending:
                f.cancel()
            break
        ready, pending = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
        for f in ready:
            if f.cancelled():
                continue
            finished(f.result())
    if len(results) != len(numbers) and not (stop is not None and stop()):
        missing = sorted(set(numbers) - {st["page"] for st in results})
        raise RuntimeError(f"Pages {', '.join(map(str, missing))} could not be converted.")
    return sorted(results, key=lambda st: st["page"])


def output_name(source: Path, page: int, name=None) -> str:
    """The DXF file name for one page. name is a pattern with {page} in it (FileFlow picks names that are free);
    without it, ReDraft's own '<file> - <page>.dxf'."""
    return (name.replace("{page}", str(page)) if name else f"{source.stem} - {page}") + ".dxf"


def convert(pdf: Path, out_dir: Path, on_page=None, read_scans=True, stop=None, colours="smart", scale="paper", scale_factor=1.0,
            picture_trace="lines", outline=None, pages=None, workers=1, name=None):
    """One DXF per page. on_page(page_no, stats) after each page; stop() -> True ends early.
    A picture file is traced as drawing lines, or with picture_trace="outlines" as closed outlines for cutting.
    pages limits the work to those page numbers; workers above 1 converts pages side by side in helper processes."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if workers > 1 and not pages and not is_picture(pdf):
        return _convert_parallel(pdf, out_dir, on_page, stop, workers,
                                 {"read_scans": read_scans, "colours": colours, "scale": scale, "scale_factor": scale_factor, "name": name})
    if is_picture(pdf):
        if picture_trace == "outlines":
            results = outline_picture(pdf, out_dir, outline)
            if on_page is not None:
                on_page(1, results[0])
            return results
        return convert_picture(pdf, out_dir, on_page, stop, colours, scale, scale_factor, name, frames=set(pages) if pages else None)
    results = []
    with readable(pdf) as source:
        numbers = iter(sorted(pages)) if pages else None
        for i, page in enumerate(read_pdf(str(source), [n - 1 for n in sorted(pages)] if pages else None), 1):
            if numbers is not None:
                i = next(numbers)
            if stop is not None and stop():
                break
            t0 = time.perf_counter()
            out = out_dir / output_name(pdf, i, name)
            pictures = page_pictures(str(source), i - 1) if page.images else []
            adopted = adopt_outlines(page)
            scan = {"text_sized_from_outlines": adopted} if adopted else {}
            if read_scans and is_scan(page, pictures):
                big = max(pictures, key=lambda p: p.page_area)
                page.texts = [t for t in page.texts if not t.invisible]
                scan.update(scan_to_page(big.pil, big.bounds, page))
            elif read_scans:
                scan.update(recover_text(str(source), i - 1, page))
            stats = write_dxf(page, str(out), pictures, keep_open=True)
            try:
                comments = page_comments(str(source), i - 1)
            except Exception:
                comments = []
            _finish(out, page, colours, scale, scale_factor, stats, comments)
            stats.update(scan)
            stats.update({"page": i, "dxf": str(out), "seconds": round(time.perf_counter() - t0, 2)})
            results.append(stats)
            if on_page is not None:
                on_page(i, stats)
    return results


def main(src: Path, out_dir: Path):
    pdfs = sorted(p for p in src.rglob("*") if p.suffix.lower() == ".pdf" or is_picture(p)) if src.is_dir() else [src]
    report = []
    for pdf in pdfs:
        t0 = time.perf_counter()
        try:
            pages = convert(pdf, out_dir)
            row = {"pdf": pdf.name, "pages": pages}
        except Exception as exc:
            row = {"pdf": pdf.name, "error": str(exc)}
        row["seconds"] = round(time.perf_counter() - t0, 2)
        print(row if "error" in row else f"{pdf.name}: {len(row['pages'])} page(s), {row['seconds']} s", flush=True)
        report.append(row)
    (out_dir / "timings.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    main(Path(sys.argv[1]), Path(sys.argv[2]))
