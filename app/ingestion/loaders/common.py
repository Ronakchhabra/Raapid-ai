"""Helpers shared by the loaders."""

from __future__ import annotations


def markdown_table(rows: list[list[object]]) -> str:
    """Render a cell grid as a markdown table; the first row is the header."""
    cleaned = [[" ".join(str("" if c is None else c).split()).replace("|", "/") for c in row] for row in rows]
    cleaned = [row for row in cleaned if any(row)]
    if not cleaned:
        return ""
    width = max(len(row) for row in cleaned)
    cleaned = [row + [""] * (width - len(row)) for row in cleaned]
    lines = [f"| {' | '.join(cleaned[0])} |", f"|{'---|' * width}"]
    lines += [f"| {' | '.join(row)} |" for row in cleaned[1:]]
    return "\n".join(lines)


def push_heading(path: list[str], levels: list[int], title: str, level: int) -> None:
    """Maintain a heading trail in place: drop headings at the same or a deeper level, then append."""
    while levels and levels[-1] >= level:
        levels.pop()
        path.pop()
    path.append(title)
    levels.append(level)
