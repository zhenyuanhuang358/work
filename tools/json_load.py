"""Read JSON and close the file. This replaces json.load(open(...))."""
import json


def load_json(path, encoding="utf-8"):
    with open(path, encoding=encoding) as handle:
        return json.load(handle)
