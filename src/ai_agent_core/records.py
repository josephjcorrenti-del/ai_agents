"""Strict JSON and layered settings: no key twice, no strange numbers, and overrides that merge by key."""
import json
from pathlib import Path


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate knowledge key: {key}")
        result[key] = value
    return result


def not_a_number(text):
    raise ValueError(f"Invalid number: {text}")


def load(root, name):
    return json.loads((Path(root) / name).read_text(encoding="utf-8"), object_pairs_hook=unique,
                      parse_constant=not_a_number)


def merge(base, changes):
    """Objects merge by key. Lists and values replace, so an ordering is always complete."""
    result = dict(base)
    for key, value in changes.items():
        both = isinstance(value, dict) and isinstance(result.get(key), dict)
        result[key] = merge(result[key], value) if both else value
    return result
