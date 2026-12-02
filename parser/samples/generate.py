"""Generate the synthetic statement PDFs in parser/samples.

Run with python -m parser.samples.generate

Everything here is invented. The layouts copy only the structure of real statements
(column titles, positions, account line format and metadata), never their content.
"""
import argparse
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pymupdf

SAMPLES_DIR = Path(__file__).resolve().parent

PAGE_WIDTH = 595
PAGE_HEIGHT = 842
FONT = "helv"
FONT_SIZE = 9
SMALL_FONT_SIZE = 6.5


@dataclass(frozen=True)
class Transaction:
    day: date
    description: str
    counterparty: str
    counterparty_id: str
    amount: Decimal


@dataclass
class ItauV1Statement:
    company: str
    company_cnpj: str
    agency: str
    account: str
    opening_day: date
    opening_balance: Decimal
    # one list per business day, in the order they are printed
    days: list = field(default_factory=list)

    def transactions(self):
        return [t for day in self.days for t in day]

    def closing_balance(self) -> Decimal:
        return self.opening_balance + sum((t.amount for t in self.transactions()), Decimal("0"))


def brl(value: Decimal) -> str:
    # brazilian format with dot for thousands and comma for cents
    sign = "-" if value < 0 else ""
    whole, cents = f"{abs(value):.2f}".split(".")
    groups = []
    while len(whole) > 3:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    groups.insert(0, whole)
    return f"{sign}{'.'.join(groups)},{cents}"


def text_width(text: str, size: float = FONT_SIZE) -> float:
    return pymupdf.get_text_length(text, fontname=FONT, fontsize=size)


def wrap(text: str, width: float, size: float = FONT_SIZE) -> list:
    lines, current = [], ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if current and text_width(candidate, size) > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    lines.append(current)
    return lines


# Itaú v1 is the "Lançamentos" export from the internet banking
# positions come from the inspector run on the real layout
ITAU_V1 = {
    "date_x": 35,
    "description_x": 91,
    "description_width": 132,
    "counterparty_x": 230,
    "counterparty_width": 128,
    "counterparty_id_x": 365,
    "value_right": 508,
    "balance_right": 558,
    "row_pitch": 12.5,
    "wrap_pitch": 11,
    "first_page_titles_y": 213,
    "first_page_rows_y": 232,
    "continuation_rows_y": 38,
    "last_baseline": 810,
}

# the bank holidays in november 2026 have no transactions
HOLIDAYS = {date(2026, 11, 2), date(2026, 11, 20)}

# description, counterparty, counterparty id, amount
# a short fixed list repeated over the month keeps the file deterministic without random
TEMPLATES = [
    ("PIX RECEBIDO", "COMERCIO FICTICIO ALFA LTDA", "11.111.111/0001-11", Decimal("850.00")),
    ("PIX ENVIADO", "FORNECEDOR FICTICIO DELTA", "44.444.444/0001-44", Decimal("-560.00")),
    ("TED RECEBIDA", "DISTRIBUIDORA EXEMPLO BETA", "22.222.222/0001-22", Decimal("2300.00")),
    ("PAG BOLETO", "ENERGIA EXEMPLO S.A.", "55.555.555/0001-55", Decimal("-389.90")),
    ("BOLETO RECEBIDO", "MERCADO INVENTADO GAMA", "33.333.333/0001-33", Decimal("412.37")),
    ("DEBITO AUT AGUA", "SANEAMENTO EXEMPLO", "66.666.666/0001-66", Decimal("-142.18")),
    ("PIX RECEBIDO", "JOANA FICTICIA SOUZA", "123.456.789-09", Decimal("120.00")),
    ("PIX ENVIADO", "TRANSPORTES INVENTADOS", "77.777.777/0001-77", Decimal("-980.50")),
    ("RENDIMENTOS APLIC AUT", "", "", Decimal("3.21")),
    ("CARTAO DEBITO POSTO", "POSTO EXEMPLO EPSILON", "88.888.888/0001-88", Decimal("-215.00")),
]

# two equal transactions on the same day, so occurrence has something to count
DUPLICATE = ("PIX ENVIADO", "PADARIA PAO INVENTADO", "99.999.999/0001-99", Decimal("-45.00"))

# long enough to wrap into a second line inside the description column
WRAPPED = (
    "PAGAMENTO DE BOLETO FORNECEDOR DE EMBALAGENS ESPERANCA",
    "EMBALAGENS ESPERANCA LTDA",
    "12.121.212/0001-12",
    Decimal("-1275.40"),
)

# another bank name inside a description, it goes right at the top of page 2
TRAP = ("PIX RECEBIDO nubank.com.br", "CLIENTE INVENTADO ZETA", "13.131.313/0001-13", Decimal("230.00"))


def business_days(start: date, end: date):
    day = start
    while day <= end:
        if day.weekday() < 5 and day not in HOLIDAYS:
            yield day
        day += timedelta(days=1)


def build_itau_v1_data() -> ItauV1Statement:
    statement = ItauV1Statement(
        company="PADARIA FICTICIA DO BAIRRO LTDA",
        company_cnpj="12.345.678/0001-90",
        agency="1234",
        account="5678901-2",
        opening_day=date(2026, 10, 30),
        opening_balance=Decimal("15000.00"),
    )
    for n, day in enumerate(business_days(date(2026, 11, 3), date(2026, 11, 30))):
        count = 4 + n % 3
        items = [TEMPLATES[(n * 3 + j) % len(TEMPLATES)] for j in range(count)]
        if n == 2:
            items += [DUPLICATE, DUPLICATE]
        if n == 6:
            items.insert(1, WRAPPED)
        statement.days.append([Transaction(day, *item) for item in items])
    return statement


def itau_v1_rows(statement: ItauV1Statement):
    # each row is what gets printed in one table line, a wrapped description takes more height
    rows = [("opening", statement.opening_day, statement.opening_balance)]
    balance = statement.opening_balance
    for day_index, day in enumerate(statement.days):
        for item_index, t in enumerate(day):
            rows.append(("transaction", t, (day_index, item_index)))
            balance += t.amount
        rows.append(("day_balance", day[0].day, balance))
    return rows


def row_height(row) -> float:
    if row[0] != "transaction":
        return ITAU_V1["row_pitch"]
    lines = wrap(row[1].description, ITAU_V1["description_width"])
    return ITAU_V1["row_pitch"] + ITAU_V1["wrap_pitch"] * (len(lines) - 1)


def paginate(rows):
    pages, current = [], []
    y = ITAU_V1["first_page_rows_y"]
    for row in rows:
        height = row_height(row)
        if y + height - ITAU_V1["row_pitch"] > ITAU_V1["last_baseline"]:
            pages.append(current)
            current = []
            y = ITAU_V1["continuation_rows_y"]
        current.append((y, row))
        y += height
    pages.append(current)
    return pages


def place_trap(statement: ItauV1Statement):
    # find what would open page 2 and put the trap right before it, on the same day
    pages = paginate(itau_v1_rows(statement))
    _, first = pages[1][0]
    if first[0] == "transaction":
        day_index, item_index = first[2]
    else:
        day_index = next(i for i, d in enumerate(statement.days) if d[0].day == first[1])
        item_index = len(statement.days[day_index])
    day = statement.days[day_index][0].day
    statement.days[day_index].insert(item_index, Transaction(day, *TRAP))


def draw_right(page, right: float, y: float, text: str, size: float = FONT_SIZE):
    page.insert_text((right - text_width(text, size), y), text, fontname=FONT, fontsize=size)


def draw_left(page, x: float, y: float, text: str, size: float = FONT_SIZE):
    page.insert_text((x, y), text, fontname=FONT, fontsize=size)


def draw_first_page_header(page, statement: ItauV1Statement):
    # the real header has the customer and the account on one line, the logo is an image
    draw_left(page, 34, 93, statement.company)
    draw_left(page, 34 + text_width(statement.company) + 4, 93, f"CNPJ {statement.company_cnpj}")
    draw_left(page, 436, 93, "Agência")
    draw_left(page, 470, 93, f"{statement.agency} Conta {statement.account}")
    draw_left(page, 34, 170, "Lançamentos", size=10.5)
    c = ITAU_V1
    y = c["first_page_titles_y"]
    draw_left(page, c["date_x"], y, "Data")
    draw_left(page, c["description_x"], y, "Lançamentos")
    draw_left(page, c["counterparty_x"], y, "Razão Social")
    draw_left(page, c["counterparty_id_x"], y, "CNPJ/CPF")
    draw_right(page, c["value_right"], y, "Valor (R$)")
    draw_right(page, c["balance_right"], y, "Saldo (R$)")


def draw_row(page, y: float, row):
    c = ITAU_V1
    kind = row[0]
    if kind == "opening":
        draw_left(page, c["date_x"], y, row[1].strftime("%d/%m/%Y"))
        draw_left(page, c["description_x"], y, "SALDO ANTERIOR")
        draw_right(page, c["balance_right"], y, brl(row[2]))
    elif kind == "day_balance":
        draw_left(page, c["date_x"], y, row[1].strftime("%d/%m/%Y"))
        draw_left(page, c["description_x"], y, "SALDO TOTAL DISPONÍVEL DIA")
        draw_right(page, c["balance_right"], y, brl(row[2]))
    else:
        t = row[1]
        draw_left(page, c["date_x"], y, t.day.strftime("%d/%m/%Y"))
        for n, line in enumerate(wrap(t.description, c["description_width"])):
            draw_left(page, c["description_x"], y + n * c["wrap_pitch"], line)
        if t.counterparty:
            draw_left(page, c["counterparty_x"], y, wrap(t.counterparty, c["counterparty_width"])[0])
            draw_left(page, c["counterparty_id_x"], y, t.counterparty_id)
        draw_right(page, c["value_right"], y, brl(t.amount))


def draw_closing_block(page, y: float):
    # fixed text at the end of the last page, the phone numbers are fake
    lines = [
        (9, "Os saldos acima são baseados nas informações disponíveis até este momento."),
        (9, "Próximos lançamentos"),
        (SMALL_FONT_SIZE, "Atualizado em 01/12/2026 10:00:00"),
        (SMALL_FONT_SIZE, "Em caso de dúvidas, fale com a Central no 4000 0000 (capitais e regiões metropolitanas) "
                          "ou 0800 000 0000 (demais localidades). Reclamações, informações e cancelamentos: SAC 0800 000 0001."),
        (SMALL_FONT_SIZE, "Ouvidoria: 0800 000 0002, em dias úteis das 9h às 18h. Deficiente auditivo/fala: 0800 000 0003"),
    ]
    for size, text in lines:
        # long service lines wrap inside the table width like in the real export
        for part in wrap(text, ITAU_V1["balance_right"] - 34, size):
            y += 13 if size == 9 else 8
            draw_left(page, 34, y, part, size=size)


def render_itau_v1(statement: ItauV1Statement) -> bytes:
    doc = pymupdf.open()
    pages = paginate(itau_v1_rows(statement))
    for n, rows in enumerate(pages):
        page = doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        if n == 0:
            draw_first_page_header(page, statement)
        for y, row in rows:
            draw_row(page, y, row)
        if n == len(pages) - 1:
            draw_closing_block(page, rows[-1][0] + 14)
    # fixed dates and no new file id so the bytes never change between runs
    doc.set_metadata({
        "producer": "openhtmltopdf.com",
        "creator": "",
        "title": "Lançamentos",
        "author": "",
        "subject": "",
        "keywords": "",
        "creationDate": "D:20261201100000Z",
        "modDate": "",
    })
    data = doc.tobytes(garbage=4, deflate=True, no_new_id=True)
    doc.close()
    return data


def itau_v1() -> ItauV1Statement:
    statement = build_itau_v1_data()
    place_trap(statement)
    return statement


SAMPLES = {
    "itau_v1.pdf": lambda: render_itau_v1(itau_v1()),
}


def write_samples(out_dir: Path = SAMPLES_DIR) -> list:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, build in SAMPLES.items():
        path = out_dir / name
        path.write_bytes(build())
        written.append(path)
    return written


def main(argv=None) -> int:
    arg_parser = argparse.ArgumentParser(
        prog="python -m parser.samples.generate",
        description="Write the synthetic statement PDFs.",
    )
    arg_parser.add_argument("--out", type=Path, default=SAMPLES_DIR, help="folder for the generated files")
    args = arg_parser.parse_args(argv)
    for path in write_samples(args.out):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
