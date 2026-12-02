"""Itaú v2, the monthly statement made by eStatements.

Only identification for now, extraction comes in T25.
"""
from parser.score import base

RULES = (
    base.metadata("creator", "eStatements"),
    base.producer("PDF Export"),
    # a font made for this statement, the name says extrato consolidado
    base.font("POSTP_Novo_ExtCons"),
    # a line with only these words, Bradesco has Extrato Mensal / Por Período in its header
    base.header_line("extrato mensal"),
    base.account_shape("ag 9999 cc 99999-9"),
    base.column_titles("data descrição entradas R$ saídas R$ saldo R$"),
)
