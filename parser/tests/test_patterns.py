from datetime import date
from decimal import Decimal

import pytest

from parser import patterns


@pytest.mark.parametrize("text", [
    "03/11/2026", "03/11/26", "03/11", "SALDO 30/10", "03 NOV 2026", "03 nov 2026",
])
def test_dates(text):
    assert patterns.has_date(text)


@pytest.mark.parametrize("text", [
    "CNPJ 12.345.678/0001-90", "Agência 1234 Conta 5678901-2", "nov 2026 001|002",
    "0800 000 0000", "1/2", "123/45",
])
def test_not_dates(text):
    assert not patterns.has_date(text)


@pytest.mark.parametrize("text", ["1.250,50", "-1.250,50", "350,50", "R$ 0,07", "+ 1.000.000,00", "980,50-"])
def test_money(text):
    assert patterns.has_money(text)


@pytest.mark.parametrize("text", [
    "CNPJ 12.345.678/0001-90", "Conta 5678901-2", "0800 000 0000", "1,5", "2026", "1.250",
])
def test_not_money(text):
    assert not patterns.has_money(text)


@pytest.mark.parametrize("text", [
    "Data Lançamentos Razão Social CNPJ/CPF Valor (R$) Saldo (R$)",
    "data descrição entradas R$ saídas R$ saldo R$",
    "Data Histórico Documento Valor Saldo",
    "DATA HISTORICO VALOR",
])
def test_column_titles(text):
    assert patterns.is_column_title(text)


@pytest.mark.parametrize("text", [
    "O saldo líquido corresponde ao total de entradas e rendimentos em conta, menos as movimentações de saída até a data informada.",
    "03/11/2026 Data Valor 10,00",
    "Extrato de Conta Corrente",
    "Saldo",
])
def test_not_column_titles(text):
    assert not patterns.is_column_title(text)


# money


@pytest.mark.parametrize("text, value", [
    ("1.250,50", "1250.50"),
    ("-1.250,50", "-1250.50"),
    ("1.250,50-", "-1250.50"),
    ("+ 1.250,50", "1250.50"),
    ("- 480,00", "-480.00"),
    ("R$ 0,07", "0.07"),
    ("-R$ 12,00", "-12.00"),
    ("980,50 D", "-980.50"),
    ("980,50 C", "980.50"),
    ("1.000.000,01", "1000000.01"),
    ("0,00", "0.00"),
])
def test_parse_money(text, value):
    parsed = patterns.parse_money(text)
    assert isinstance(parsed, Decimal)
    assert parsed == Decimal(value)


def test_parse_money_keeps_exact_cents():
    # with float this sum would be 0.30000000000000004
    total = patterns.parse_money("0,10") + patterns.parse_money("0,20")
    assert total == Decimal("0.30")


@pytest.mark.parametrize("text", ["1.250", "12,5", "abc", "1,250.50", "", "12.34,56"])
def test_parse_money_rejects(text):
    with pytest.raises(ValueError):
        patterns.parse_money(text)


# dates

NOVEMBER = (date(2026, 11, 1), date(2026, 11, 30))
NEW_YEAR = (date(2026, 12, 15), date(2027, 1, 14))


@pytest.mark.parametrize("text, expected", [
    ("03/11/2026", date(2026, 11, 3)),
    ("03/11/26", date(2026, 11, 3)),
    ("03 NOV 2026", date(2026, 11, 3)),
    ("03 nov 2026", date(2026, 11, 3)),
])
def test_parse_date_with_year(text, expected):
    assert patterns.parse_date(text) == expected


def test_parse_date_takes_the_year_from_the_period():
    assert patterns.parse_date("03/11", NOVEMBER) == date(2026, 11, 3)


def test_parse_date_across_new_year():
    assert patterns.parse_date("20/12", NEW_YEAR) == date(2026, 12, 20)
    assert patterns.parse_date("05/01", NEW_YEAR) == date(2027, 1, 5)


def test_parse_date_just_before_the_period():
    # the opening balance row is dated the last business day before the period
    assert patterns.parse_date("30/10", NOVEMBER) == date(2026, 10, 30)
    assert patterns.parse_date("14/12", NEW_YEAR) == date(2026, 12, 14)


def test_parse_date_without_year_needs_a_period():
    with pytest.raises(ValueError):
        patterns.parse_date("03/11")


@pytest.mark.parametrize("text", ["31/02/2026", "3/11/2026", "2026-11-03", "03 XYZ 2026", "33/11"])
def test_parse_date_rejects(text):
    with pytest.raises(ValueError):
        patterns.parse_date(text, NOVEMBER)


# period

@pytest.mark.parametrize("text", [
    "Período: 01/11/2026 a 30/11/2026",
    "01/11/2026 - 30/11/2026",
    "de 01/11/2026 até 30/11/2026",
    "01 DE NOVEMBRO DE 2026 a 30 DE NOVEMBRO DE 2026",
    "Período • 1 de novembro de 2026 até 30 de novembro de 2026",
])
def test_find_period(text):
    assert patterns.find_period(text) == NOVEMBER


def test_find_period_across_new_year():
    assert patterns.find_period("15/12/2026 a 14/01/2027") == NEW_YEAR


@pytest.mark.parametrize("text", [
    "Extrato de Conta Corrente",
    "30/11/2026 a 01/11/2026",
    "01 de brumario de 2026 a 30 de novembro de 2026",
    "03/11/2026",
])
def test_find_period_none(text):
    assert patterns.find_period(text) is None


# agency and account

@pytest.mark.parametrize("text, agency, number, shape", [
    # Itaú v1 header row
    ("PADARIA FICTICIA LTDA CNPJ 12.345.678/0001-90 Agência 1234 Conta 5678901-2",
     "1234", "5678901-2", "agencia 9999 conta 9999999-9"),
    # Nubank, label and number come from two lines joined in reading order
    ("CNPJ 12.345.678/0001-90 Agência 0001 Conta 123456789-0",
     "0001", "123456789-0", "agencia 9999 conta 999999999-9"),
    # Itaú v2 monthly statement
    ("extrato mensal ag 1234 cc 56789-0 nov 2026 001|002",
     "1234", "56789-0", "ag 9999 cc 99999-9"),
    # styles seen in other banks
    ("Agência: 999-9 Conta: 12345-6", "999-9", "12345-6", "agencia: 999-9 conta: 99999-9"),
    ("Agência: 0001 Conta: 12345-6", "0001", "12345-6", "agencia: 9999 conta: 99999-9"),
    ("AGENCIA 1234 | CONTA CORRENTE 12345-X", "1234", "12345-X", "agencia 9999 | conta corrente 99999-x"),
])
def test_find_account(text, agency, number, shape):
    match = patterns.find_account(text)
    assert match is not None
    assert (match.agency, match.number, match.shape) == (agency, number, shape)
    assert patterns.account_shape(text) == shape


def test_account_shape_has_no_real_digits():
    shape = patterns.account_shape("Agência 1234 Conta 5678901-2")
    assert not any(d in shape for d in "012345678")


@pytest.mark.parametrize("text", [
    "Agência",
    "Conta Corrente",
    "CNPJ 12.345.678/0001-90",
    "Agência 1234 Conta 5678901",
    "ag 1234 cc",
])
def test_find_account_none(text):
    assert patterns.find_account(text) is None
    assert patterns.account_shape(text) is None


# month of a monthly statement

@pytest.mark.parametrize("text, expected", [
    ("ag 1234 cc 56789-0 nov 2026 001|003", (date(2026, 11, 1), date(2026, 11, 30))),
    ("extrato FEV 2028", (date(2028, 2, 1), date(2028, 2, 29))),
    ("dez 2026", (date(2026, 12, 1), date(2026, 12, 31))),
])
def test_find_month_period(text, expected):
    assert patterns.find_month_period(text) == expected


@pytest.mark.parametrize("text", ["ag 1234 cc 56789-0", "agosto", "nov 26", "novembro 2026"])
def test_find_month_period_none(text):
    assert patterns.find_month_period(text) is None
