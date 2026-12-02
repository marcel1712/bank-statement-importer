"""Profile of Itaú v2, the monthly statement made by eStatements.

It works very differently from v1, measured on the real layout with masked probes.
Only the first row of a day has a date, credits and debits have their own columns,
dates have no year and the period is the month printed in the header.
Accounts with automatic investment print the investment balance every day inside the table,
and after Saldo final come other sections, like earnings and overdraft, that are not transactions.
"""
from parser.profiles.base import (
    ANCHOR_MONEY, BALANCE, CREDIT, DATE, DEBIT, DESCRIPTION, PERIOD_MONTH, SPLIT_COLUMNS,
    Column, Profile, Region,
)

# the header line "extrato mensal ag 9999 cc 99999-9 nov 9999 999|999" has account and month together
HEADER = Region(460, 68, 566, 86)

PROFILE = Profile(
    bank="itau",
    version="v2",
    page_size=(595, 842),
    account_region=HEADER,
    period_region=HEADER,
    # titles take two lines, entradas R$ and (créditos) below it
    table_top_first_page=602,
    table_top=101,
    # the control line of eStatements sits at 824
    table_bottom=815,
    columns=(
        # the legend of the left column ends before 160 and never reaches the date column
        Column(DATE, 145, 200),
        Column(DESCRIPTION, 200, 345),
        Column(CREDIT, 345, 405),
        Column(DEBIT, 405, 470),
        Column(BALANCE, 490, 566),
    ),
    date_format="dd/mm",
    amount_style=SPLIT_COLUMNS,
    opening_labels=("saldo anterior",),
    day_balance_labels=(),
    # Saldo final is the account plus the investment, the account alone is Saldo em C/C
    closing_labels=("saldo em c/c",),
    row_reach=6,
    date_x0_max=160,
    row_anchor=ANCHOR_MONEY,
    inherit_date=True,
    period_style=PERIOD_MONTH,
    investment_labels=("saldo aplic aut mais",),
    stop_labels=("saldo final",),
    # descriptions take one line, so a section title right after Saldo final never joins a row
    wrap_between_rows=False,
)
