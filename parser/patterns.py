"""Text patterns used to read statements.

Date, money and column title checks are here since T06 needs them to tell
table rows apart from headers. Agency, account, period and Decimal parsing come in T07.
"""
import re
import unicodedata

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
