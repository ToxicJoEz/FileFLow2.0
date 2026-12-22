"""What PDF editing did, in two shapes that never mix.

- `diagnostics` (config + metrics + errors): closed vocabulary only (names from log_contract
  and numbers). This is what may go to the admin logs in the cloud.
- `history`: the details the user would want to look back on (file names, paths, the words
  they typed, what was found). It only ever goes into the encrypted local history.

Nothing here reads files or touches the network; it only describes what the editor or the
bulk runner already did.
"""
import os
from pathlib import Path

from .log_contract import EDIT_TYPES, RULE_TYPES, STEP_TYPES

MAX_TEXTS = 12          # typed/changed texts kept per single save (local history only)
MAX_TEXT = 200
MAX_BULK_FILES = 300    # files listed per bulk run (local history only)

ITEM_TYPES = {'text': 'addText', 'image': 'addImage', 'rect': 'addShape', 'ellipse': 'addShape',
              'whiteout': 'whiteout', 'highlight': 'highlight', 'underline': 'underline', 'strike': 'strike'}


def _count(value):
    try:
        return max(0, min(1_000_000_000, int(value)))
    except (TypeError, ValueError):
        return 0


def _short(text, limit=MAX_TEXT):
    text = ' '.join(str(text or '').split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


def _span_text(spans):
    if not isinstance(spans, list):
        return ''
    return ''.join(str(span.get('text') or '') for span in spans if isinstance(span, dict))


# ------------------------------------------------------------------ single file (PDF Editor)

def describe_single(edits, original_pages):
    """Counts of every kind of change in one PDF Editor save, plus the texts typed."""
    edits = edits if isinstance(edits, dict) else {}
    counts = {}

    def add(kind, n=1):
        if kind in EDIT_TYPES and n:
            counts[kind] = counts.get(kind, 0) + n

    texts = []
    for item in edits.get('items') or []:
        if not isinstance(item, dict):
            continue
        add(ITEM_TYPES.get(item.get('type')))
        if item.get('type') == 'text' and str(item.get('text') or '').strip() and len(texts) < MAX_TEXTS:
            texts.append({'kind': 'added', 'text': _short(item.get('text'))})

    changed_pages = set()
    for key, page_edits in (edits.get('existing') or {}).items():
        for edit in page_edits or []:
            if not isinstance(edit, dict) or not edit.get('id'):
                continue
            changed_pages.add(str(key))
            if edit.get('delete'):
                add('deleteItem')
                continue
            if edit.get('spans') is not None:
                add('editText')
                text = _span_text(edit.get('spans'))
                if text.strip() and len(texts) < MAX_TEXTS:
                    texts.append({'kind': 'edited', 'text': _short(text), 'page': _page_number(key)})
            if edit.get('dx') or edit.get('dy'):
                add('moveItem')
            if edit.get('box') is not None or edit.get('width') is not None:
                add('resizeItem')
            if any(edit.get(name) is not None for name in ('fill', 'stroke', 'strokeWidth', 'align', 'lineHeight')):
                add('restyleItem')

    plan = [entry for entry in edits.get('pages') or [] if isinstance(entry, dict)]
    keys = [str(entry.get('key')) for entry in plan]
    originals = [key for key in keys if not key.startswith('blank-')]
    rotated = sum(1 for entry in plan if _count(entry.get('rotate')) % 360)
    added_pages = len(keys) - len(originals)
    deleted_pages = max(0, _count(original_pages) - len(set(originals)))
    reordered = originals != sorted(originals, key=lambda key: int(key) if key.isdigit() else 0)
    add('rotatePages', rotated)
    add('addPages', added_pages)
    add('deletePages', deleted_pages)
    add('reorderPages', 1 if reordered else 0)
    item_pages = {str(item.get('page')) for item in edits.get('items') or [] if isinstance(item, dict)}
    return {'counts': counts, 'texts': texts, 'pagesIn': _count(original_pages), 'pagesOut': len(keys),
            'pagesChanged': len((changed_pages | item_pages) & set(keys)),
            'pages': {'rotated': rotated, 'added': added_pages, 'deleted': deleted_pages, 'reordered': reordered}}


def _page_number(key):
    try:
        return int(key) + 1
    except (TypeError, ValueError):
        return None


def single_diagnostics(summary, result=None):
    counts = summary['counts']
    result = result if isinstance(result, dict) else {}
    added = sum(n for kind, n in counts.items() if kind in ('addText', 'addImage', 'addShape', 'whiteout', 'highlight', 'underline', 'strike'))
    changed = sum(n for kind, n in counts.items() if kind in ('editText', 'moveItem', 'resizeItem', 'restyleItem', 'deleteItem'))
    metrics = {'filesProcessed': 1, 'filesFailed': 0 if result.get('status') == 'success' else 1,
               'filesWritten': 1 if result.get('status') == 'success' else 0,
               'filesChanged': 1 if result.get('status') == 'success' else 0,
               'pagesIn': summary['pagesIn'], 'pagesOut': _count(result.get('pages')) or summary['pagesOut'],
               'pagesChanged': summary['pagesChanged'], 'itemsAdded': added, 'itemsChanged': changed}
    config = {'editTypes': sorted(counts)}
    return config, metrics


# ------------------------------------------------------------------ Bulk Edit

def _rule_type(rule):
    if not isinstance(rule, dict) or rule.get('off'):
        return None
    if rule.get('findOnly'):
        return 'find'
    act = rule.get('act') if isinstance(rule.get('act'), dict) else {}
    if act.get('delete'):
        return 'delete'
    if act.get('replaceOn') and str(act.get('replace') or ''):
        return 'replace'
    move = act.get('move') if isinstance(act.get('move'), dict) else {}
    if move.get('dx') or move.get('dy'):
        return 'move'
    return 'format'


def recipe_parts(recipe):
    """(rules, steps) of the recipe the screen sent, skipping switched-off ones."""
    recipe = recipe if isinstance(recipe, dict) else {}
    rules = [rule for rule in recipe.get('rules') or [] if isinstance(rule, dict) and not rule.get('off')]
    steps = [step for step in recipe.get('actions') or [] if isinstance(step, dict) and not step.get('off')]
    return rules, steps


def bulk_config(recipe, kind, output=None):
    rules, steps = recipe_parts(recipe)
    rule_types = sorted({t for t in map(_rule_type, rules) if t in RULE_TYPES})
    step_types = sorted({step.get('kind') for step in steps if step.get('kind') in STEP_TYPES})
    overlap = (recipe or {}).get('overlap') if isinstance(recipe, dict) else None
    config = {'bulkRun': 'run' if kind == 'run' else 'scan', 'ruleTypes': rule_types, 'stepTypes': step_types,
              'ruleCount': len(rules), 'stepCount': len(steps),
              'overlap': overlap if overlap in ('skip', 'fit', 'keep') else 'skip',
              'usedPattern': any(((rule.get('find') or {}).get('textMode') == 'regex') for rule in rules if isinstance(rule.get('find'), dict))}
    if kind == 'run' and isinstance(output, dict):
        config['keepFolders'] = output.get('keepFolders', True) is not False
        config['skipUnchanged'] = bool(output.get('skipUnchanged'))
    return config


# Bulk results carry readable messages; only a code (never the message) goes to the cloud.
def bulk_error_code(message):
    text = str(message or '').lower()
    if 'not found' in text or 'moved or deleted' in text:
        return 'FILE_MISSING', 'edit', 'FileNotFoundError'
    if 'permission' in text:
        return 'PERMISSION_DENIED', 'edit', 'PermissionError'
    if 'password' in text or 'locked' in text or 'encrypted' in text:
        return 'DOCUMENT_ENCRYPTED', 'edit', 'OtherError'
    if 'damaged' in text or 'not a pdf' in text or 'corrupt' in text or 'could not be opened' in text:
        return 'DOCUMENT_CORRUPT', 'edit', 'OtherError'
    if 'font' in text:
        return 'FONT_MISSING', 'edit', 'OtherError'
    if 'memoryerror' in text or 'memory' in text:
        return 'MEMORY_EXHAUSTED', 'edit', 'MemoryError'
    if 'save' in text or 'write' in text:
        return 'SAVE_FAILURE', 'save', 'OtherError'
    return 'EDIT_FAILURE', 'edit', 'OtherError'


def bulk_diagnostics(snapshot, kind):
    """Status, metrics, per-format line and grouped error codes of a finished bulk job."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    results = [r for r in snapshot.get('results') or [] if isinstance(r, dict)]
    stopped = [r for r in results if r.get('status') == 'failed' and r.get('error') == 'stopped']
    failed = [r for r in results if r.get('status') == 'failed' and r.get('error') != 'stopped']
    ok = [r for r in results if r.get('status') != 'failed']
    changed = [r for r in ok if r.get('changed')]
    metrics = {
        'filesDiscovered': _count(snapshot.get('total')), 'filesProcessed': len(results) - len(stopped),
        'filesFailed': len(failed), 'filesPending': max(0, _count(snapshot.get('total')) - len(results) + len(stopped)),
        'filesMatched': sum(1 for r in ok if _count(r.get('matches'))), 'filesChanged': len(changed),
        'filesSkipped': len(ok) - len(changed), 'filesWritten': sum(1 for r in ok if r.get('output')),
        'pagesIn': sum(_count(r.get('pages')) for r in ok), 'pagesChanged': sum(_count(r.get('pagesChanged')) for r in ok),
        'matches': sum(_count(r.get('matches')) for r in ok), 'itemsChanged': sum(_count(r.get('blocks')) for r in ok),
        'overlaps': sum(_count(r.get('overlaps')) for r in ok), 'itemsFitted': sum(_count(r.get('fitted')) for r in ok),
        'itemsSkipped': sum(_count(r.get('skipped')) for r in ok),
        'processingMs': sum(_count(r.get('ms')) for r in results),
    }
    groups = {}
    for result in failed:
        code, stage, exception = bulk_error_code(result.get('error'))
        entry = groups.setdefault(code, {'code': code, 'stage': stage, 'format': 'pdf', 'exception': exception, 'count': 0})
        entry['count'] += 1
    state = snapshot.get('state')
    if state == 'cancelled':
        status = 'cancelled'
    elif state == 'failed' or (results and len(failed) == len(results)):
        status = 'failed'
    elif failed:
        status = 'partial_failure'
    else:
        status = 'success'
    errors = list(groups.values())
    if state == 'failed' and not errors:
        errors = [{'code': 'EDIT_FAILURE', 'stage': 'edit', 'format': 'pdf', 'exception': 'OtherError', 'count': 1}]
    formats = [{'format': 'pdf', 'processed': metrics['filesProcessed'], 'failed': len(failed),
                'matched': metrics['filesChanged'], 'passages': 0, 'processingMs': metrics['processingMs']}]
    return status, {'metrics': metrics, 'formats': formats}, errors


def bulk_history(recipe, snapshot, kind, output=None):
    """Everything the user may want to see again about a bulk run or check (local only)."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    rules, steps = recipe_parts(recipe)
    files = []
    for result in (snapshot.get('results') or [])[:MAX_BULK_FILES]:
        if not isinstance(result, dict):
            continue
        entry = {'path': str(result.get('path') or '')[:2000], 'status': 'failed' if result.get('status') == 'failed' else 'ok',
                 'changed': bool(result.get('changed')), 'matches': _count(result.get('matches')),
                 'pages': _count(result.get('pages')), 'pagesChanged': _count(result.get('pagesChanged'))}
        if result.get('output'):
            entry['output'] = str(result['output'])[:2000]
        if result.get('error'):
            entry['error'] = _short(result['error'], 160)
        for key in ('overlaps', 'skipped', 'fitted'):
            if _count(result.get(key)):
                entry[key] = _count(result.get(key))
        files.append(entry)
    totals = snapshot.get('totals') if isinstance(snapshot.get('totals'), dict) else {}
    folder = (output or {}).get('folder') if isinstance(output, dict) else None
    return {
        'mode': 'run' if kind == 'run' else 'scan', 'state': snapshot.get('state') or 'done',
        'fileCount': _count(snapshot.get('total')), 'files': files,
        'totals': {key: _count(value) for key, value in totals.items()},
        'rules': [_rule_summary(rule) for rule in rules][:40],
        'steps': [_step_summary(step) for step in steps][:40],
        'output': {'folder': str(folder)[:2000], 'pattern': str((output or {}).get('pattern') or '')[:200]} if folder else None,
        'elapsed': snapshot.get('elapsed'),
    }


def _rule_summary(rule):
    find = rule.get('find') if isinstance(rule.get('find'), dict) else {}
    act = rule.get('act') if isinstance(rule.get('act'), dict) else {}
    out = {'type': _rule_type(rule) or 'format', 'label': _short(rule.get('label'), 80),
           'find': _short(find.get('text'), 300), 'textMode': find.get('textMode') or 'contains'}
    for key in ('font', 'color', 'pages', 'area'):
        if find.get(key) and find.get(key) != 'any':
            out['find_' + key] = _short(find.get(key), 80)
    size = find.get('size')
    if isinstance(size, dict) and size.get('op') and size.get('value') not in (None, ''):
        out['find_size'] = size
    if act.get('replaceOn') and str(act.get('replace') or ''):
        out['replace'] = _short(act.get('replace'), 300)
    for key in ('color', 'font', 'bold', 'italic'):
        if act.get(key) not in (None, '', 'keep'):
            out['to_' + key] = act.get(key) if isinstance(act.get(key), bool) else _short(act.get(key), 60)
    size = act.get('size')
    if isinstance(size, dict) and size.get('mode') and size.get('value') not in (None, ''):
        out['to_size'] = size
    move = act.get('move')
    if isinstance(move, dict) and (move.get('dx') or move.get('dy')):
        out['move'] = {'dx': move.get('dx') or 0, 'dy': move.get('dy') or 0}
    return out


def _step_summary(step):
    out = {'kind': step.get('kind') if step.get('kind') in STEP_TYPES else 'other'}
    for key in ('text', 'position', 'pages', 'angle', 'mode', 'layer'):
        value = step.get(key)
        if value not in (None, ''):
            out[key] = _short(value, 200) if isinstance(value, str) else value
    return out


def file_name(path):
    try:
        return Path(str(path)).name
    except (TypeError, ValueError):
        return ''


def same_file(a, b):
    try:
        return os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))
    except (TypeError, ValueError):
        return False
