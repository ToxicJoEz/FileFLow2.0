import csv
import zipfile
import os
from pathlib import Path
from typing import Iterator, Tuple, Union, List
from . import pdf_text  # pypdfium2 (PDFium) for PDFs
import docx
from .encoding import detect_file, is_utf8
from . import legacy_formats
from .legacy_formats import PASSWORD_MESSAGE

SCANNED_PDF_MESSAGE = ("This PDF is a scan with no text layer, so its words can't be searched yet. "
                       "It needs OCR (text recognition) first.")


class ScannedPdfError(ValueError):
    """Every page is an image: nothing to search until the PDF is OCR'd."""


def _reader_error(kind, file_path, error):
    if isinstance(error, ValueError) and ('corrupt' in str(error) or PASSWORD_MESSAGE in str(error) or 'rename it' in str(error)):
        return error
    return ValueError(f"Error reading {kind} {file_path}: {error}")


# Files inside a .zip are extracted to a temporary file one at a time. Limits keep a
# hostile or huge archive ("zip bomb") from filling the disk or memory.
ZIP_MEMBER_LIMIT = 200 * 1024 * 1024
ZIP_TOTAL_LIMIT = 1024 * 1024 * 1024
ZIP_MAX_MEMBERS = 5000


def _zip_blocks(file_path):
    import shutil
    import tempfile
    from .utils import SUPPORTED_EXTENSIONS, is_junk_file
    read = failed = 0
    budget = ZIP_TOTAL_LIMIT
    try:
        archive = zipfile.ZipFile(file_path)
    except zipfile.BadZipFile as exc:
        raise ValueError(f"This zip file is damaged (corrupt file): {exc}") from exc
    with archive, tempfile.TemporaryDirectory(prefix='fileflow-zip-') as folder:
        members = [m for m in archive.infolist() if not m.is_dir()][:ZIP_MAX_MEMBERS]
        for member in members:
            name = member.filename.replace('\\', '/')
            inner_ext = Path(name).suffix.lower()
            base = name.rsplit('/', 1)[-1]
            if (inner_ext not in SUPPORTED_EXTENSIONS or inner_ext == '.zip' or name.startswith('__MACOSX/')
                    or is_junk_file(base) or member.file_size > ZIP_MEMBER_LIMIT or member.file_size > budget):
                continue
            if member.flag_bits & 0x1:   # Encrypted member: needs the zip password.
                failed += 1
                continue
            budget -= member.file_size
            target = Path(folder) / f"member{inner_ext}"
            try:
                with archive.open(member) as source, open(target, 'wb') as sink:
                    shutil.copyfileobj(source, sink, 1024 * 1024)
                blocks = list(_blocks(target, inner_ext, str(target), allow_zip=False))
            except Exception:
                failed += 1
                continue
            finally:
                try:
                    target.unlink()
                except OSError:
                    pass
            read += 1
            for location, text in blocks:
                yield (f"{name} \u2022 {location if isinstance(location, str) else f'Page {location}'}", text)
    if failed and not read:
        raise ValueError(f"None of the {failed} supported file(s) inside this zip could be read "
                         "(they may be password protected or damaged).")


def _csv_rows(file_path):
    """CSV rows as ("Row N", "a | b | c"). PyArrow first; Python's csv for ragged rows or odd encodings."""
    encoding = detect_file(file_path)
    try:
        from pyarrow import csv as pa_csv
        # PyArrow is written in C++ and releases the GIL while reading the entire CSV.
        read_options = pa_csv.ReadOptions(encoding='utf8' if is_utf8(encoding) or encoding == 'utf-8-sig' else encoding)
        table = pa_csv.read_csv(file_path, read_options=read_options)
    except Exception:
        table = None
    if table is not None:
        rows = []
        header = " | ".join(name.lstrip("\ufeff") for name in table.column_names)
        if header:
            rows.append(("Row 1", header))
        for row_idx, row_dict in enumerate(table.to_pylist(), start=2):  # Header = 1
            vals = [str(v).strip() for v in row_dict.values() if v is not None and str(v).strip()]
            if vals:
                rows.append((f"Row {row_idx}", " | ".join(vals)))
        return rows
    import csv as py_csv
    rows = []
    with open(file_path, "r", encoding=encoding, errors="replace", newline="") as stream:
        for row_idx, row in enumerate(py_csv.reader(stream), start=1):
            vals = [cell.strip().lstrip("\ufeff") for cell in row if cell and cell.strip()]
            if vals:
                rows.append((f"Row {row_idx}", " | ".join(vals)))
    return rows

# RAM Cache for repeat searches (File Path -> (Last Modified Time, Extracted Texts))
from collections import OrderedDict

FILE_CACHE = OrderedDict()
MAX_CACHE_ENTRIES = 128
MAX_CACHE_TEXT_BYTES = 64 * 1024 * 1024
_cache_bytes = 0
MAX_CACHE_SIZE_BYTES = 20 * 1024 * 1024  # Don't cache files larger than 20MB to protect RAM

def extract_text_from_file(file_path: Path, keywords: List[str] = None) -> Iterator[Tuple[Union[int, str], str]]:
    """
    Extracts text blocks from supported file types using hyper-optimized methods.
    Includes in-memory caching, PDF C-level page skipping, and Rust-backed Excel parsing.
    """
    ext = file_path.suffix.lower()
    path_str = str(file_path)
    
    try:
        stat = file_path.stat()
        mtime = (stat.st_mtime_ns, stat.st_size)
        size = stat.st_size
    except OSError as exc:
        raise ValueError(f"Cannot access {file_path}: {exc}") from exc
        
    # 1. Check In-Memory RAM Cache
    if size < MAX_CACHE_SIZE_BYTES and path_str in FILE_CACHE:
        cached_mtime, cached_texts = FILE_CACHE[path_str]
        if cached_mtime == mtime:
            FILE_CACHE.move_to_end(path_str)
            # Cache hit! Instantly yield from RAM
            for loc, text in cached_texts:
                yield (loc, text)
            return

    results = []  # We collect results here to cache them at the end
    for item in _blocks(file_path, ext, path_str):
        results.append(item)
        yield item

    # 2. Save to Cache (if under 20MB)
    if size < MAX_CACHE_SIZE_BYTES:
        global _cache_bytes
        text_bytes = sum(len(text) * 4 + 128 for _, text in results)
        previous = FILE_CACHE.pop(path_str, None)
        if previous:
            _cache_bytes -= sum(len(text) * 4 + 128 for _, text in previous[1])
        if text_bytes <= MAX_CACHE_TEXT_BYTES:
            FILE_CACHE[path_str] = (mtime, results)
            _cache_bytes += text_bytes
        while FILE_CACHE and (len(FILE_CACHE) > MAX_CACHE_ENTRIES or _cache_bytes > MAX_CACHE_TEXT_BYTES):
            _, (_, evicted) = FILE_CACHE.popitem(last=False)
            _cache_bytes -= sum(len(text) * 4 + 128 for _, text in evicted)


def _blocks(file_path: Path, ext: str, path_str: str, allow_zip=True):
    """(location, text) blocks of one file, without the RAM cache."""
    if ext == ".pdf":
        try:
            found_text = False
            has_images = False
            for page_num, blocks, images in pdf_text.iter_pages(file_path):
                for text in blocks:
                    found_text = True
                    yield (page_num, text)
                if images:
                    has_images = True
            if not found_text and has_images:
                raise ScannedPdfError(SCANNED_PDF_MESSAGE)
        except pdf_text.PdfPasswordError:
            raise ValueError(PASSWORD_MESSAGE)
        except ScannedPdfError:
            raise
        except Exception as e:
            if PASSWORD_MESSAGE in str(e):
                raise
            raise ValueError(f"Error reading PDF {file_path}: {e}")

    elif ext == ".docx":
        try:
            doc = docx.Document(file_path)
            current_heading = "Document Start"
            approx_page = 1
            for para in doc.paragraphs:
                for run in para.runs:
                    if 'w:br' in run._element.xml and 'type="page"' in run._element.xml:
                        approx_page += 1
                        
                style_name = para.style.name if para.style else ""
                if style_name.startswith("Heading") and para.text.strip():
                    current_heading = para.text.strip()[:40] + ("..." if len(para.text.strip()) > 40 else "")
                    
                text = para.text.strip()
                if text:
                    loc = f"Page ~{approx_page} • {current_heading}"
                    yield (loc, text)
                    
            for table_idx, table in enumerate(doc.tables, start=1):
                for row_idx, row in enumerate(table.rows, start=1):
                    for cell in row.cells:
                        text = cell.text.strip()
                        if text:
                            loc = f"Table {table_idx} • Row {row_idx}"
                            yield (loc, text)
                            
        except Exception as e:
            raise ValueError(f"Error reading DOCX {file_path}: {e}")

    elif ext in (".xlsx", ".xls", ".xlsm", ".xlsb", ".ods"):
        try:
            # Use Rust-backed calamine engine (10x faster than pure Python openpyxl)
            from python_calamine import CalamineWorkbook
            wb = CalamineWorkbook.from_path(path_str)
            for sheet_name in wb.sheet_names:
                # get_sheet_by_name returns a list of lists representing rows/cols
                sheet_data = wb.get_sheet_by_name(sheet_name).to_python()
                for row_idx, row in enumerate(sheet_data, start=1):
                    for col_idx, cell in enumerate(row, start=1):
                        if cell is not None and str(cell).strip():
                            val = str(cell).strip()
                            loc = f"Sheet: {sheet_name} • Row {row_idx}"
                            yield (loc, val)
        except Exception as e:
            raise ValueError(f"Error reading Excel {file_path}: {e}")

    elif ext == ".csv":
        try:
            for item in _csv_rows(file_path):
                yield item
        except Exception as e:
            raise ValueError(f"Error reading CSV {file_path}: {e}")

    elif ext == ".pptx":
        try:
            from pptx import Presentation
            prs = Presentation(file_path)
            for i, slide in enumerate(prs.slides, start=1):
                for shape in slide.shapes:
                    if hasattr(shape, "text") and shape.text.strip():
                        val = shape.text.strip()
                        val = " ".join(val.splitlines())
                        loc = f"Slide {i}"
                        yield (loc, val)
        except Exception as e:
            raise ValueError(f"Error reading PPTX {file_path}: {e}")

    elif ext == ".epub":
        try:
            import re
            with zipfile.ZipFile(file_path, 'r') as z:
                html_files = [n for n in z.namelist() if n.endswith(('.html', '.xhtml', '.htm'))]
                for html_file in html_files:
                    html_bytes = z.read(html_file)
                    html_text = html_bytes.decode('utf-8', errors='ignore')
                    # Fast regex to strip HTML tags
                    clean_text = re.sub(r'<[^>]+>', ' ', html_text)
                    # Yield non-empty lines
                    for line_idx, line in enumerate(clean_text.splitlines(), start=1):
                        line = line.strip()
                        if line:
                            loc = f"Section: {html_file.split('/')[-1]} • Block {line_idx}"
                            yield (loc, line)
        except Exception as e:
            raise ValueError(f"Error reading EPUB {file_path}: {e}")

    elif ext in [".txt", ".json", ".xml", ".html", ".htm", ".md", ".css", ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".c", ".cpp", ".cs", ".go", ".rs", ".php", ".rb", ".sh"]:
        # UTF-16 (Windows "Unicode") and code pages like Windows-1256 are detected first.
        encoding = detect_file(file_path)
        with open(file_path, "r", encoding=encoding, errors="replace", newline="") as f:
            for line_num, line in enumerate(f, start=1):
                text = line.strip().lstrip("\ufeff")
                if text:
                    loc = f"Line {line_num}"
                    yield (loc, text)

    elif ext == ".doc":
        try:
            yield from legacy_formats.doc_blocks(file_path)
        except Exception as e:
            raise _reader_error("Word 97-2003 document", file_path, e)

    elif ext == ".rtf":
        try:
            yield from legacy_formats.rtf_blocks(file_path)
        except Exception as e:
            raise _reader_error("RTF document", file_path, e)

    elif ext == ".eml":
        try:
            yield from legacy_formats.eml_blocks(file_path)
        except Exception as e:
            raise _reader_error("email", file_path, e)

    elif ext == ".msg":
        try:
            yield from legacy_formats.msg_blocks(file_path)
        except Exception as e:
            raise _reader_error("Outlook message", file_path, e)

    elif ext == ".zip" and allow_zip:
        yield from _zip_blocks(file_path)

    else:
        raise ValueError(f"Unsupported file type: {ext}")

