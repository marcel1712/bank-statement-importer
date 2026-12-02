# bank-statement-importer

Parser de extratos bancários em PDF, escrito em Python.

Ele lê um extrato, identifica o banco e a versão do layout, extrai conta,
período, saldos e lançamentos e devolve um JSON. Quem consome esse JSON é um
serviço em C# / .NET 10 que fica em outro repositório. Os dois conversam só pelo
contrato em [`docs/contrato-parser.md`](docs/contrato-parser.md), primeiro pela
CLI e depois por fila RabbitMQ.

O parser não acessa banco de dados, não decide o que é duplicado e não sabe nada
de usuários. Tudo roda localmente, sem IA nem serviço externo.

O plano de implementação está em [`TASKS.md`](TASKS.md).

## Requisitos

- Python 3.10
- Dependências com versão fixa em `requirements.txt`

## Instalação

```bash
python3.10 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

## Uso

Rode sempre a partir da raiz do repositório.

```bash
python -m parser.index caminho/do/extrato.pdf
```

A saída é um único JSON no stdout, no formato de `docs/contrato-parser.md`.

## Testes

```bash
pytest
```

## Estrutura

```text
docs/contrato-parser.md   Contrato entre o parser e o serviço em C#
parser/
  index.py                CLI que recebe o PDF e imprime o JSON
  reader.py               Leitura do PDF, zonas e blocos repetidos
  features.py             Evidências da fase de identificação
  patterns.py             Regex de agência, conta, período, datas e valores
  classify.py             Escolha do banco e versão, ou unknown_bank
  score/                  Um detector por banco, uma versão por arquivo
  study/                  Scripts de estudo
  tests/                  Testes com pytest
  samples/                Só PDFs sintéticos, com dados inventados
pdf/                      Extratos reais (ignorado pelo Git)
```

## Dados sensíveis

- Extratos reais ficam em `pdf/`, que é ignorado pelo Git e nunca entra nos testes.
- `parser/samples/` só tem PDFs fictícios gerados por script.
- Logs e stderr nunca mostram descrição, valor, nome, agência ou conta.
- Arquivos `*.txt` gerados e caches do Python são ignorados. O `requirements.txt` é exceção.

## Bancos

- [ ] Itaú (identificação e extração)
- [ ] Nubank (identificação)
- [ ] Banco do Brasil (BB)
- [ ] Inter
- [ ] C6 Bank
- [ ] Santander
- [ ] Bradesco
- [ ] InfinitePay
- [ ] Sicoob
- [ ] Caixa Econômica Federal
- [ ] Sicredi
- [ ] Banco do Nordeste
- [ ] Banrisul
- [ ] BRB Banco de Brasília
- [ ] BTG Pactual
- [ ] Safra
- [ ] Banco Original
- [ ] PagBank
- [ ] Mercado Pago
- [ ] PicPay
- [ ] Stone
- [ ] Cora
- [ ] Asaas
