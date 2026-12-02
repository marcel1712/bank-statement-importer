"""What a layout profile says about a statement.

A profile lists the only regions of the pdf that phase 2 is allowed to read.
Anything outside them, like the customer name, the summary block or the third party
columns, is never read at all.
"""
from dataclasses import dataclass
from typing import Optional

import pymupdf


@dataclass(frozen=True)
class Region:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def rect(self) -> pymupdf.Rect:
        return pymupdf.Rect(self.x0, self.y0, self.x1, self.y1)

    def contains_x(self, x: float) -> bool:
        return self.x0 <= x < self.x1


@dataclass(frozen=True)
class Column:
    name: str
    # left and right limit of the column, words have to sit fully inside to be read
    x0: float
    x1: float

    def region(self, top: float, bottom: float) -> Region:
        return Region(self.x0, top, self.x1, bottom)

    def contains_x(self, x: float) -> bool:
        return self.x0 <= x < self.x1


DATE = "date"
DESCRIPTION = "description"
VALUE = "value"
BALANCE = "balance"

# how the sign of a transaction is printed
SIGNED_VALUE = "signed_value"


@dataclass(frozen=True)
class Profile:
    bank: str
    version: str
    page_size: tuple
    # page 1 only, every region is in points
    account_region: Region
    period_region: Optional[Region]
    # the table starts under the title row on page 1 and near the top on the others
    table_top_first_page: float
    table_top: float
    table_bottom: float
    columns: tuple
    date_format: str
    amount_style: str
    # labels are folded, without accents and in lower case
    opening_labels: tuple
    day_balance_labels: tuple
    # when empty the closing balance is the last day balance
    closing_labels: tuple
    # a description line belongs to the date row whose center is this close
    # two line descriptions sit one line above and one below the date
    row_reach: float
    # a row only starts where a date cell starts this far left, and it needs a value or balance
    date_x0_max: float

    def column(self, name: str) -> Column:
        return next(c for c in self.columns if c.name == name)

    def table_region(self, column_name: str, page_index: int, page_height: float) -> Region:
        top = self.table_top_first_page if page_index == 0 else self.table_top
        return self.column(column_name).region(top, min(self.table_bottom, page_height))
