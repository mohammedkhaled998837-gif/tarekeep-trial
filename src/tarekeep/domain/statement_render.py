"""A statement as a document a customer can be sent.

The terminal shows a statement to the operator; a customer needs a file. This
renders one self-contained HTML page: no external stylesheet, no script, no
images to fetch, so it opens the same in a browser, in an email preview and in a
print dialog. It carries the figures the ledger holds and nothing it does not.
"""

from __future__ import annotations

from html import escape

from tarekeep.money import format_cents
from tarekeep.spec.models import Party, Statement

STYLE = """
    body { font-family: Georgia, serif; margin: 2rem auto; max-width: 46rem;
           color: #1b1b1b; line-height: 1.5; }
    h1 { font-size: 1.4rem; margin-bottom: 0.2rem; }
    .muted { color: #5c5c5c; font-size: 0.9rem; }
    table { width: 100%; border-collapse: collapse; margin: 1.5rem 0; }
    th, td { text-align: left; padding: 0.35rem 0.5rem;
             border-bottom: 1px solid #d8d8d8; }
    th { font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.04em;
         color: #5c5c5c; }
    td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
    dl { display: grid; grid-template-columns: 12rem 1fr; gap: 0.25rem 1rem; }
    dt { color: #5c5c5c; }
    dd { margin: 0; font-variant-numeric: tabular-nums; }
    @media print { body { margin: 0; max-width: none; } }
    .page { page-break-after: always; }
    .page:last-of-type { page-break-after: auto; }
    .page + .page { border-top: 2px solid #d8d8d8; margin-top: 3rem;
                    padding-top: 2rem; }
    @media print { .page + .page { border: none; margin: 0; padding: 0; } }
"""


def render_statement(*, statement: Statement, party: Party, type_codes: dict[str, str]) -> str:
    """One statement as a self-contained HTML page."""
    body = _statement_body(statement=statement, party=party, type_codes=type_codes)
    return (
        "\n".join(
            [
                "<!doctype html>",
                '<html lang="en">',
                "<head>",
                '<meta charset="utf-8">',
                f"<title>Statement {escape(statement.id or '')} - {escape(party.code)}</title>",
                f"<style>{STYLE}</style>",
                "</head>",
                "<body>",
                body,
                "</body>",
                "</html>",
            ]
        )
        + "\n"
    )


def render_batch(*, pages: list[tuple[Statement, Party]], type_codes: dict[str, str]) -> str:
    """Several statements in one document, each on its own page.

    A depot sends statements in a run, so the batch is one file: an index of who
    owes what, then one page per party. Printing it gives one statement per
    sheet without anyone assembling a stack of files.
    """
    parts = [
        "<!doctype html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        "<title>Deposit statements</title>",
        f"<style>{STYLE}</style>",
        "</head>",
        "<body>",
        '<div class="page">',
        "<h1>Deposit statements</h1>",
        '<p class="muted">'
        + (
            f"{pages[0][0].period_start.isoformat()} to {pages[0][0].period_end.isoformat()}"
            if pages
            else "no statements in this period"
        )
        + "</p>",
    ]
    if pages:
        parts.extend(
            [
                "<table>",
                "<thead><tr><th>Party</th><th>Statement</th>"
                '<th class="num">Opening</th><th class="num">Closing</th></tr></thead>',
                "<tbody>",
            ]
        )
        total = 0
        for statement, party in pages:
            total += statement.closing_value_cents
            parts.append(
                "<tr>"
                f"<td>{escape(party.code)} {escape(party.name)}</td>"
                f"<td>{escape(statement.id or '-')}</td>"
                f'<td class="num">{format_cents(statement.opening_value_cents)}</td>'
                f'<td class="num">{format_cents(statement.closing_value_cents)}</td>'
                "</tr>"
            )
        parts.extend(
            [
                "</tbody>",
                "</table>",
                f"<p><strong>Closing in total: {format_cents(total)}</strong></p>",
            ]
        )
    parts.append("</div>")
    for statement, party in pages:
        parts.append('<div class="page">')
        parts.append(_statement_body(statement=statement, party=party, type_codes=type_codes))
        parts.append("</div>")
    parts.extend(["</body>", "</html>"])
    return "\n".join(parts) + "\n"


def _statement_body(*, statement: Statement, party: Party, type_codes: dict[str, str]) -> str:
    """The part of a page that describes one statement."""
    lines = [
        "<!doctype html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        f"<title>Statement {escape(statement.id or '')} - {escape(party.code)}</title>",
        f"<style>{STYLE}</style>",
        "</head>",
        "<body>",
        "<h1>Deposit statement</h1>",
        f'<p class="muted">{escape(party.name)} ({escape(party.code)})<br>'
        f"{statement.period_start.isoformat()} to {statement.period_end.isoformat()}</p>",
        "<dl>",
        f"<dt>Statement</dt><dd>{escape(statement.id or '-')}</dd>",
        f"<dt>Opening balance</dt><dd>{format_cents(statement.opening_value_cents)}</dd>",
        f"<dt>Issued</dt><dd>{format_cents(statement.issued_value_cents)}</dd>",
        f"<dt>Returned</dt><dd>{format_cents(statement.refunded_value_cents)}</dd>",
        f"<dt>Forfeited</dt><dd>{format_cents(statement.forfeited_value_cents)}</dd>",
        f"<dt>Closing balance</dt><dd>{format_cents(statement.closing_value_cents)}</dd>",
        "</dl>",
    ]
    if statement.lines:
        lines.extend(
            [
                "<table>",
                "<thead><tr><th>Date</th><th>Movement</th><th>Type</th>"
                '<th class="num">Quantity</th><th class="num">Value</th></tr></thead>',
                "<tbody>",
            ]
        )
        for line in statement.lines:
            code = type_codes.get(line.type_id, line.type_id)
            lines.append(
                "<tr>"
                f"<td>{line.occurred_on.isoformat()}</td>"
                f"<td>{escape(line.kind.value)}</td>"
                f"<td>{escape(code)}</td>"
                f'<td class="num">{line.quantity}</td>'
                f'<td class="num">{format_cents(line.value_cents)}</td>'
                "</tr>"
            )
        lines.extend(["</tbody>", "</table>"])
    else:
        lines.append("<p>No movements in this period.</p>")
    lines.append(
        '<p class="muted">Values are the deposit charged at the rate in force '
        "on the day each container left.</p>"
    )
    contact = _contact_line(party)
    if contact:
        lines.append(f'<p class="muted">Questions about this statement: {escape(contact)}</p>')
    return "\n".join(lines)


def _contact_line(party: Party) -> str:
    """How the customer reaches the depot about this statement, when it is known."""
    parts = [value for value in (party.phone, party.email) if value]
    line = " or ".join(parts)
    if party.address:
        return f"{line} ({party.address})" if line else f"at {party.address}"
    return line
