"""Nubank v1, the account statement with entries grouped by day.

Only identification for now. Signals come from the inspector run on the real layout.
"""
from parser.score import base

RULES = (
    # shared with the Itaú export, so it barely counts
    base.producer("openhtmltopdf.com"),
    # the account number has nine digits and the check digit, the label and number sit on two lines
    base.account_shape("agencia 9999 conta 999999999-9"),
    base.footer("extrato gerado dia"),
)
