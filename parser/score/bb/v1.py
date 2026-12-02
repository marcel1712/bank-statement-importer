"""Banco do Brasil v1, the "Consultas" statement of the internet banking.

The same table comes printed from Chrome or downloaded through iText, so the producer is left out.
Signals come from the inspector run on the real layouts, see the reference in TASKS.md.
"""
from parser.score import base

RULES = (
    base.header("consultas - extrato de conta corrente"),
    base.column_titles("Ag. origem Lote Histórico Documento Valor R$ Saldo"),
)
