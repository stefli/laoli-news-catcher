"""Minimal YAML subset loader for sources.yaml (mappings, lists, scalars).

Not a full YAML 1.1 implementation. Enough for this project's config files.
"""
from __future__ import annotations

from pathlib import Path


class YamlError(ValueError):
    pass


def _parse_scalar(raw: str):
    text = raw.strip()
    if text == "" or text in ("null", "Null", "NULL", "~"):
        return None
    if text in ("true", "True", "TRUE", "yes", "Yes"):
        return True
    if text in ("false", "False", "FALSE", "no", "No"):
        return False
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        quote = text[0]
        inner = text[1:-1]
        if quote == '"':
            inner = (
                inner.replace("\\\"", '"')
                .replace("\\n", "\n")
                .replace("\\t", "\t")
                .replace("\\\\", "\\")
            )
        else:
            inner = inner.replace("''", "'")
        return inner
    # unquoted integer
    if text.isdigit() or (text.startswith("-") and text[1:].isdigit()):
        try:
            return int(text)
        except ValueError:
            return text
    try:
        if "." in text:
            return float(text)
    except ValueError:
        pass
    return text


def _strip_comment(line: str) -> str:
    in_single = False
    in_double = False
    out = []
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "'" and not in_double:
            in_single = not in_single
            out.append(ch)
        elif ch == '"' and not in_single:
            in_double = not in_double
            out.append(ch)
        elif ch == "#" and not in_single and not in_double:
            break
        else:
            out.append(ch)
        i += 1
    return "".join(out).rstrip()


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def load_yaml(text: str):
    lines = []
    for no, raw in enumerate(text.splitlines(), 1):
        if raw.strip() == "" or raw.lstrip().startswith("#"):
            continue
        if "\t" in raw:
            raise YamlError(f"line {no}: tabs are not allowed, use spaces")
        stripped = _strip_comment(raw)
        if stripped.strip() == "":
            continue
        lines.append((no, _indent(stripped), stripped.rstrip()))
    if not lines:
        return {}

    def parse_block(index: int, min_indent: int):
        # Decide whether this block is a list or a mapping by first item.
        if index >= len(lines):
            return None, index
        _, ind, content = lines[index]
        if ind < min_indent:
            return None, index
        if content.lstrip().startswith("- "):
            return parse_list(index, ind)
        return parse_map(index, ind)

    def parse_list(index: int, list_indent: int):
        items = []
        while index < len(lines):
            no, ind, content = lines[index]
            if ind < list_indent:
                break
            if ind > list_indent:
                raise YamlError(f"line {no}: unexpected indent in list")
            body_line = content[ind:] if len(content) >= ind else content.lstrip()
            if not body_line.startswith("- "):
                raise YamlError(f"line {no}: expected list item starting with '- '")
            body = body_line[2:]
            index += 1
            if body == "":
                value, index = parse_block(index, list_indent + 1)
                items.append(value)
                continue
            if ":" in body and not (body.startswith("'") or body.startswith('"')):
                # inline mapping start: "key: value" possibly followed by more keys
                key, _, rest = body.partition(":")
                key = key.strip()
                rest = rest.strip()
                item = {}
                if rest == "":
                    value, index = parse_block(index, list_indent + 1)
                    item[key] = value
                else:
                    item[key] = _parse_scalar(rest)
                # subsequent mapping keys at indent > list_indent
                while index < len(lines):
                    no2, ind2, content2 = lines[index]
                    if ind2 <= list_indent:
                        break
                    if content2.startswith("- "):
                        break
                    k, v, index = parse_map_entry(index, ind2)
                    if not isinstance(item, dict):
                        raise YamlError(f"line {no2}: mixed list item types")
                    item[k] = v
                items.append(item)
            else:
                items.append(_parse_scalar(body))
        return items, index

    def parse_map_entry(index: int, expected_indent: int):
        no, ind, content = lines[index]
        if ind != expected_indent:
            raise YamlError(f"line {no}: inconsistent mapping indent")
        if content.startswith("- "):
            raise YamlError(f"line {no}: unexpected list item in mapping")
        if ":" not in content:
            raise YamlError(f"line {no}: expected 'key: value'")
        key, _, rest = content.partition(":")
        key = key.strip()
        rest = rest.strip()
        index += 1
        if rest == "":
            # nested
            if index < len(lines) and lines[index][1] > expected_indent:
                value, index = parse_block(index, expected_indent + 1)
            else:
                value = None
            return key, value, index
        return key, _parse_scalar(rest), index

    def parse_map(index: int, map_indent: int):
        result = {}
        while index < len(lines):
            no, ind, content = lines[index]
            if ind < map_indent:
                break
            if ind > map_indent:
                raise YamlError(f"line {no}: unexpected indent in mapping")
            if content.startswith("- "):
                break
            key, value, index = parse_map_entry(index, map_indent)
            result[key] = value
        return result, index

    first_indent = lines[0][1]
    data, index = parse_block(0, first_indent)
    if index != len(lines):
        no, ind, content = lines[index]
        raise YamlError(f"line {no}: leftover content: {content}")
    return data


def load_yaml_file(path: str | Path):
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    return load_yaml(text)
