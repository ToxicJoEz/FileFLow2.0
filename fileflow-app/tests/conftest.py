"""Keep tests away from the real search index and history in %LOCALAPPDATA%."""
import os
import tempfile

_folder = tempfile.mkdtemp(prefix='fileflow-test-index-')
os.environ['FILEFLOW_INDEX_DIR'] = _folder
os.environ['FILEFLOW_HISTORY_DIR'] = tempfile.mkdtemp(prefix='fileflow-test-history-')
