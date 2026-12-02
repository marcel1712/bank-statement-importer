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
