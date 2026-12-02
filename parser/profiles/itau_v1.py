"""Profile of Itaú v1, the "Lançamentos" export.

Positions were measured on the real layout with masked probes, only coordinates and labels.
Real columns end at description 219, razão social 228 to 352, CNPJ/CPF 364 to 437,
value 471 to 508 and balance 525 to 558.
"""
from parser.profiles.base import (
    BALANCE, DATE, DESCRIPTION, SIGNED_VALUE, VALUE, Column, Profile, Region,
)

PROFILE = Profile(
    bank="itau",
    version="v1",
    page_size=(595, 842),
    # only the right side of the header line, the customer name and CNPJ sit on the left
    account_region=Region(430, 80, 566, 100),
    # the line "Lançamentos do período", below the summary block with balance and limit
    period_region=Region(30, 170, 300, 196),
    table_top_first_page=218,
    table_top=20,
    table_bottom=830,
    columns=(
        Column(DATE, 30, 88),
        # razão social starts at 227.6 in the real layout
        Column(DESCRIPTION, 88, 227.5),
        # the gap from 227.5 to 450 is razão social and CNPJ/CPF of third parties, never read
        Column(VALUE, 450, 512),
        Column(BALANCE, 512, 566),
    ),
    date_format="dd/mm/yyyy",
    amount_style=SIGNED_VALUE,
    opening_labels=("saldo anterior",),
    day_balance_labels=("saldo total disponivel dia",),
    closing_labels=(),
    row_reach=9,
    # date cells start at 35, a date further right is text like Atualizado em under the table
    date_x0_max=50,
)
