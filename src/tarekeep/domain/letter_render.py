"""The page every printed letter shares.

A depot hands paper to customers: a demand for deposit owed, a note of what the driver is
carrying, a sheet to count against. They are all one column of text on a page, so they share
the statement's stylesheet and a small builder rather than five copies of the same markup.
"""

from __future__ import annotations

from html import escape

from tarekeep.domain.statement_render import STYLE


def page(*, title: str, heading: str, lines: list[str]) -> str:
    """A self-contained HTML page with a heading and the lines given."""
    parts = [
        "<!doctype html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        f"<title>{escape(title)}</title>",
        f"<style>{STYLE}</style>",
        "</head>",
        "<body>",
        f"<h1>{escape(heading)}</h1>",
        *lines,
        "</body>",
        "</html>",
    ]
    return "\n".join(parts) + "\n"


def paragraph(text: str, *, css_class: str = "muted") -> str:
    """One paragraph of the page."""
    return f'<p class="{escape(css_class)}">{escape(text)}</p>'


def heading_line(text: str) -> str:
    """A line of bold text above the details."""
    return f"<p><strong>{escape(text)}</strong></p>"


def detail_list(pairs: list[tuple[str, str]]) -> list[str]:
    """A two-column list of labels and their values."""
    parts = ["<dl>"]
    for label, value in pairs:
        parts.append(f"<dt>{escape(label)}</dt><dd>{escape(value)}</dd>")
    parts.append("</dl>")
    return parts


def rows_table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> list[str]:
    """A table with a header row and one row per item."""
    parts = ["<table>", "<thead><tr>"]
    parts.extend(f"<th>{escape(header)}</th>" for header in headers)
    parts.append("</tr></thead>")
    parts.append("<tbody>")
    for row in rows:
        parts.append("<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>")
    parts.append("</tbody>")
    parts.append("</table>")
    return parts
