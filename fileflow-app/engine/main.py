import sys
import json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.search import search_keywords_in_files

def main():
    """
    Entry point for CLI execution.
    Expects JSON strings for file_paths and keywords as command-line arguments.
    Usage: python main.py '["/path/to/file.txt"]' '["keyword1", "keyword2"]'
    """
    try:
        if len(sys.argv) < 3:
            print(json.dumps({"error": "Missing arguments. Usage: python main.py '<files_json_list>' '<keywords_json_list>'"}))
            sys.exit(1)

        arg1 = sys.argv[1]
        arg2 = sys.argv[2]

        # Check if the inputs are JSON arrays, otherwise treat them as single raw strings
        if arg1.strip().startswith('['):
            file_paths = json.loads(arg1)
        else:
            file_paths = [arg1]

        if arg2.strip().startswith('['):
            keywords = json.loads(arg2)
        else:
            keywords = [arg2]

        results = search_keywords_in_files(file_paths, keywords)
        
        # Output JSON result for node bridging/testing
        print(json.dumps(results, indent=2, ensure_ascii=False))

    except Exception as e:
        print(json.dumps({"error": str(e)}))
        sys.exit(1)

if __name__ == "__main__":
    main()
