"""Phase 2, read the statement through the regions of its profile.

Every read here goes through get_text with a clip from the profile.
Text outside those regions, like the customer name or the third party columns, is never read.
"""
from dataclasses import dataclass
from typing import Optional

import pymupdf

from parser import patterns
from parser.profiles.base import (
    ANCHOR_DATE, BALANCE, CREDIT, DATE, DEBIT, DESCRIPTION, PERIOD_MONTH, SIGNED_VALUE, VALUE, Profile,
)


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
        text = read_region(doc[0], profile.period_region)
        # a monthly statement prints only month and year, the period is the whole month
        find = patterns.find_month_period if profile.period_style == PERIOD_MONTH else patterns.find_period
        period = find(text)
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
# balance of an automatic investment printed inside the table, not the account balance
INVESTMENT = "investment_balance"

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
    if label in profile.investment_labels:
        return INVESTMENT
    if label in profile.opening_labels:
        return OPENING
    if label in profile.day_balance_labels:
        return DAY_BALANCE
    if label in profile.closing_labels:
        return CLOSING
    return TRANSACTION if value is not None else OTHER


@dataclass
class TableState:
    # carried from page to page, a day can start on one page and go on in the next
    last_date: Optional[str] = None
    stopped: bool = False


def date_on_line(dates: list, center: float, profile: Profile) -> Optional[Cell]:
    # a date further right, like Atualizado em under the table, is not a date cell
    for cell in near(dates, center, SAME_LINE):
        if cell.x0 < profile.date_x0_max and patterns.DATE_RE.fullmatch(cell.text):
            return cell
    return None


def find_anchors(cols: dict, money_names: list, profile: Profile) -> list:
    # each anchor is the center of a row and the date cell on it, when there is one
    if profile.row_anchor == ANCHOR_DATE:
        anchors = []
        for cell in cols[DATE]:
            if cell.x0 >= profile.date_x0_max or not patterns.DATE_RE.fullmatch(cell.text):
                continue
            # the date only starts a row when the same line has money
            if any(money_on_line(cols[name], cell.center) for name in money_names):
                anchors.append((cell.center, cell))
        return anchors

    # rows without a date still have money, so every money line is a row
    # cells of one printed line sit a point or two apart, so close centers become one row
    centers = sorted(c.center for name in money_names for c in cols[name] if patterns.has_money(c.text))
    groups = []
    for center in centers:
        if groups and center - groups[-1][-1] <= SAME_LINE:
            groups[-1].append(center)
        else:
            groups.append([center])
    anchors = []
    for group in groups:
        center = sum(group) / len(group)
        anchors.append((center, date_on_line(cols[DATE], center, profile)))
    return anchors


def signed_value(cols: dict, center: float, profile: Profile) -> Optional[str]:
    if profile.amount_style == SIGNED_VALUE:
        return money_on_line(cols[VALUE], center)
    credit = money_on_line(cols[CREDIT], center)
    debit = money_on_line(cols[DEBIT], center)
    if credit and debit:
        # one row with both is something we do not understand, so it is not a transaction
        return None
    if debit:
        # saídas are printed without a sign, the column says it is money going out
        return "-" + debit.strip().lstrip("-").strip()
    return credit


def page_rows(page: pymupdf.Page, profile: Profile, state: Optional[TableState] = None) -> list:
    state = state if state is not None else TableState()
    if state.stopped:
        return []
    cols = {c.name: column_cells(page, profile, c.name) for c in profile.columns}
    money_names = [name for name in (VALUE, CREDIT, DEBIT, BALANCE) if name in cols]
    anchors = find_anchors(cols, money_names, profile)

    # every description line goes to the closest row, long descriptions sit above and below the date
    # between two rows the line always belongs to the table, above the first row or below
    # the last one it only counts when it is close, so the text under the table is left out
    texts = [[] for _ in anchors]
    if anchors:
        first, last = anchors[0][0], anchors[-1][0]
        for line in cols[DESCRIPTION]:
            index = min(range(len(anchors)), key=lambda i: (abs(anchors[i][0] - line.center), anchors[i][0]))
            inside = profile.wrap_between_rows and first <= line.center <= last
            if inside or abs(anchors[index][0] - line.center) <= profile.row_reach:
                texts[index].append(line)

    rows = []
    for (center, date_cell), lines in zip(anchors, texts):
        date = date_cell.text if date_cell else (state.last_date if profile.inherit_date else None)
        if date is None:
            continue
        state.last_date = date
        value = signed_value(cols, center, profile)
        balance = money_on_line(cols[BALANCE], center) if BALANCE in cols else None
        if value is None and balance is None:
            continue
        description = " ".join(l.text for l in sorted(lines, key=lambda l: (l.center, l.x0)))
        label = patterns.fold(description).strip()
        if any(label.startswith(stop) for stop in profile.stop_labels):
            # the rest of the statement is another section, like earnings or overdraft
            state.stopped = True
            break
        rows.append(RawRow(
            page=page.number + 1,
            kind=row_kind(description, value, profile),
            date=date,
            description=description,
            value=value,
            balance=balance,
        ))
    return rows


def extract_rows(doc: pymupdf.Document, profile: Profile) -> list:
    # the order of the rows is the order they show up in the pdf, that becomes the index
    state = TableState()
    rows = []
    for page in doc:
        rows.extend(page_rows(page, profile, state))
    return rows
