"""Phase 2, read the statement through the regions of its profile.

Every read here goes through get_text with a clip from the profile.
Text outside those regions, like the customer name or the third party columns, is never read.
"""
from dataclasses import dataclass
from typing import Optional

import pymupdf

from parser import patterns
from parser.profiles.base import BALANCE, DATE, DESCRIPTION, VALUE, Profile


@dataclass(frozen=True)
class Account:
    agency: str
    number: str


def read_region(page: pymupdf.Page, region) -> str:
    return page.get_text("text", clip=region.rect)


def extract_account(doc: pymupdf.Document, profile: Profile) -> Optional[Account]:
    text = read_region(doc[0], profile.account_region)
    match = patterns.find_account(text)
    if match is None:
        # the pipeline decides what a statement without account means, here it is just missing
        return None
    return Account(agency=match.agency, number=match.number)


def extract_period(doc: pymupdf.Document, profile: Profile, transaction_dates=()) -> Optional[tuple]:
    if profile.period_region is not None:
        period = patterns.find_period(read_region(doc[0], profile.period_region))
        if period is not None:
            return period
    # only when the layout prints no period, the first and last transaction give it
    dates = sorted(transaction_dates)
    if dates:
        return dates[0], dates[-1]
    return None


# table rows

TRANSACTION = "transaction"
OPENING = "opening"
DAY_BALANCE = "day_balance"
CLOSING = "closing"
# a row with a balance and a label the profile does not know, kept apart so nothing is guessed
OTHER = "other"

# cells on the same printed line are this close in height
SAME_LINE = 4


@dataclass(frozen=True)
class RawRow:
    # pages start at 1, like in the contract
    page: int
    kind: str
    date: str
    description: str
    value: Optional[str]
    balance: Optional[str]


@dataclass(frozen=True)
class Cell:
    center: float
    x0: float
    text: str


def column_cells(page: pymupdf.Page, profile: Profile, name: str) -> list:
    region = profile.table_region(name, page.number, page.rect.height)
    words = page.get_text("words", clip=region.rect)
    # words of the same pdf line are joined back, a description has many words
    lines = {}
    for x0, y0, x1, y1, text, block, line, _ in words:
        lines.setdefault((block, line), []).append((x0, y0, y1, text))
    cells = []
    for parts in lines.values():
        parts.sort()
        center = sum((p[1] + p[2]) / 2 for p in parts) / len(parts)
        cells.append(Cell(center=center, x0=parts[0][0], text=" ".join(p[3] for p in parts)))
    return sorted(cells, key=lambda c: (c.center, c.x0))


def near(cells: list, center: float, reach: float) -> list:
    return [c for c in cells if abs(c.center - center) <= reach]


def money_on_line(cells: list, center: float) -> Optional[str]:
    found = [c.text for c in near(cells, center, SAME_LINE) if patterns.has_money(c.text)]
    return " ".join(found) if found else None


def row_kind(description: str, value: Optional[str], profile: Profile) -> str:
    label = patterns.fold(description).strip()
    if label in profile.opening_labels:
        return OPENING
    if label in profile.day_balance_labels:
        return DAY_BALANCE
    if label in profile.closing_labels:
        return CLOSING
    return TRANSACTION if value is not None else OTHER


def page_rows(page: pymupdf.Page, profile: Profile) -> list:
    dates = column_cells(page, profile, DATE)
    descriptions = column_cells(page, profile, DESCRIPTION)
    values = column_cells(page, profile, VALUE)
    balances = column_cells(page, profile, BALANCE)

    anchors = []
    for cell in dates:
        # a row starts at a date cell on the left edge with money on the same line
        # a date further right, like Atualizado em under the table, is not a row
        if cell.x0 >= profile.date_x0_max or not patterns.DATE_RE.fullmatch(cell.text):
            continue
        value = money_on_line(values, cell.center)
        balance = money_on_line(balances, cell.center)
        if value is None and balance is None:
            continue
        anchors.append((cell, value, balance))

    # every description line goes to the closest row, long descriptions sit above and below the date
    # between two rows the line always belongs to the table, above the first row or below
    # the last one it only counts when it is close, so the text under the table is left out
    texts = {id(a[0]): [] for a in anchors}
    if anchors:
        first = anchors[0][0].center
        last = anchors[-1][0].center
        for line in descriptions:
            closest = min(anchors, key=lambda a: (abs(a[0].center - line.center), a[0].center))
            inside = first <= line.center <= last
            if inside or abs(closest[0].center - line.center) <= profile.row_reach:
                texts[id(closest[0])].append(line)

    rows = []
    for cell, value, balance in anchors:
        lines = sorted(texts[id(cell)], key=lambda l: (l.center, l.x0))
        description = " ".join(l.text for l in lines)
        rows.append(RawRow(
            page=page.number + 1,
            kind=row_kind(description, value, profile),
            date=cell.text,
            description=description,
            value=value,
            balance=balance,
        ))
    return rows


def extract_rows(doc: pymupdf.Document, profile: Profile) -> list:
    # the order of the rows is the order they show up in the pdf, that becomes the index
    rows = []
    for page in doc:
        rows.extend(page_rows(page, profile))
    return rows
