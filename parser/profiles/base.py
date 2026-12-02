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
CREDIT = "credit"
DEBIT = "debit"
BALANCE = "balance"

# how the sign of a transaction is printed
# one column with the sign, or entradas and saídas in their own columns
SIGNED_VALUE = "signed_value"
SPLIT_COLUMNS = "split_columns"

# what starts a row of the table
# a date cell, when every row has its date, or any money cell, when only the first row of a day has it
ANCHOR_DATE = "date"
ANCHOR_MONEY = "money"

# where the statement period comes from
# a printed period line, or the month and year of a monthly statement header
PERIOD_PRINTED = "printed"
PERIOD_MONTH = "month"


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
    # the fields below change the approach between layouts, the defaults are the Itaú v1 way
    row_anchor: str = ANCHOR_DATE
    # rows without a date take the date of the row above
    inherit_date: bool = False
    period_style: str = PERIOD_PRINTED
    # balances of an automatic investment printed inside the table, they are not the account balance
    investment_labels: tuple = ()
    # the table ends at this label, what comes after is another section of the statement
    stop_labels: tuple = ()
    # long descriptions wrap over several lines between two rows, so a line between rows always
    # belongs to the table. With single line descriptions only close lines count, and a section
    # title between two rows stays out
    wrap_between_rows: bool = True

    def column(self, name: str) -> Column:
        return next(c for c in self.columns if c.name == name)

    def table_region(self, column_name: str, page_index: int, page_height: float) -> Region:
        top = self.table_top_first_page if page_index == 0 else self.table_top
        return self.column(column_name).region(top, min(self.table_bottom, page_height))
