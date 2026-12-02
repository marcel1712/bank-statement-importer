"""Generate the synthetic statement PDFs in parser/samples.

Run with python -m parser.samples.generate

Everything here is invented. The layouts copy only the structure of real statements
(column titles, positions, account line format and metadata), never their content.
"""
import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional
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
    period_start: date = date(2026, 11, 1)
    period_end: date = date(2026, 11, 30)
    # the overdraft limit only shows up in the summary block, the profile never reads it
    credit_limit: Decimal = Decimal("5000.00")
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


def text_width(text: str, size: float = FONT_SIZE, font: str = FONT) -> float:
    return pymupdf.get_text_length(text, fontname=font, fontsize=size)


def wrap(text: str, width: float, size: float = FONT_SIZE, font: str = FONT) -> list:
    lines, current = [], ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if current and text_width(candidate, size, font) > width:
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
        # the date sits in the middle of the row, so a two line description has a line above and below it
        current.append((y + (height - ITAU_V1["row_pitch"]) / 2, row))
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


def draw_right(page, right: float, y: float, text: str, size: float = FONT_SIZE, font: str = FONT):
    page.insert_text((right - text_width(text, size, font), y), text, fontname=font, fontsize=size)


def draw_left(page, x: float, y: float, text: str, size: float = FONT_SIZE, font: str = FONT):
    page.insert_text((x, y), text, fontname=font, fontsize=size)


def finish(doc, producer: str, creator: str = "", title: str = "") -> bytes:
    # fixed dates and no new file id so the bytes never change between runs
    doc.set_metadata({
        "producer": producer,
        "creator": creator,
        "title": title,
        "author": "",
        "subject": "",
        "keywords": "",
        "creationDate": "D:20261201100000Z",
        "modDate": "",
    })
    data = doc.tobytes(garbage=4, deflate=True, no_new_id=True)
    doc.close()
    return data


def draw_first_page_header(page, statement: ItauV1Statement):
    # the real header has the customer and the account on one line, the logo is an image
    draw_left(page, 34, 93, statement.company)
    draw_left(page, 34 + text_width(statement.company) + 4, 93, f"CNPJ {statement.company_cnpj}")
    draw_left(page, 436, 93, "Agência")
    draw_left(page, 470, 93, f"{statement.agency} Conta {statement.account}")
    # summary block with balance and limit, it has customer values and stays outside every profile region
    closing = statement.closing_balance()
    summary = [
        (35, "Saldo total", brl(closing)),
        (160, "Limite da conta", brl(statement.credit_limit)),
        (300, "Limite utilizado", brl(Decimal("0"))),
        (440, "Disponível", brl(closing + statement.credit_limit)),
    ]
    for x, label, value in summary:
        draw_left(page, x, 128, label)
        draw_left(page, x, 148, f"R$ {value}", size=10.5)
    period = f"{statement.period_start:%d/%m/%Y} até {statement.period_end:%d/%m/%Y}"
    draw_left(page, 34, 187, f"Lançamentos do período: {period}", size=10.5)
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
        lines = wrap(t.description, c["description_width"])
        for n, line in enumerate(lines):
            offset = (n - (len(lines) - 1) / 2) * c["wrap_pitch"]
            draw_left(page, c["description_x"], y + offset, line)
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
    return finish(doc, producer="openhtmltopdf.com", title="Lançamentos")


def itau_v1() -> ItauV1Statement:
    statement = build_itau_v1_data()
    place_trap(statement)
    return statement


# Nubank v1, only what the identification needs
# the header moves 6 points between page 1 and the others, like in the real file
NUBANK_V1 = {
    "right": 538,
    "value_right": 535,
    "date_x": 57,
    "type_x": 120,
    "description_x": 260,
    "row_pitch": 14,
    "first_page_rows_y": 330,
    "continuation_rows_y": 118,
    "last_baseline": 740,
}

BOLD = "hebo"


@dataclass(frozen=True)
class NubankEntry:
    kind: str
    type: str
    description: str
    amount: Decimal


@dataclass
class NubankDay:
    day: date
    entries_in: list
    entries_out: list


NUBANK_IN = [
    ("Transferência recebida pelo Pix", "LOJA FICTICIA KAPPA - 11.222.333/0001-44", Decimal("1250.00")),
    ("Transferência Recebida", "DISTRIBUIDORA EXEMPLO BETA - 22.222.222/0001-22", Decimal("640.30")),
    ("Resgate RDB", "Resgate de aplicação", Decimal("300.00")),
]
NUBANK_OUT = [
    ("Transferência enviada pelo Pix", "FORNECEDOR FICTICIO DELTA - 44.444.444/0001-44", Decimal("480.00")),
    ("Pagamento de boleto efetuado", "ENERGIA EXEMPLO S.A.", Decimal("215.75")),
    ("Compra no débito", "MERCADO INVENTADO GAMA", Decimal("89.90")),
]

# the trap, an Itaú address written by whoever made the pix
NUBANK_TRAP = ("Transferência enviada pelo Pix", "PIX itau.com.br/empresas", Decimal("150.00"))


def build_nubank_v1_data() -> list:
    days = []
    for n, day in enumerate(list(business_days(date(2026, 11, 3), date(2026, 11, 30)))[:8]):
        ins = [NubankEntry("in", *NUBANK_IN[(n + j) % len(NUBANK_IN)]) for j in range(1 + n % 2)]
        outs = [NubankEntry("out", *NUBANK_OUT[(n + j) % len(NUBANK_OUT)]) for j in range(2)]
        if n == 1:
            # the first trap sits in the middle of page 1
            outs.insert(1, NubankEntry("out", *NUBANK_TRAP))
        days.append(NubankDay(day, ins, outs))
    return days


def nubank_rows(days: list):
    rows = []
    for day_index, d in enumerate(days):
        groups = [("in", d.entries_in), ("out", d.entries_out)]
        shown_date = False
        for kind, entries in groups:
            if not entries:
                continue
            rows.append(("group", d, kind, not shown_date))
            shown_date = True
            for entry_index, entry in enumerate(entries):
                rows.append(("item", entry, (day_index, kind, entry_index)))
    return rows


def nubank_paginate(rows):
    c = NUBANK_V1
    pages, current, y = [], [], c["first_page_rows_y"]
    for row in rows:
        if y > c["last_baseline"]:
            pages.append(current)
            current, y = [], c["continuation_rows_y"]
        current.append((y, row))
        y += c["row_pitch"]
    pages.append(current)
    return pages


def place_nubank_trap(days: list):
    # the second trap opens page 2, inside the top 15 percent of the page
    rows = nubank_rows(days)
    pages = nubank_paginate(rows)
    _, first = pages[1][0]
    if first[0] == "item":
        day_index, kind, entry_index = first[2]
    else:
        # a group header would open the page, so the trap closes the group before it
        _, previous = pages[0][-1]
        if previous[0] == "item":
            day_index, kind, entry_index = previous[2]
            entry_index += 1
        else:
            day_index = days.index(previous[1])
            kind, entry_index = previous[2], 0
    group = days[day_index].entries_in if kind == "in" else days[day_index].entries_out
    # the type has to match the group it lands in
    entry_type = "Transferência recebida pelo Pix" if kind == "in" else NUBANK_TRAP[0]
    group.insert(entry_index, NubankEntry(kind, entry_type, *NUBANK_TRAP[1:]))


def nubank_v1() -> list:
    days = build_nubank_v1_data()
    place_nubank_trap(days)
    return days


def draw_nubank_header(page, page_index: int):
    c = NUBANK_V1
    y = 67 if page_index == 0 else 61
    draw_right(page, c["right"], y, "PADARIA FICTICIA DO BAIRRO LTDA", font=BOLD)
    draw_left(page, 323, y + 12, "CNPJ", font=BOLD)
    draw_left(page, 350, y + 12, "12.345.678/0001-90")
    draw_left(page, 442, y + 12, "Agência", font=BOLD)
    draw_left(page, 482, y + 12, "0001")
    draw_left(page, 508, y + 12, "Conta", font=BOLD)
    draw_right(page, c["right"], y + 25, "123456789-0")


def draw_nubank_summary(page, days: list):
    c = NUBANK_V1
    total_in = sum((e.amount for d in days for e in d.entries_in), Decimal("0"))
    total_out = sum((e.amount for d in days for e in d.entries_out), Decimal("0"))
    opening = Decimal("8000.00")
    draw_left(page, c["date_x"], 130, "01 DE NOVEMBRO DE 2026 a 30 DE NOVEMBRO DE 2026", font=BOLD)
    draw_right(page, c["right"], 130, "VALORES EM R$", size=7)
    lines = [
        ("Saldo inicial", brl(opening)),
        ("Rendimento líquido", "+ 0,00"),
        ("Total de entradas", f"+ {brl(total_in)}"),
        ("Total de saídas", f"- {brl(total_out)}"),
        ("Saldo final do período", brl(opening + total_in - total_out)),
    ]
    for n, (label, value) in enumerate(lines):
        y = 170 + n * 16
        draw_left(page, c["date_x"], y, label, size=8)
        draw_right(page, c["right"], y, value, size=8)
    draw_left(page, c["date_x"], 300, "Movimentações", size=14, font=BOLD)


def draw_nubank_row(page, y: float, row):
    c = NUBANK_V1
    if row[0] == "group":
        _, d, kind, show_date = row
        entries = d.entries_in if kind == "in" else d.entries_out
        total = sum((e.amount for e in entries), Decimal("0"))
        if show_date:
            months = ["JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"]
            draw_left(page, c["date_x"], y, f"{d.day.day:02d} {months[d.day.month - 1]} {d.day.year}", font=BOLD)
        label = "Total de entradas" if kind == "in" else "Total de saídas"
        sign = "+" if kind == "in" else "-"
        draw_left(page, c["type_x"], y, label, font=BOLD)
        draw_right(page, c["value_right"], y, f"{sign} {brl(total)}", font=BOLD)
    else:
        entry = row[1]
        draw_left(page, c["type_x"], y, entry.type, size=8)
        draw_left(page, c["description_x"], y, entry.description, size=8)
        draw_right(page, c["value_right"], y, brl(entry.amount), size=8)


def render_nubank_v1(days: list) -> bytes:
    doc = pymupdf.open()
    pages = nubank_paginate(nubank_rows(days))
    for n, rows in enumerate(pages):
        page = doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        draw_nubank_header(page, n)
        if n == 0:
            draw_nubank_summary(page, days)
            # in the real file the contact footer shows up only on page 1
            draw_left(page, 57, 766, "Ouvidoria: 0800 000 0004 | ouvidoria@nubank.com.br "
                                     "(Atendimento das 8h às 20h em dias úteis)", size=7)
            draw_left(page, 109, 785, "Extrato gerado dia 01 de dezembro de 2026 às 10:00", size=7)
            draw_right(page, NUBANK_V1["right"], 786, f"1 de {len(pages)}", size=8)
        for y, row in rows:
            draw_nubank_row(page, y, row)
        if n == len(pages) - 1:
            draw_left(page, 57, rows[-1][0] + 30, "O saldo líquido corresponde ao total de entradas e rendimentos "
                                                  "em conta, menos as movimentações de saída até a data informada.", size=7)
    return finish(doc, producer="openhtmltopdf.com")


# Itaú v2 is the monthly statement, positions measured on the real layout
# only the first row of a day has a date, credits and debits have their own columns,
# and accounts with automatic investment print the investment balance every day


@dataclass(frozen=True)
class ItauV2Row:
    kind: str
    # the date printed on the row, None when the row takes the date of the row above
    printed: Optional[date]
    description: str
    credit: Optional[Decimal] = None
    debit: Optional[Decimal] = None
    balance: Optional[Decimal] = None


@dataclass
class ItauV2Statement:
    agency: str = "1234"
    account: str = "56789-0"
    month: date = date(2026, 11, 1)
    period_end: date = date(2026, 11, 30)
    opening: Decimal = Decimal("1000.00")
    investment_before: Decimal = Decimal("5000.00")
    rows: list = field(default_factory=list)

    def transactions(self):
        # each transaction with the date it really has, printed or taken from the row above
        current = None
        result = []
        for row in self.rows:
            current = row.printed or current
            if row.kind == "transaction":
                result.append((current, row))
        return result

    def cc_closing(self) -> Decimal:
        return next(r.balance for r in self.rows if r.kind == "closing")


ITAU_V2 = {
    "date_x": 150,
    "description_x": 208,
    "credit_right": 396,
    "debit_right": 456,
    "balance_right": 549,
    "size": 7.7,
    "first_page_titles_y": 594,
    "continuation_titles_y": 92,
}


def itau_v2() -> ItauV2Statement:
    statement = ItauV2Statement()
    opening_day = date(2026, 10, 30)
    first_day = date(2026, 11, 3)
    debit = Decimal("150.00")
    credits = [Decimal("2300.00"), Decimal("850.00")]
    cc_after = statement.opening - debit + sum(credits)
    # the bank moves the whole account balance into the investment the same day
    investment_after = statement.investment_before + cc_after
    rows = [
        ItauV2Row("opening", opening_day, "Saldo anterior", balance=statement.opening),
        ItauV2Row("investment", opening_day, "SALDO APLIC AUT MAIS", balance=statement.investment_before),
        # a date inside the description must not start a row
        ItauV2Row("transaction", first_day, "PAG BOLETO ENERGIA 03/11", debit=debit),
        ItauV2Row("transaction", None, "TED RECEBIDA DISTRIB BETA", credit=credits[0]),
        ItauV2Row("transaction", None, "PIX TRANSF COMERCIO ALFA", credit=credits[1], balance=cc_after),
        ItauV2Row("investment", None, "SALDO APLIC AUT MAIS", balance=investment_after),
    ]
    for day in business_days(date(2026, 11, 4), statement.period_end):
        rows.append(ItauV2Row("investment", day, "SALDO APLIC AUT MAIS", balance=investment_after))
    rows.append(ItauV2Row("closing", None, "Saldo em C/C", balance=Decimal("0.00")))
    rows.append(ItauV2Row("final", None, "Saldo final", balance=investment_after))
    statement.rows = rows
    return statement


def itau_v2_pages(statement: ItauV2Statement) -> list:
    # page 1 has room for the first rows, the rest goes to page 2 like in the real file
    first_page = [(611, 0), (635, 1), (660, 2), (669, 3), (679, 4), (688, 5)]
    first_page += [(712 + 24 * n, 6 + n) for n in range(4)]
    taken = len(first_page)
    rest = [i for i in range(taken, len(statement.rows))]
    second_page = []
    y = 109
    for index in rest:
        kind = statement.rows[index].kind
        if kind in ("closing", "final"):
            y = 445 if kind == "closing" else 455
        second_page.append((y, index))
        y += 24
    return [first_page, second_page]


def draw_itau_v2_header(page, page_index: int, page_count: int, statement: ItauV2Statement):
    # Helvetica is wider than the real condensed font, so it starts further left
    # to keep the same gap to the account text, otherwise both become one line
    draw_left(page, 392, 79, "extrato mensal", size=7.7, font=BOLD)
    month = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"][statement.month.month - 1]
    draw_left(page, 466, 79, f"ag {statement.agency} cc {statement.account} {month} {statement.month.year} "
                             f"{page_index + 1:03d}|{page_count:03d}", size=6)
    # control line printed at the bottom of every page of the real statement
    draw_left(page, 388, 830, "000123 B123A 01/12/2026 XPTO G1234 I1234567", size=6)


def draw_itau_v2_titles(page, y: float):
    c = ITAU_V2
    size = c["size"]
    draw_left(page, c["date_x"], y, "data", size=size, font=BOLD)
    draw_left(page, c["description_x"], y, "descrição", size=size, font=BOLD)
    draw_right(page, c["credit_right"], y, "entradas R$", size=size, font=BOLD)
    draw_right(page, c["debit_right"], y, "saídas R$", size=size, font=BOLD)
    draw_right(page, c["balance_right"], y, "saldo R$", size=size, font=BOLD)
    draw_right(page, c["credit_right"] - 6, y + 7, "(créditos)", size=size)
    draw_right(page, c["debit_right"], y + 7, "(débitos)", size=size)


def draw_itau_v2_row(page, y: float, row: ItauV2Row):
    c = ITAU_V2
    size = c["size"]
    if row.printed is not None:
        draw_left(page, c["date_x"], y, row.printed.strftime("%d/%m"), size=size)
    draw_left(page, c["description_x"], y, row.description, size=size)
    if row.credit is not None:
        draw_right(page, c["credit_right"], y, brl(row.credit), size=size)
    if row.debit is not None:
        draw_right(page, c["debit_right"], y, brl(row.debit), size=size)
    if row.balance is not None:
        draw_right(page, c["balance_right"], y, brl(row.balance), size=size)


def draw_itau_v2_first_page_top(page, statement: ItauV2Statement):
    # customer block and summary, they hold names and values and stay outside every profile region
    for n, text in enumerate(["PADARIA FICTICIA DO BAIRRO LTDA", "RUA INVENTADA 123 SALA 4", "01234-567 SAO PAULO SP"]):
        draw_left(page, 122, 140 + 12 * n, text, size=7.7)
    draw_left(page, 48, 290, "nov 2026", size=7.7, font=BOLD)
    draw_left(page, 288, 290, f"PADARIA FICTICIA conta {statement.account} agência {statement.agency}", size=7.7)
    draw_left(page, 58, 333, "01. Conta Corrente e Aplic Aut Mais", size=7.7, font=BOLD)
    draw_left(page, 411, 330, "saldo em 30/10/26", size=7.7)
    draw_left(page, 491, 330, "saldo em 30/11/26", size=7.7)
    draw_left(page, 430, 340, f"R$ {brl(statement.opening + statement.investment_before)}", size=7.7)
    draw_left(page, 510, 340, f"R$ {brl(statement.cc_closing() + statement.rows[-1].balance)}", size=7.7)
    draw_left(page, 148, 511, "total entradas", size=7.7)
    draw_left(page, 231, 511, "total saídas", size=7.7)
    draw_left(page, 158, 529, "R$ 3.150,00", size=7.7)
    draw_left(page, 233, 529, "R$ 150,00", size=7.7)
    draw_left(page, 56, 572, "Conta Corrente | Movimentação", size=7.7, font=BOLD)
    # the legend sits at the left of the table, on the same heights as the rows
    legend = [
        (592, "A = agendamento"), (601, "B = bloqueio"), (622, "C = crédito a compensar"),
        (632, "D = débito a compensar"), (643, "P = aplicação programada"), (653, "S = poupança"),
        (660, "Para demais siglas consulte as"), (669, "notas no final do extrato"),
    ]
    for y, text in legend:
        draw_left(page, 56, y, text, size=6)


def draw_itau_v2_after_table(page):
    # other sections come right after Saldo final, they have money in the same columns
    draw_left(page, 210, 493, "Lançamentos futuros", size=7.7, font=BOLD)
    draw_right(page, 398, 493, "entrada R$", size=7.7, font=BOLD)
    draw_right(page, 461, 493, "saída R$", size=7.7, font=BOLD)
    draw_left(page, 256, 615, "saldo em", size=7.7)
    draw_left(page, 326, 615, "valor da", size=7.7)
    draw_left(page, 378, 615, "rendimentos", size=7.7)
    draw_left(page, 528, 615, "saldo em", size=7.7)
    draw_left(page, 158, 625, "histórico", size=7.7)
    draw_left(page, 157, 664, "(1) Rendimentos creditados no mês", size=7.7)
    draw_left(page, 58, 740, "total", size=7.7, font=BOLD)
    for x, value in [(147, "12,34"), (210, "9.000,00"), (289, "12,34"), (346, "0,00"), (403, "12,34"), (474, "9.012,34")]:
        draw_left(page, x, 740, value, size=7.7)


def render_itau_v2() -> bytes:
    statement = itau_v2()
    doc = pymupdf.open()
    pages = itau_v2_pages(statement)
    page_count = len(pages) + 1
    for n, placed in enumerate(pages):
        page = doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        draw_itau_v2_header(page, n, page_count, statement)
        if n == 0:
            draw_itau_v2_first_page_top(page, statement)
            draw_itau_v2_titles(page, ITAU_V2["first_page_titles_y"])
            draw_left(page, 58, 830, "Extrato disponível na Internet > Conta Corrente > Extrato Mensal", size=6)
        else:
            draw_itau_v2_titles(page, ITAU_V2["continuation_titles_y"])
        for y, index in placed:
            draw_itau_v2_row(page, y, statement.rows[index])
        if n == len(pages) - 1:
            draw_itau_v2_after_table(page)
    # the overdraft section has its own page and no transactions
    page = doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
    draw_itau_v2_header(page, page_count - 1, page_count, statement)
    draw_left(page, 59, 94, "Conta Corrente | Cheque Especial", size=7.7, font=BOLD)
    draw_left(page, 59, 185, "Taxa de juros mensal", size=7.7)
    draw_right(page, 308, 185, "8,00%", size=7.7)
    draw_left(page, 59, 195, "Taxa de juros anual", size=7.7)
    draw_right(page, 308, 195, "151,82%", size=7.7)
    return finish(doc, producer="PDF Export", creator="eStatements")


def render_unknown_bank_doc():
    # a bank that has no detector, in the style of the study sample
    doc = pymupdf.open()
    page = doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
    draw_left(page, 165, 40, "Banco Exemplo S.A.", size=16, font=BOLD)
    draw_left(page, 165, 55, "Extrato de Conta Corrente", size=10)
    draw_left(page, 30, 120, "Agência: 0001 Conta: 12345-6", font=BOLD)
    draw_left(page, 450, 120, "Período: 01/11/2026 a 30/11/2026", font=BOLD)
    titles = [(35, "Data"), (90, "Histórico"), (300, "Documento")]
    for x, title in titles:
        draw_left(page, x, 175, title, font=BOLD)
    draw_right(page, 440, 175, "Valor", font=BOLD)
    draw_right(page, 520, 175, "Saldo", font=BOLD)
    rows = [
        ("03/11/2026", "PIX RECEBIDO CLIENTE EXEMPLO", "000101", Decimal("350.50")),
        ("05/11/2026", "PAGAMENTO FORNECEDOR EXEMPLO", "000102", Decimal("-120.00")),
        ("10/11/2026", "TARIFA MENSAL", "000103", Decimal("-19.90")),
    ]
    balance = Decimal("1000.00")
    for n, (day, description, document, amount) in enumerate(rows):
        y = 195 + n * 14
        balance += amount
        draw_left(page, 35, y, day)
        draw_left(page, 90, y, description)
        draw_left(page, 300, y, document)
        draw_right(page, 440, y, brl(amount))
        draw_right(page, 520, y, brl(balance))
    draw_left(page, 30, 795, "Banco Exemplo S.A. | CNPJ 00.000.000/0001-00 | SAC 0800 000 0009", size=7)
    return doc


def render_unknown_bank() -> bytes:
    return finish(render_unknown_bank_doc(), producer="ExemploStatementEngine 1.0")


def render_ambiguous() -> bytes:
    # only weak evidence. a producer shared by two banks and both names inside descriptions
    doc = pymupdf.open()
    page = doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
    draw_left(page, 40, 60, "Extrato", size=12, font=BOLD)
    rows = [
        ("03/11/2026", "PIX RECEBIDO itau.com.br", Decimal("200.00")),
        ("04/11/2026", "PIX ENVIADO nubank.com.br", Decimal("-80.00")),
        ("05/11/2026", "TRANSFERENCIA itau unibanco", Decimal("-35.00")),
        ("06/11/2026", "PAGAMENTO nubank", Decimal("-12.50")),
    ]
    for n, (day, description, amount) in enumerate(rows):
        y = 300 + n * 14
        draw_left(page, 40, y, day)
        draw_left(page, 110, y, description)
        draw_right(page, 520, y, brl(amount))
    return finish(doc, producer="openhtmltopdf.com")


def render_scanned() -> bytes:
    # a scanned statement is just a picture of the page, there is no text layer at all
    source = render_unknown_bank_doc()
    pix = source[0].get_pixmap(dpi=50, colorspace=pymupdf.csGRAY)
    image = pix.tobytes("png")
    source.close()
    doc = pymupdf.open()
    page = doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
    page.insert_image(page.rect, stream=image)
    return finish(doc, producer="Scanner Ficticio 2.0")


ENCRYPTED_PASSWORD = "senha-ficticia"


def render_encrypted() -> bytes:
    doc = render_unknown_bank_doc()
    doc.set_metadata({"producer": "ExemploStatementEngine 1.0", "creationDate": "D:20261201100000Z"})
    data = doc.tobytes(
        garbage=4,
        deflate=True,
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw=ENCRYPTED_PASSWORD,
        owner_pw=ENCRYPTED_PASSWORD,
    )
    doc.close()
    return data


def render_invalid() -> bytes:
    return b"this is not a pdf, it is a plain text file used to test invalid_pdf\n"


# Banco do Brasil, only enough of each layout for the identification
BB_ROWS = [
    ("03/11/2026", "0001", "13105", "Pix - Recebido", "000101", Decimal("350.50")),
    ("05/11/2026", "0001", "13113", "Pix - Enviado", "000102", Decimal("-120.00")),
    ("10/11/2026", "0000", "14020", "Pagamento de Boleto", "000103", Decimal("-89.90")),
    ("12/11/2026", "0001", "13105", "Pix - Recebido", "000104", Decimal("1200.00")),
    ("18/11/2026", "0000", "14175", "Tarifa Pacote de Serviços", "000105", Decimal("-19.90")),
]


def render_bb_v1() -> bytes:
    # the "Consultas" statement of the internet banking printed from Chrome
    # the browser prints the page title Banco do Brasil at the top of every page
    doc = pymupdf.open()
    balance = Decimal("2000.00")
    rows = list(BB_ROWS)
    chunks = [rows[:3], rows[3:]]
    for n, chunk in enumerate(chunks):
        page = doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        draw_left(page, 24, 22, "01/12/2026, 10:00", size=7.5)
        draw_left(page, 317, 22, "Banco do Brasil", size=7.5)
        draw_right(page, 571, 825, f"{n + 1}/{len(chunks)}", size=8)
        if n == 0:
            draw_left(page, 121, 78, "Consultas - Extrato de conta corrente", size=10, font=BOLD)
            draw_left(page, 48, 112, "Cliente - Conta atual", size=7.5)
            draw_left(page, 48, 130, "Agência 1234-5 Conta corrente 12345-6 PADARIA FICTICIA DO BAIRRO LTDA", size=7.5)
            y = 209
            titles = [(60, "Dt. balancete"), (115, "Dt. movimento"), (175, "Ag. origem"), (220, "Lote"),
                      (250, "Histórico"), (390, "Documento")]
            for x, title in titles:
                draw_left(page, x, y, title, size=7.5, font=BOLD)
            draw_right(page, 500, y, "Valor R$", size=7.5, font=BOLD)
            draw_right(page, 550, y, "Saldo", size=7.5, font=BOLD)
            y = 228
        else:
            y = 60
        for day, agency, batch, history, document, amount in chunk:
            balance += amount
            draw_left(page, 60, y, day, size=7.5)
            draw_left(page, 175, y, agency, size=7.5)
            draw_left(page, 220, y, batch, size=7.5)
            draw_left(page, 250, y, history, size=7.5)
            draw_left(page, 390, y, document, size=7.5)
            sign = "D" if amount < 0 else "C"
            draw_right(page, 500, y, f"{brl(abs(amount))} {sign}", size=7.5)
            y += 14
        if n == len(chunks) - 1:
            draw_left(page, 250, y + 6, "S A L D O", size=7.5, font=BOLD)
            draw_right(page, 550, y + 6, f"{brl(balance)} C", size=7.5, font=BOLD)
    return finish(
        doc,
        producer="Skia/PDF m120",
        creator="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36",
        title="Banco do Brasil",
    )


def render_bb_v2() -> bytes:
    # the PDFium layout, a header repeated on every page and no bank name as text
    doc = pymupdf.open()
    rows = list(BB_ROWS)
    chunks = [rows[:3], rows[3:]]
    balance = Decimal("2000.00")
    for n, chunk in enumerate(chunks):
        page = doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        draw_left(page, 70, 31, "Extrato de Conta Corrente", size=11)
        draw_left(page, 71, 53, "Cliente PADARIA FICTICIA DO BAIRRO LTDA", size=10)
        draw_left(page, 220, 74, "Agência: 123-4 Conta: 12345-6", size=10)
        draw_left(page, 30, 95, "Lançamentos", size=10)
        y = 110
        for x, title in [(30, "Dia"), (91, "Lote"), (152, "Documento"), (266, "Histórico")]:
            draw_left(page, x, y, title, size=10)
        draw_right(page, 570, y, "Valor", size=10)
        y = 130
        for day, agency, batch, history, document, amount in chunk:
            balance += amount
            draw_left(page, 30, y, day)
            draw_left(page, 91, y, batch)
            draw_left(page, 152, y, document)
            draw_left(page, 266, y, history)
            sign = "(-)" if amount < 0 else "(+)"
            draw_right(page, 570, y, f"{brl(abs(amount))} {sign}")
            draw_left(page, 266, y + 13, "Saldo do dia")
            draw_right(page, 570, y + 13, f"{brl(balance)} (+)")
            y += 32
    return finish(doc, producer="PDFium", creator="PDFium")


SAMPLES = {
    "itau_v1.pdf": lambda: render_itau_v1(itau_v1()),
    "itau_v2.pdf": render_itau_v2,
    "nubank_v1.pdf": lambda: render_nubank_v1(nubank_v1()),
    "unknown_bank.pdf": render_unknown_bank,
    "ambiguous.pdf": render_ambiguous,
    "scanned.pdf": render_scanned,
    "encrypted.pdf": render_encrypted,
    "invalid.pdf": render_invalid,
    "bb_v1.pdf": render_bb_v1,
    "bb_v2.pdf": render_bb_v2,
}

# encryption picks a random IV every time, so this file is only written when missing
# otherwise every run of the generator would show a changed file in git
WRITE_ONCE = {"encrypted.pdf"}


def write_samples(out_dir: Path = SAMPLES_DIR) -> list:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, build in SAMPLES.items():
        path = out_dir / name
        if name in WRITE_ONCE and path.exists():
            continue
        path.write_bytes(build())
        written.append(path)
    return written


# golden files
# the expected json is built from what the generator wrote, never from the parser output
# otherwise the test would only check that the parser agrees with itself
# scores and messages are written here by hand, a change in a weight has to update them on purpose

SCHEMA_VERSION = "1.0"
PARSER_VERSION = "0.1.0"

MESSAGE_UNKNOWN_BANK = "bank could not be identified with a clear margin"
MESSAGE_NO_PROFILE = "no extraction profile for this bank and layout version"
MESSAGE_NO_TEXT = "pdf has no text layer, it is probably scanned"
MESSAGE_ENCRYPTED = "pdf is protected by a password"
MESSAGE_INVALID = "file is not a readable pdf"


def expected_base(status_code: str, pdf: bytes, pages: int, message=None, bank=None) -> dict:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "parserVersion": PARSER_VERSION,
        "status": status_code,
        "error": None if message is None else {"code": status_code, "message": message},
        "file": {"sha256": hashlib.sha256(pdf).hexdigest(), "pages": pages},
        "bank": bank,
        "account": None,
        "period": None,
        "balances": None,
        "transactions": None,
    }


def contract_money(value: Decimal) -> str:
    return f"{value:.2f}"


def itau_v1_pages(statement: ItauV1Statement) -> dict:
    # the page of each transaction comes from the same pagination that drew the pdf
    pages = {}
    for page_number, rows in enumerate(paginate(itau_v1_rows(statement)), start=1):
        for _, row in rows:
            if row[0] == "transaction":
                pages[row[2]] = page_number
    return pages


def expected_itau_v1(pdf: bytes) -> dict:
    statement = itau_v1()
    pages = itau_v1_pages(statement)
    transactions = []
    seen = {}
    index = 0
    for day_index, day in enumerate(statement.days):
        for item_index, t in enumerate(day):
            kind = "debit" if t.amount < 0 else "credit"
            # synthetic descriptions have no accents, so upper case and single spaces are enough
            normalized = " ".join(t.description.upper().split())
            key = (t.day, abs(t.amount), kind, normalized)
            seen[key] = seen.get(key, 0) + 1
            transactions.append({
                "index": index,
                "page": pages[(day_index, item_index)],
                "date": t.day.isoformat(),
                "description": t.description,
                "normalizedDescription": normalized,
                "amount": contract_money(abs(t.amount)),
                "type": kind,
                "occurrence": seen[key],
            })
            index += 1
    result = expected_base("success", pdf, len(paginate(itau_v1_rows(statement))))
    result.update({
        "bank": {"code": "itau", "layoutVersion": "v1", "score": 0.66,
                 "runnerUp": {"code": "nubank", "score": 0.05}},
        "account": {"agency": statement.agency, "number": statement.account},
        "period": {"start": statement.period_start.isoformat(), "end": statement.period_end.isoformat()},
        "balances": {
            "opening": contract_money(statement.opening_balance),
            "closing": contract_money(statement.closing_balance()),
            "check": "ok",
        },
        "transactions": transactions,
    })
    return result


def expected_itau_v2(pdf: bytes) -> dict:
    statement = itau_v2()
    pages = {}
    for page_number, placed in enumerate(itau_v2_pages(statement), start=1):
        for _, index in placed:
            pages[index] = page_number
    transactions = []
    seen = {}
    current = None
    for index, row in enumerate(statement.rows):
        current = row.printed or current
        if row.kind != "transaction":
            continue
        kind = "debit" if row.debit is not None else "credit"
        amount = row.debit if row.debit is not None else row.credit
        normalized = " ".join(row.description.upper().split())
        key = (current, amount, kind, normalized)
        seen[key] = seen.get(key, 0) + 1
        transactions.append({
            "index": len(transactions),
            "page": pages[index],
            "date": current.isoformat(),
            "description": row.description,
            "normalizedDescription": normalized,
            "amount": contract_money(amount),
            "type": kind,
            "occurrence": seen[key],
        })
    result = expected_base("success", pdf, len(itau_v2_pages(statement)) + 1)
    result.update({
        "bank": {"code": "itau", "layoutVersion": "v2", "score": ITAU_V2_SCORE,
                 "runnerUp": {"code": "nubank", "score": 0.0}},
        "account": {"agency": statement.agency, "number": statement.account},
        "period": {"start": statement.month.isoformat(), "end": statement.period_end.isoformat()},
        # the account uses automatic investment, so the check is unavailable (decided with Marcel)
        "balances": {"opening": contract_money(statement.opening),
                     "closing": contract_money(statement.cc_closing()), "check": "unavailable"},
        "transactions": transactions,
    })
    return result


ITAU_V2_SCORE = 0.76


EXPECTED = {
    "itau_v1.pdf": expected_itau_v1,
    "itau_v2.pdf": lambda pdf: expected_itau_v2(pdf),
    "nubank_v1.pdf": lambda pdf: expected_base(
        "unsupported_version", pdf, 2, MESSAGE_NO_PROFILE,
        {"code": "nubank", "layoutVersion": "v1", "score": 0.63, "runnerUp": {"code": "itau", "score": 0.05}}),
    "unknown_bank.pdf": lambda pdf: expected_base("unknown_bank", pdf, 1, MESSAGE_UNKNOWN_BANK),
    "ambiguous.pdf": lambda pdf: expected_base("unknown_bank", pdf, 1, MESSAGE_UNKNOWN_BANK),
    "scanned.pdf": lambda pdf: expected_base("no_text_layer", pdf, 1, MESSAGE_NO_TEXT),
    # pages stay 0, the count of an encrypted file cannot be trusted before the password
    "encrypted.pdf": lambda pdf: expected_base("encrypted", pdf, 0, MESSAGE_ENCRYPTED),
    "invalid.pdf": lambda pdf: expected_base("invalid_pdf", pdf, 0, MESSAGE_INVALID),
    "bb_v1.pdf": lambda pdf: expected_base(
        "unsupported_version", pdf, 2, MESSAGE_NO_PROFILE,
        {"code": "bb", "layoutVersion": "v1", "score": 0.78, "runnerUp": {"code": "itau", "score": 0.0}}),
    "bb_v2.pdf": lambda pdf: expected_base(
        "unsupported_version", pdf, 2, MESSAGE_NO_PROFILE,
        {"code": "bb", "layoutVersion": "v2", "score": 0.68, "runnerUp": {"code": "itau", "score": 0.0}}),
}


def expected_name(pdf_name: str) -> str:
    return pdf_name.replace(".pdf", ".expected.json")


def expected_bytes(pdf_name: str, pdf: bytes) -> bytes:
    # same format the contract asks of the cli, so the golden test compares bytes
    return (json.dumps(EXPECTED[pdf_name](pdf), ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_expected(out_dir: Path = SAMPLES_DIR) -> list:
    written = []
    for name in SAMPLES:
        path = out_dir / expected_name(name)
        path.write_bytes(expected_bytes(name, (out_dir / name).read_bytes()))
        written.append(path)
    return written


def main(argv=None) -> int:
    arg_parser = argparse.ArgumentParser(
        prog="python -m parser.samples.generate",
        description="Write the synthetic statement PDFs and their expected json.",
    )
    arg_parser.add_argument("--out", type=Path, default=SAMPLES_DIR, help="folder for the generated files")
    args = arg_parser.parse_args(argv)
    for path in write_samples(args.out) + write_expected(args.out):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
