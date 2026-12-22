"""Run real semantic searches over a folder and print every accepted passage.

Development check for chunking and threshold changes. Uses the installed
semantic component and a throwaway cache, so the user's cache is untouched.

    python tools/semantic_eval.py [folder] ["query" ...] [--backend auto|onnx|torch] [--device cpu|gpu]

Speed comparisons between backends live in fileflow-semantic/tools/bench.py.
"""
import argparse
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

QUERIES = ['replayability', 'playing again', 'games you can replay many times',
           'speedrun world record times', 'إعادة اللعب', 'tax fraud investigation']


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', nargs='?', default=str(ROOT / 'new-test-files'))
    parser.add_argument('queries', nargs='*')
    parser.add_argument('--backend', choices=['auto', 'onnx', 'torch'], default='auto')
    parser.add_argument('--device', choices=['cpu', 'gpu'], default='cpu')
    args = parser.parse_args()
    folder = Path(args.folder)
    queries = args.queries or QUERIES
    os.environ['FILEFLOW_SEMANTIC_BACKEND'] = args.backend  # Inherited by the worker process.
    with tempfile.TemporaryDirectory() as cache_root:
        os.environ['LOCALAPPDATA'] = cache_root
        from engine import semantic_client
        if not semantic_client.status()['installed']:
            sys.exit('Semantic component is not installed: ' + str(semantic_client.component_path()))
        semantic_client.configure(args.device)
        try:
            for round_name in ('prepare', 'cached'):
                for query in queries:
                    started = time.perf_counter()
                    result = semantic_client.search([str(folder)], [query], None, {'semantic_limit': 20},
                                                    lambda *a, **k: None, lambda: False, 'eval')
                    seconds = time.perf_counter() - started
                    m = result['diagnostics']['metrics']
                    if round_name == 'prepare' and query == queries[0]:
                        print('worker:', semantic_client.worker_info())
                    print(f'\n=== [{round_name}] "{query}"  {seconds:.1f}s  hits={m["cacheHits"]} misses={m["cacheMisses"]} failed={m["filesFailed"]}')
                    if round_name == 'cached' and query != queries[0]:
                        continue
                    for item in result['files']:
                        for match in item.get('matches', []):
                            snippet = ' '.join(match['context'].split())[:110]
                            print(f'  margin={match["score"]:.3f} cos={match["similarity"]:.3f}  {Path(item["file"]).name} @ {match["location"]}: {snippet}')
                        if item.get('error'):
                            print(f'  ERROR {Path(item["file"]).name}: {item["error"]}')
        finally:
            semantic_client.stop()


if __name__ == '__main__':
    main()
