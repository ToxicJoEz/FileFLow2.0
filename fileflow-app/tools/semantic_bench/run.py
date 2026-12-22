"""Score semantic search on the labelled library in corpus.py with the real model.

Builds the library (txt, docx, pdf, csv) in a temporary folder, runs every query
through the app's real search (worker process, grouping, thresholds, highlights)
and prints what was found, missed and wrongly returned.

    python tools/semantic_bench/run.py [--show] [--only "query"] [--keep FOLDER]

Needs the semantic component (FILEFLOW_SEMANTIC_PATH or the usual places).
"""
import argparse
import os
import sys
import tempfile
import textwrap
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus import DOCS, HOLDOUT, QUERIES  # noqa: E402


def build(folder):
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in DOCS.items():
        path = folder / name
        if isinstance(content, dict):
            path.write_text('\n'.join([content['header']] + content['rows']) + '\n', encoding='utf-8')
        elif name.endswith('.txt'):
            path.write_text('\n\n'.join(content) + '\n', encoding='utf-8')
        elif name.endswith('.docx'):
            import docx
            document = docx.Document()
            for paragraph in content:
                document.add_paragraph(paragraph)
            document.save(str(path))
        elif name.endswith('.pdf'):
            _pdf(path, content)
    return folder


def _pdf(path, paragraphs):
    """One paragraph block after another, wrapped like a real page."""
    import ctypes
    import pypdfium2 as pdfium
    import pypdfium2.raw as pdfium_c
    document = pdfium.PdfDocument.new()
    page = document.new_page(595, 842)
    y = 72
    for paragraph in paragraphs:
        for line in textwrap.wrap(paragraph, 88):
            obj = pdfium_c.FPDFPageObj_NewTextObj(document, b'Helvetica', ctypes.c_float(11))
            encoded = (line + '\x00').encode('utf-16-le')
            pdfium_c.FPDFText_SetText(obj, ctypes.cast(encoded, ctypes.POINTER(ctypes.c_ushort)))
            pdfium_c.FPDFPageObj_Transform(obj, 1, 0, 0, 1, 60, 842 - y)
            pdfium_c.FPDFPage_InsertObject(page, obj)
            y += 15
        y += 18
    page.gen_content()
    page.close()
    document.save(str(path))
    document.close()


def run(folder, show=False, only=None, limit=20, queries=None):
    from engine import semantic_client
    totals = {'needed': 0, 'found': 0, 'wrong': 0, 'results': 0, 'queries': 0, 'perfect': 0, 'empty_ok': 0, 'empty_total': 0}
    failures = []
    started_all = time.perf_counter()
    for item in queries or QUERIES:
        if only and item['q'] not in only:
            continue
        started = time.perf_counter()
        result = semantic_client.search([str(folder)], [item['q']], None, {'semantic_limit': limit},
                                        lambda *a, **k: None, lambda: False, 'bench')
        seconds = time.perf_counter() - started
        matches = [(Path(f['file']).name, m) for f in result['files'] for m in f.get('matches', [])]
        anchors = item['anchors']
        allowed = item.get('allow', [])
        found = {a for a in anchors if any(a in m['context'] for _, m in matches)}
        wrong = [(n, m) for n, m in matches if not any(a in m['context'] for a in anchors + allowed)]
        need = item.get('min_found', len(anchors))
        ok = len(found) >= need and not wrong
        totals['queries'] += 1
        totals['needed'] += need
        totals['found'] += min(len(found), need) if need else 0
        totals['wrong'] += len(wrong)
        totals['results'] += len(matches)
        totals['perfect'] += ok
        if not anchors:
            totals['empty_total'] += 1
            totals['empty_ok'] += not matches
        if not ok:
            failures.append(item['q'])
        flag = 'OK  ' if ok else 'MISS' if len(found) < need else 'NOISE'
        print(f'{flag} {seconds:5.1f}s "{item["q"]}"  found {len(found)}/{len(anchors)} (need {need})  wrong {len(wrong)}')
        if show or not ok:
            for name, match in matches:
                mark = '+' if (name, match) not in wrong else '-'
                focus = match.get('focus', {}).get('text', '')
                print(f'     {mark} {match["score"]:.3f}/{match["similarity"]:.3f} {name}: {" ".join(match["context"].split())[:90]}')
                if focus and show:
                    print(f'         focus: {focus[:100]}')
            for anchor in anchors:
                if anchor not in found and need:
                    print(f'     missing: {anchor}')
    print(f'\n{totals["perfect"]}/{totals["queries"]} queries perfect; recall {totals["found"]}/{totals["needed"]}; '
          f'{totals["wrong"]} wrong of {totals["results"]} results; empty when nothing fits {totals["empty_ok"]}/{totals["empty_total"]}; '
          f'{time.perf_counter() - started_all:.0f}s')
    return totals, failures


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--show', action='store_true')
    parser.add_argument('--only', nargs='*')
    parser.add_argument('--keep')
    parser.add_argument('--limit', type=int, default=20)
    parser.add_argument('--holdout', action='store_true', help='score the searches written after tuning')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        os.environ.setdefault('LOCALAPPDATA', directory)
        folder = build(Path(args.keep) if args.keep else Path(directory) / 'library')
        from engine import semantic_client
        try:
            run(folder, args.show, args.only, args.limit, HOLDOUT if args.holdout else QUERIES)
        finally:
            semantic_client.stop()


if __name__ == '__main__':
    main()
