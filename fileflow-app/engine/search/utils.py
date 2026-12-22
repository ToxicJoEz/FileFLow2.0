import re
import os
import regex
from pathlib import Path
from typing import List, Union

SUPPORTED_EXTENSIONS = {
    ".pdf", ".txt", ".docx", ".doc", ".rtf", ".xlsx", ".xls", ".xlsm", ".xlsb", ".ods",
    ".csv", ".pptx", ".epub", ".eml", ".msg", ".zip",
    ".json", ".xml", ".html", ".htm", ".md", ".css",
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".c", ".cpp", ".cs", ".go", ".rs", ".php", ".rb", ".sh"
}

# Folders that hold tooling, caches or system data rather than the user's documents.
# Skipped by default while walking a selected folder; a folder the user picks
# directly is always searched, even if its own name is on this list.
JUNK_FOLDERS = frozenset({
    'node_modules', '__pycache__', '$recycle.bin', 'recycler', 'system volume information',
    'venv', 'site-packages', 'bower_components', 'jspm_packages', '__macosx',
    'windows.old', '$windows.~bt', '$windows.~ws', '$sysreset', 'msocache',
})


def is_junk_folder(name):
    """Hidden dot folders (.git, .venv, .cache, .idea ...) and the names above."""
    lowered = name.lower()
    return lowered.startswith('.') or lowered in JUNK_FOLDERS


def is_junk_file(name):
    """Office lock files (~$report.docx) are a few bytes of owner name, never content."""
    return name.startswith('~$')


def highlight_match_in_text(text: str, pattern, original_keyword: str = None, ptype: str = "standard") -> str:
    """
    Highlights all occurrences matching the compiled regex pattern.
    If original_keyword is provided and the match differs, it uses [FUZZY_HIGHLIGHT].
    """
    def replacer(m):
        match_str = m.group(0)
        if original_keyword and ptype == "fuzzy" and match_str.lower() != original_keyword.lower():
            return f"[FUZZY_HIGHLIGHT]{match_str}[/FUZZY_HIGHLIGHT]"
        return f"[HIGHLIGHT]{match_str}[/HIGHLIGHT]"
        
    return pattern.sub(replacer, text)

def get_text_files_from_folder(folder_path: Union[str, Path], allowed_exts: List[str] = None) -> List[Path]:
    folder = Path(folder_path)
    if not folder.exists() or not folder.is_dir():
        raise ValueError(f"Invalid folder path: {folder_path}")

    target_exts = set(e.lower() for e in allowed_exts) if allowed_exts else SUPPORTED_EXTENSIONS
    return [f for f in folder.rglob("*") if f.suffix.lower() in target_exts and f.is_file()]

def _folder_problem(error):
    from engine.log_contract import safe_error
    folder = getattr(error, 'filename', None) or ''
    if isinstance(error, PermissionError):
        message = 'This folder could not be opened (access denied), so its files were skipped.'
    elif isinstance(error, FileNotFoundError):
        message = 'This folder no longer exists, so it was skipped.'
    else:
        message = 'This folder could not be read, so its files were skipped.'
    reason = 'access' if isinstance(error, PermissionError) else 'missing' if isinstance(error, FileNotFoundError) else 'unreadable'
    return {'file': str(folder), 'error': message, 'reason': reason, 'folder': True, 'matches': [], 'total_matches': 0,
            '_diagnostic': safe_error(error, 'discovery', 'other')}


def _walk(folder, on_error, skip_junk, metrics):
    for parent, dirs, names in os.walk(folder, onerror=on_error):
        if skip_junk:
            kept = [d for d in dirs if not is_junk_folder(d)]
            if metrics is not None:
                metrics['foldersSkipped'] = metrics.get('foldersSkipped', 0) + len(dirs) - len(kept)
            dirs[:] = kept   # Pruning in place stops os.walk from entering them.
        for name in names:
            if skip_junk and is_junk_file(name):
                continue
            yield Path(parent) / name


def validate_file_selection(paths: List[Union[str, Path]], allowed_exts: List[str] = None, metrics=None, problems=None,
                            skip_junk=True) -> List[Path]:
    """Files to search under the selected paths.

    A folder that cannot be opened (permissions, removed drive) is skipped and,
    when `problems` is a list, reported there instead of ending the search.
    With `skip_junk`, tooling and system folders inside a selected folder are not
    entered (see JUNK_FOLDERS).
    """
    valid_files = set()
    discovered = 0
    target_exts = set(e.lower() for e in allowed_exts) if allowed_exts else SUPPORTED_EXTENSIONS
    for path in dict.fromkeys(paths):
        path_obj = Path(path)
        # os.walk reuses scandir metadata, avoiding an extra stat for every unsupported
        # file just to count it. No second directory traversal is needed for logging.
        def on_error(error):
            if problems is not None:
                problems.append(_folder_problem(error))
        try:
            is_dir = path_obj.is_dir()
        except OSError as error:
            on_error(error)
            continue
        if not is_dir and path_obj.suffix.lower() not in target_exts and not path_obj.exists():
            # A selected folder that is gone (renamed, unplugged drive). A missing
            # document is still passed on, so the reader reports it as FILE_MISSING.
            on_error(FileNotFoundError(2, 'The system cannot find the path specified', str(path_obj)))
            continue
        candidates = _walk(path_obj, on_error, skip_junk, metrics) if is_dir else [path_obj]
        for candidate in candidates:
            discovered += 1
            if candidate.suffix.lower() in target_exts:
                valid_files.add(candidate)
    if metrics is not None:
        metrics['filesDiscovered'] = discovered
        metrics['filesEligible'] = len(valid_files)
        metrics['filesSkipped'] = discovered - len(valid_files)
    # Sorted so results and progress come in the same order on every run.
    return sorted(valid_files)
