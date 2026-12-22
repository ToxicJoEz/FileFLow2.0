"""Worker stand-in for tests: kills its process for files named like 'crash*'."""
import os
from engine.search.worker import process_file_worker


def crashing_worker(args):
    if os.path.basename(args[0]).startswith('crash'):
        os._exit(3)
    return process_file_worker(args)
