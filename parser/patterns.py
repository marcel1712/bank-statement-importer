"""Text patterns used to read statements.

Dates, money, column titles, agency and account lines and the statement period.
Money is always parsed into Decimal, never float.
"""
import calendar
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional

MONTHS = "JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ"

# 03/11/2026, 03/11/26 and 03/11, plus the 03 NOV 2026 style used by Nubank
# the lookarounds keep a CNPJ like 12.345.678/0001-90 from looking like a date
DATE_RE = re.compile(
    rf"(?<![\d/])\d{{2}}/\d{{2}}(?:/\d{{2}}(?:\d{{2}})?)?(?![\d/])"
    rf"|(?<!\d)\d{{2}} (?:{MONTHS}) \d{{4}}(?!\d)",
    re.IGNORECASE,
)

# brazilian money always has a comma and two cents, so 1.250,50 and 350,50 match
# but an agency, a CNPJ or a phone number never does
MONEY_RE = re.compile(r"(?<![\d.,])-?(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}(?![\d,])")

# words that usually form the title row of the transactions table
COLUMN_WORDS = {
    "data", "dia", "lancamento", "lancamentos", "lanc", "descricao", "historico", "valor",
    "saldo", "documento", "doc", "dcto", "entradas", "saidas", "credito", "debito",
    "movimentacao", "tipo", "detalhe",
}

WORD_RE = re.compile(r"[^\W\d_]+")


def fold(text: str) -> str:
    # compare without accents and case so Lançamentos and LANCAMENTOS are the same word
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def has_date(text: str) -> bool:
    return DATE_RE.search(text) is not None


def has_money(text: str) -> bool:
    return MONEY_RE.search(text) is not None


def is_column_title(text: str) -> bool:
    # a title row has at least two column words and no values in it
    if has_money(text) or has_date(text):
        return False
    # single letters like the R of R$ say nothing either way
    words = [w for w in WORD_RE.findall(fold(text)) if len(w) > 1]
    hits = [w for w in words if w in COLUMN_WORDS]
    # a sentence that only mentions saldo and entradas is a note, not a title row
    return len(set(hits)) >= 2 and len(hits) >= 0.3 * len(words)


# money

MONEY_TOKEN_RE = re.compile(
    r"^(?P<lead>[-+])?\s*(?:R\$\s*)?(?P<value>(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2})\s*(?P<trail>-|D|C)?$",
    re.IGNORECASE,
)


def parse_money(text: str) -> Decimal:
    # banks write the sign in front, at the end or as D and C, all of them mean the same
    match = MONEY_TOKEN_RE.match(text.strip())
    if match is None:
        raise ValueError("not a money value")
    value = Decimal(match["value"].replace(".", "").replace(",", "."))
    trail = (match["trail"] or "").upper()
    if match["lead"] == "-" or trail in ("-", "D"):
        value = -value
    return value


# dates

MONTH_NUMBERS = {name: n for n, name in enumerate(MONTHS.split("|"), start=1)}
MONTH_NAMES = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6,
    "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
}

NUMERIC_DATE_RE = re.compile(r"^(\d{2})/(\d{2})(?:/(\d{2}|\d{4}))?$")
SHORT_MONTH_DATE_RE = re.compile(rf"^(\d{{2}}) ({MONTHS}) (\d{{4}})$", re.IGNORECASE)


def pick_year(day: int, month: int, period: Optional[tuple]) -> int:
    # statements like the Itaú monthly one print only day and month
    # the year comes from the period, and a period across new year needs both years
    if period is None:
        raise ValueError("date without year needs the statement period")
    start, end = period
    candidates = []
    for year in sorted({start.year, end.year}):
        try:
            candidates.append(date(year, month, day))
        except ValueError:
            continue
    if not candidates:
        raise ValueError("not a valid date")
    inside = [d for d in candidates if start <= d <= end]
    if inside:
        return inside[0].year
    # an opening balance from the day before the period still needs a year
    return min(candidates, key=lambda d: min(abs((d - start).days), abs((d - end).days))).year


def parse_date(text: str, period: Optional[tuple] = None) -> date:
    text = text.strip()
    match = NUMERIC_DATE_RE.match(text)
    if match:
        day, month, year = int(match[1]), int(match[2]), match[3]
        if year is None:
            return date(pick_year(day, month, period), month, day)
        full_year = int(year) + 2000 if len(year) == 2 else int(year)
        return date(full_year, month, day)
    match = SHORT_MONTH_DATE_RE.match(text)
    if match:
        return date(int(match[3]), MONTH_NUMBERS[match[2].upper()], int(match[1]))
    raise ValueError("not a date")


# period

NUMERIC_PERIOD_RE = re.compile(r"(\d{2}/\d{2}/\d{4})\s*(?:a|ate|-)\s*(\d{2}/\d{2}/\d{4})")
WRITTEN_DATE = r"(\d{1,2}) de ([a-z]+) de (\d{4})"
WRITTEN_PERIOD_RE = re.compile(rf"{WRITTEN_DATE}\s*(?:a|ate)\s*{WRITTEN_DATE}")


def find_period(text: str) -> Optional[tuple]:
    # the text is folded first so até and ATÉ look the same
    folded = fold(text)
    match = NUMERIC_PERIOD_RE.search(folded)
    if match:
        start, end = parse_date(match[1]), parse_date(match[2])
    else:
        match = WRITTEN_PERIOD_RE.search(folded)
        if match is None or match[2] not in MONTH_NAMES or match[5] not in MONTH_NAMES:
            return None
        start = date(int(match[3]), MONTH_NAMES[match[2]], int(match[1]))
        end = date(int(match[6]), MONTH_NAMES[match[5]], int(match[4]))
    if start > end:
        return None
    return start, end


# agency and account

# Agência 1234 Conta 5678901-2, Agência: 999-9 Conta: 99999-9 and the Nubank style
# where the label and the number sit on separate lines end up in the first pattern
# because the header lines are joined in reading order before the search
ACCOUNT_RES = [
    re.compile(r"\bagencia:?\s*(\d{3,5}(?:-\d)?)\s*(?:\|\s*)?conta(?: corrente)?:?\s*(\d{4,12}-[\dx])"),
    re.compile(r"\bag\.?\s*(\d{4})\s+cc\.?\s*(\d{4,12}-[\dx])"),
]


@dataclass(frozen=True)
class AccountMatch:
    agency: str
    number: str
    # the matched line with every digit as 9, safe to keep in phase 1
    shape: str


def find_account(text: str) -> Optional[AccountMatch]:
    folded = re.sub(r"\s+", " ", fold(text))
    for pattern in ACCOUNT_RES:
        match = pattern.search(folded)
        if match:
            shape = re.sub(r"\d", "9", match[0])
            return AccountMatch(agency=match[1], number=match[2].upper(), shape=shape)
    return None


def account_shape(text: str) -> Optional[str]:
    # phase 1 only needs to know the format, the numbers are dropped right here
    match = find_account(text)
    return match.shape if match else None


# month of a monthly statement, like "nov 2026" in the Itaú header

MONTH_YEAR_RE = re.compile(rf"\b({MONTHS})\s+(\d{{4}})\b", re.IGNORECASE)


def find_month_period(text: str) -> Optional[tuple]:
    # a monthly statement covers the whole month printed in its header
    match = MONTH_YEAR_RE.search(fold(text))
    if match is None:
        return None
    year, month = int(match[2]), MONTH_NUMBERS[match[1].upper()]
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
