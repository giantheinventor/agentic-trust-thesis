"""The tables' columns. A table's row is a dataclass, and each of its fields is a column, annotated with its meaning:

    steps: Annotated[int, "model calls: step-finish parts, compactions included"]

The parser's command writes the meanings next to the tables (columns.tsv), so every column is documented in one
place, the code that fills it."""

from dataclasses import fields
from typing import Any, get_type_hints


def meanings(row_class: Any) -> dict[str, str]:
    """The columns of a row's dataclass, in order, each with its meaning."""
    hints = get_type_hints(row_class, include_extras=True)
    return {f.name: hints[f.name].__metadata__[0] for f in fields(row_class)}
