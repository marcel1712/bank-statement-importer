"""Itaú v1, the "Lançamentos" export from the internet banking.

Signals come from the inspector run on the real layout, see the reference in TASKS.md.
"""
from parser.score import base

RULES = (
    # the bank system sets the title, the producer is shared with Nubank so it barely counts
    base.metadata("title", "Lançamentos"),
    base.producer("openhtmltopdf.com"),
    # the real export embeds the Itaú font, synthetic samples cannot so tests build it by hand
    base.font("ItauDisplay"),
    base.account_shape("agencia 9999 conta 9999999-9"),
    base.column_titles("Data Lançamentos Razão Social CNPJ/CPF Valor (R$) Saldo (R$)"),
)
