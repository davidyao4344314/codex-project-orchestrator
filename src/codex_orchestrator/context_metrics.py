"""Read-only measurements of the existing serialized worker prompt."""

import json
from collections import defaultdict


def _compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _bytes(value):
    return len(_compact(value).encode("utf-8"))


def measure_prompt(prompt: str) -> dict:
    """Partition wire bytes and identify exact repeated strings without exposing content.

    Values are counted once in the category breakdown. Duplicate bytes are a separate
    diagnostic, not an estimate of removable bytes or provider token consumption.
    """
    instructions, separator, raw = prompt.partition("\n")
    if not separator:
        raise ValueError("No structured worker prompt to measure.")
    data = json.loads(raw)
    if not isinstance(data, dict) or _compact(data) != raw:
        raise ValueError("Expected the compact worker wire format.")
    categories = {"instructions": len((instructions + separator).encode("utf-8"))}
    for key, value in data.items():
        if key == "assignment_context" and isinstance(value, dict):
            for name, field in value.items():
                if name == "metadata" and isinstance(field, dict):
                    for category, content in field.items():
                        categories[f"context.{category}"] = _bytes(content)
                else:
                    categories[f"context.{name}"] = _bytes(field)
        else:
            categories[key] = _bytes(value)
    total = len(prompt.encode("utf-8"))
    categories["json_structure"] = total - sum(categories.values())

    occurrences = defaultdict(list)

    def visit(value, path):
        if isinstance(value, dict):
            for key, item in value.items():
                visit(item, f"{path}.{key}")
        elif isinstance(value, list):
            for index, item in enumerate(value):
                visit(item, f"{path}[{index}]")
        elif isinstance(value, str) and len(value.encode("utf-8")) >= 32:
            occurrences[value].append(path)

    visit(data, "$")
    duplicates = [
        {"paths": paths, "repeated_value_bytes": _bytes(value) * (len(paths) - 1)}
        for value, paths in occurrences.items()
        if len(paths) > 1
    ]
    duplicates.sort(key=lambda item: (-item["repeated_value_bytes"], item["paths"]))
    return {
        "prompt_bytes": total,
        "category_bytes": categories,
        "exact_duplicate_value_bytes": sum(d["repeated_value_bytes"] for d in duplicates),
        "exact_duplicate_groups": duplicates,
        "note": "UTF-8 wire bytes, not tokens; exact repeated strings of at least 32 bytes. "
        "Duplicates may be intentional and are not additional bytes beyond the categories.",
    }
