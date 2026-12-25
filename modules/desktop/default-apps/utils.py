"""Parsing helpers for .desktop and ini-style files."""

import shlex

import infrastructure as infra

APPLICATIONS = "~/.local/share/applications"


def merge_ini(text: str, section: str | None, values: dict[str, str]) -> str:
    """Set ``key=value`` pairs in ``section`` (None = top of file, no header),
    keeping every other line. Missing keys are appended to the section."""
    lines = text.splitlines()
    header = f"[{section}]" if section else None
    start = 0 if header is None else next((i + 1 for i, l in enumerate(lines) if l.strip() == header), None)
    if start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(header)
        start = len(lines)
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("[")), len(lines))
    pending = dict(values)
    for i in range(start, end):
        key = lines[i].split("=", 1)[0].strip()
        if "=" in lines[i] and key in pending:
            lines[i] = f"{key}={pending.pop(key)}"
    insert_at = end
    while insert_at > start and not lines[insert_at - 1].strip():
        insert_at -= 1
    lines[insert_at:insert_at] = [f"{k}={v}" for k, v in pending.items()]
    return "\n".join(lines) + "\n"


def desktop_command(desktop_id: str) -> str | None:
    """The Exec= command (without field codes) of an installed .desktop file."""
    for directory in (infra.expand_path(APPLICATIONS), infra.expand_path("/usr/share/applications")):
        path = directory / desktop_id
        if path.is_file():
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("Exec="):
                    return " ".join(p for p in shlex.split(line[5:]) if not p.startswith("%"))
    return None
