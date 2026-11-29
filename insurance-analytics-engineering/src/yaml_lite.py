"""Minimal YAML-subset parser for this project's config files.

Only the constructs used in ``models/schema.yml`` and
``configs/semantic_layer.yaml`` are supported: nested mappings (2-space
indent), sequences of mappings, flow lists like ``[unique, not_null]``,
plain/quoted scalars, ints and floats. Anything else raises ValueError.
This keeps the project dependency-free (stdlib only) instead of
requiring PyYAML for two small config files.
"""

import re


def _scalar(text):
    text = text.strip()
    if text in ("", "~", "null", "Null", "NULL"):
        return None
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        return text[1:-1]
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [_scalar(part) for part in _split_flow(inner)]
    if text.startswith("{") and text.endswith("}"):
        inner = text[1:-1].strip()
        out = {}
        if inner:
            for part in _split_flow(inner):
                key, _, value = part.partition(":")
                out[key.strip()] = _scalar(value)
        return out
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    return text


def _split_flow(text):
    parts, depth, current = [], 0, ""
    for ch in text:
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += ch
    if current.strip():
        parts.append(current)
    return parts


def parse(text):
    """Parse the supported YAML subset into nested dicts/lists."""
    lines = []
    for raw in text.splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        stripped = raw.rstrip()
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append((indent, stripped.strip()))
    if not lines:
        return {}
    parsed, _ = _parse_block(lines, 0, lines[0][0])
    return parsed


def _parse_block(lines, start, indent):
    if lines[start][1].startswith("- "):
        return _parse_list(lines, start, indent)
    obj = {}
    i = start
    while i < len(lines):
        ind, content = lines[i]
        if ind < indent:
            break
        if ind > indent:
            raise ValueError(f"unexpected indent at line: {content!r}")
        if content.startswith("- "):
            break
        key, sep, value = content.partition(":")
        if not sep:
            raise ValueError(f"expected 'key: value', got: {content!r}")
        key = key.strip()
        value = value.strip()
        if value:
            obj[key] = _scalar(value)
            i += 1
        else:
            if i + 1 < len(lines) and lines[i + 1][0] > indent:
                child, i = _parse_block(lines, i + 1, lines[i + 1][0])
                obj[key] = child
            else:
                obj[key] = None
                i += 1
    return obj, i


def _parse_list(lines, start, indent):
    items = []
    i = start
    while i < len(lines):
        ind, content = lines[i]
        if ind < indent or not content.startswith("- "):
            break
        if ind > indent:
            raise ValueError(f"unexpected indent at line: {content!r}")
        item_text = content[2:].strip()
        if not item_text:
            if i + 1 < len(lines) and lines[i + 1][0] > indent:
                child, i = _parse_block(lines, i + 1, lines[i + 1][0])
                items.append(child)
            else:
                items.append(None)
                i += 1
            continue
        # Inline map start, e.g. "- name: stg_policies"
        if re.match(r"^[^:\s][^:]*:(\s|$)", item_text):
            # Collect this item's lines: first line re-indented, plus deeper lines.
            sub = [(indent + 2, item_text)]
            j = i + 1
            while j < len(lines) and lines[j][0] > indent:
                sub.append(lines[j])
                j += 1
            item, _ = _parse_block(sub, 0, indent + 2)
            items.append(item)
            i = j
        else:
            items.append(_scalar(item_text))
            i += 1
    return items, i


def load(path):
    with open(path, encoding="utf-8") as fh:
        return parse(fh.read())
