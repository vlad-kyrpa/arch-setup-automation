"""Editing ``key=value`` files as text, keeping comments and every other line."""

import re


def set_ini_values(text: str, section: str | None, values: dict[str, str]) -> str:
    """Set ``key=value`` pairs in ``[section]`` (None = top of the file, no header).
    A missing section or key is added."""
    lines = text.splitlines()
    start = _find_or_add_section(lines, section)
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("[")), len(lines))

    missing = dict(values)
    for i in range(start, end):
        key = lines[i].split("=", 1)[0].strip()
        if "=" in lines[i] and key in missing:
            lines[i] = f"{key}={missing.pop(key)}"

    insert_at = end
    while insert_at > start and not lines[insert_at - 1].strip():
        insert_at -= 1  # before the blank lines that end the section
    lines[insert_at:insert_at] = [f"{key}={value}" for key, value in missing.items()]
    return "\n".join(lines) + "\n"


def _find_or_add_section(lines: list[str], section: str | None) -> int:
    """Index of the first line after the section's header."""
    if section is None:
        return 0
    header = f"[{section}]"
    for i, line in enumerate(lines):
        if line.strip() == header:
            return i + 1
    if lines and lines[-1].strip():
        lines.append("")
    lines.append(header)
    return len(lines)


def replace_documented_ini_values(text: str, values: dict[str, str]) -> tuple[str, list[str]]:
    """Set ``key = value`` only for keys the file already has, uncommenting
    ``# key = ...`` if needed. Returns the new text and the keys not found."""
    lines = text.splitlines()
    not_found = []
    for key, value in values.items():
        index = _find_key(lines, key, prefix=r"\s*")
        if index is None:
            index = _find_key(lines, key, prefix=r"\s*#\s*")
        if index is None:
            not_found.append(key)
        else:
            lines[index] = f"{key} = {value}"
    return "\n".join(lines) + "\n", not_found


def _find_key(lines: list[str], key: str, prefix: str) -> int | None:
    pattern = re.compile(rf"^{prefix}{re.escape(key)}\s*=")
    return next((i for i, line in enumerate(lines) if pattern.match(line)), None)
