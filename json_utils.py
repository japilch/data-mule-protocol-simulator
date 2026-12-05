"""Reading JSON input files."""
import json


def read_json_from_file(filepath):
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            json_data = json.load(f)
    except FileNotFoundError:
        print(f"Error: File '{filepath}' not found.")
        raise
    except json.JSONDecodeError as e:
        print(f"Error: Invalid JSON format in file '{filepath}'.")
        print(f"Details: {e}")
        raise
    return json_data
