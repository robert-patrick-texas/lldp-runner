# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
r"""Lay out the tables that a page is too narrow to show side by side.

A decision record or a requirements trace is often written as a Markdown table
whose cells hold whole paragraphs. Side by side, such cells make a row taller
than the screen, or push the table past the page's edge, where the reader finds
the scrollbar only at the table's end. This module finds those tables in the
parsed page and writes each as one column: a row for each item, the item's name
first, its short facts beside the name, and its long text below. A wide table
of short figures keeps its columns, in smaller type. The Markdown stays as it
is. Like the rest of md2html it imports nothing from the project around it.

Dependencies:
    markdown-it-py: The token stream that ``md2html_render.py`` parsed.

Safety considerations:
    Cell content keeps its own tokens, so it is escaped as in any table. Only
    the column names are written here as HTML, and they are escaped first.

Example:
    >>> from markdown_it import MarkdownIt
    >>> tokens = MarkdownIt("commonmark").enable("table").parse("|A|B|\n|-|-|\n|1|2|")
    >>> fit_tables(tokens)
    >>> tokens[0].type
    'table_open'
"""

import html
import re
from typing import NamedTuple

from markdown_it.token import Token

# A build has no browser to measure with, so a table is judged by its characters:
# how many fill a line of the page at its full width, and how many a cell's
# padding takes. template.html sets both, so change them together.
LINE_CHARS = 103
PADDING_CHARS = 4
# What the wider type and the box of a code span add to each piece of it.
CODE_CHARS = 2
# The most lines a row may have. Two or three columns gain little by standing side
# by side, so they become one column sooner.
FEW_COLUMNS = 3
FEW_COLUMNS_LINES = 10
MANY_COLUMNS_LINES = 14
# A column whose cells are no longer than this holds facts, shown beside the item's name.
FACT_CHARS = 70
# A table whose longest cell is no longer than this holds figures.
FIGURE_CHARS = 24
# An ID such as D-01 or CFGM-003, which reads badly broken over two lines.
ID = re.compile(r"[A-Za-z][A-Za-z0-9]{0,7}(-[A-Za-z0-9]{1,5}){1,2}")
# A browser breaks a line after a space or a hyphen, and keeps a path whole.
UNBROKEN = re.compile(r"[^\s-]+-?")


class Table(NamedTuple):
    """One table in a page's token stream. Immutable.

    Attributes:
        start (int): Index of the ``table_open`` token.
        end (int): Index of the ``table_close`` token.
        rows (list[list[Token]]): The inline token of each cell, by row; the
            first row holds the column names.
    """

    start: int
    end: int
    rows: list[list[Token]]


def cell_text(cell: Token) -> str:
    """Return a cell's words as a reader sees them, without markup.

    Args:
        cell (Token): The cell's inline token.

    Returns:
        str: The text of its words and code spans, a line break as a space.

    Raises:
        None.
    """
    breaks = ("softbreak", "hardbreak")
    children = cell.children or []
    return "".join(" " if child.type in breaks else child.content for child in children)


def find_tables(tokens: list[Token]) -> list[Table]:
    """List a page's tables in document order.

    Args:
        tokens (list[Token]): The page's block tokens.

    Returns:
        list[Table]: Each table with its place and its cells.

    Raises:
        None.
    """
    tables: list[Table] = []
    start, rows = 0, []
    for index, token in enumerate(tokens):
        if token.type == "table_open":
            start, rows = index, []
        elif token.type == "tr_open":
            rows.append([])
        elif token.type in ("th_open", "td_open"):
            rows[-1].append(tokens[index + 1])
        elif token.type == "table_close":
            tables.append(Table(start, index, rows))
    return tables


def is_crowded(table: Table) -> bool:
    """Decide whether a table is hard to read with its columns side by side.

    A browser gives each column its longest word, then shares the room that is
    left by how much more each column could use. The same sum here says how wide
    each column becomes, and so how many lines its longest cell takes.

    Args:
        table (Table): The table to judge.

    Returns:
        bool: True when the table would scroll sideways or have a very tall row.

    Raises:
        None.
    """
    columns = list(zip(*table.rows, strict=True))
    most = [max(len(cell_text(cell)) for cell in column) for column in columns]
    least = [max(longest_word(cell) for cell in column) for column in columns]
    spare = LINE_CHARS - PADDING_CHARS * len(columns) - sum(least)
    if spare < 0:
        return True
    share = spare / max(1, sum(most) - sum(least))
    lines = max(
        longest / (word + share * (longest - word))
        for word, longest in zip(least, most, strict=True)
        if longest
    )
    return lines > (FEW_COLUMNS_LINES if len(columns) <= FEW_COLUMNS else MANY_COLUMNS_LINES)


def longest_word(cell: Token) -> int:
    """Measure the longest run of characters in a cell that stays on one line.

    Args:
        cell (Token): The cell's inline token.

    Returns:
        int: Its length in characters; an ID counts whole, since it never breaks.

    Raises:
        None.
    """
    if ID.fullmatch(cell_text(cell)):
        return len(cell_text(cell))
    longest = 0
    for child in cell.children or []:
        extra = CODE_CHARS if child.type == "code_inline" else 0
        longest = max([longest, *(len(word) + extra for word in UNBROKEN.findall(child.content))])
    return longest


def fit_tables(tokens: list[Token]) -> None:
    """Change a page's crowded tables, in place, so that the page can show them.

    Tables on one page with the same column names are treated alike. A table that
    the author wrote as one column only gets the same look.

    Args:
        tokens (list[Token]): The page's block tokens, after its links are
            resolved; crowded tables are replaced in the list.

    Returns:
        None.

    Raises:
        None.
    """
    tables = find_tables(tokens)
    crowded = {names(table) for table in tables if len(table.rows[0]) > 1 and is_crowded(table)}
    # From the last to the first, so that the places of the others stay true.
    for table in reversed(tables):
        alike = [row for other in tables if names(other) == names(table) for row in other.rows]
        widest = [
            max(len(cell_text(cell)) for cell in column) for column in zip(*alike, strict=True)
        ]
        if len(table.rows[0]) == 1:
            tokens[table.start].attrJoin("class", "items")
        elif names(table) not in crowded:
            keep_ids_whole(tokens, table)
        elif max(widest) <= FIGURE_CHARS:
            tokens[table.start].attrJoin("class", "figures")
        else:
            facts = [index for index, chars in enumerate(widest) if index and chars <= FACT_CHARS]
            tokens[table.start : table.end + 1] = one_column(table, facts)


def names(table: Table) -> tuple[str, ...]:
    """Return a table's column names.

    Args:
        table (Table): The table.

    Returns:
        tuple[str, ...]: The text of each cell of its first row.

    Raises:
        None.
    """
    return tuple(cell_text(cell) for cell in table.rows[0])


def keep_ids_whole(tokens: list[Token], table: Table) -> None:
    """Mark the cells of a table that hold one ID, so that it stays on one line.

    Args:
        tokens (list[Token]): The page's block tokens; marked cells change.
        table (Table): The table, which keeps its columns.

    Returns:
        None.

    Raises:
        None.
    """
    for index in range(table.start, table.end):
        if tokens[index].type == "td_open" and ID.fullmatch(cell_text(tokens[index + 1])):
            tokens[index].attrJoin("class", "id")


def one_column(table: Table, facts: list[int]) -> list[Token]:
    """Write a table as one column with a row for each item.

    Args:
        table (Table): The table; its cells' tokens are reused.
        facts (list[int]): The columns shown beside the item's name.

    Returns:
        list[Token]: The tokens that replace the table's own.

    Raises:
        None.
    """
    head = " · ".join(name for name in names(table) if name)
    opening = '<div class="table-wrap">\n<table class="items">\n<thead>\n<tr><th>'
    tokens = [raw(f"{opening}{html.escape(head)}</th></tr>\n</thead>\n<tbody>\n")]
    texts = [column for column in range(1, len(table.rows[0])) if column not in facts]
    for row in table.rows[1:]:
        tokens += item(names(table), row, facts, texts)
    return [*tokens, raw("</tbody>\n</table>\n</div>\n")]


def item(
    heads: tuple[str, ...], row: list[Token], facts: list[int], texts: list[int]
) -> list[Token]:
    """Write one row of a table as one cell: its name, its facts, its text.

    Args:
        heads (tuple[str, ...]): The column names, used as labels.
        row (list[Token]): The row's cells.
        facts (list[int]): The columns shown beside the name.
        texts (list[int]): The columns shown below it.

    Returns:
        list[Token]: The tokens of the new row; an empty cell is left out.

    Raises:
        None.
    """
    tokens = [raw("<tr><td><p><strong>"), row[0], raw("</strong>")]
    # With two columns, the name leads into the text, which needs no label.
    if len(row) == 2:
        return [*tokens, raw(" "), row[1], raw("</p></td></tr>\n")]
    for column in facts:
        if row[column].content.strip():
            label = f' <span class="fact"><b>{html.escape(heads[column])}:</b> '
            tokens += [raw(label), row[column], raw("</span>")]
    for column in texts:
        if row[column].content.strip():
            tokens += [raw(f"</p>\n<p><b>{html.escape(heads[column])}:</b> "), row[column]]
    return [*tokens, raw("</p></td></tr>\n")]


def raw(markup: str) -> Token:
    """Wrap ready HTML in a token, for the renderer to write as it is.

    Args:
        markup (str): Trusted HTML, with any text in it already escaped.

    Returns:
        Token: An ``html_block`` token.

    Raises:
        None.
    """
    return Token("html_block", "", 0, content=markup)
