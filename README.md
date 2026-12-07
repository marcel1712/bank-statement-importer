# bank-statement-importer

Parser de extratos bancários em PDF, escrito em Python.

Ele lê um extrato, identifica o banco e a versão do layout, extrai agência, conta,
período, saldos e lançamentos e devolve um único JSON. Quem consome esse JSON é um
serviço em C# / .NET 10 que fica em outro repositório. Os dois conversam só pelo
contrato em [`docs/contrato-parser.md`](docs/contrato-parser.md), pela CLI ou por
fila RabbitMQ.

O parser não acessa banco de dados, não decide o que é duplicado e não sabe nada de
usuários. Persistência, chave de duplicidade e auditoria ficam no C#. Tudo roda
localmente, sem IA nem serviço externo, porque extrato é dado sensível.

O plano de implementação, as decisões tomadas e a estrutura dos layouts reais estão
em [`TASKS.md`](TASKS.md).

## Requisitos

- Python 3.10
- Dependências com versão fixa em [`requirements.txt`](requirements.txt) (PyMuPDF, pika e pytest)
- Docker, só para o modo fila e o teste de integração

## Instalação

```bash
python3.10 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

Todos os comandos abaixo rodam a partir da raiz do repositório.

## Uso

```bash
python -m parser.index caminho/do/extrato.pdf
```

- O stdout recebe **um único JSON** no formato do contrato, em UTF-8, com indentação
  de 2 espaços e quebra de linha no fim. O mesmo PDF gera sempre os mesmos bytes.
- O exit code é `0` sempre que o JSON foi produzido, inclusive com status de erro
  conhecido, e `1` só em bug ou arquivo inexistente.
- O stderr recebe uma linha `chave=valor` com status, páginas, banco, versão,
  pontuação e tempo. Nunca descrição, valor, nome, agência ou conta.

Exemplo com o PDF sintético do Itaú:

```bash
python -m parser.index parser/samples/itau_v1.pdf
```

```json
{
  "schemaVersion": "1.0",
  "parserVersion": "0.1.0",
  "status": "success",
  "error": null,
  "file": { "sha256": "4ee53d98...", "pages": 3 },
  "bank": { "code": "itau", "layoutVersion": "v1", "score": 0.66,
            "runnerUp": { "code": "nubank", "score": 0.05 } },
  "account": { "agency": "1234", "number": "5678901-2" },
  "period": { "start": "2026-11-01", "end": "2026-11-30" },
  "balances": { "opening": "15000.00", "closing": "25563.92", "check": "ok" },
  "transactions": [
    { "index": 0, "page": 1, "date": "2026-11-03", "description": "PIX RECEBIDO",
      "normalizedDescription": "PIX RECEBIDO", "amount": "850.00", "type": "credit",
      "occurrence": 1 }
  ]
}
```

Hoje só o Itaú tem extração. O BB e o Nubank são identificados e saem como
`unsupported_version`.

O exemplo foi encurtado. A saída completa está em
[`parser/samples/itau_v1.expected.json`](parser/samples/itau_v1.expected.json).

### Status

| Status | Quando |
|---|---|
| `success` | banco, versão e perfil de extração conhecidos |
| `unknown_bank` | nenhum detector passou de 0,50 ou o primeiro não abriu 0,25 de margem para o segundo. `bank` vem `null` |
| `unsupported_version` | o banco foi reconhecido, mas a versão não tem perfil de extração, ou a conta ou o período não foram achados nas regiões do perfil. `bank` vem preenchido |
| `no_text_layer` | PDF sem texto em nenhuma página, provavelmente escaneado |
| `encrypted` | PDF com senha |
| `invalid_pdf` | arquivo que não é PDF, vazio ou cortado |

Fora do `success`, as chaves `bank`, `account`, `period`, `balances` e `transactions`
podem vir `null`, mas estão sempre presentes.

## Modo fila

Rodando o worker na máquina, só o RabbitMQ vai para o Docker.

```bash
docker compose up -d rabbitmq
python -m parser.worker
```

O worker consome `statement.parse` e publica em `statement.parsed`. A URL do broker vem
de `RABBITMQ_URL` (padrão `amqp://guest:guest@localhost:5672/%2F`), e o painel do
RabbitMQ fica em http://localhost:15672.

Se o broker cair ou o nome dele deixar de resolver, o worker não encerra: ele tenta de novo
com espera crescente (1, 2, 4 até 60 segundos) e registra uma linha de aviso só com o tipo
do erro. Erro que não é de rede, como bug ou bucket ausente, continua derrubando o processo.
Para TLS (Amazon MQ) use `amqps://` na URL: o pika confere o certificado e o nome do host.

### Com Docker

```bash
docker compose up -d --build
docker compose logs -f parser
```

Sobe o RabbitMQ e o serviço `parser`, montado a partir do [`Dockerfile`](Dockerfile) em
Python 3.10 slim e rodando como usuário sem privilégios.

- O `parser` só sobe depois que o RabbitMQ está saudável e tem `restart: unless-stopped`.
- A URL do broker vem de `RABBITMQ_URL`, definida no
  [`docker-compose.yml`](docker-compose.yml).
- Os PDFs ficam no S3. O serviço em C# grava e o parser só lê, pela chave que vem na
  mensagem. Configuração em `S3_BUCKET` e `S3_ENDPOINT_URL` (só para o emulador local).
  O emulador de S3 sobe no compose do `statement-workflow`.
- O [`.dockerignore`](.dockerignore) deixa entrar apenas `requirements.txt` e `parser/`, sem
  PDFs, `.txt` gerados, `.git`, `.venv` ou caches.

### Mensagens

- A mensagem de entrada é `{ "importId", "storageKey", "sha256", "correlationId" }`. A de
  saída é o mesmo envelope com o JSON do contrato em `result` e o `correlationId` também
  nas propriedades AMQP.
- O `ack` só acontece depois que o broker confirma a publicação da resposta. Se a
  publicação falhar, a mensagem volta para a fila.
- Uma mensagem que não dá para processar (JSON inválido, campo faltando, arquivo
  inexistente no bucket, chave fora do padrão ou bug) recebe `nack` sem requeue e vai para `statement.parse.dlq`.
- Se o `sha256` da mensagem for diferente do arquivo, o resultado é publicado assim
  mesmo e o C# compara com `result.file.sha256`.
- A mesma mensagem pode chegar duas vezes. O parser não grava nada e é determinístico,
  então a resposta é idêntica e quem evita duplicidade é o C#.
- Toda linha de log tem `correlation_id` e `import_id`.

## Como funciona

O parser trabalha em duas fases. A primeira olha só a estrutura do PDF e a segunda lê
só as regiões que o perfil do layout permite.

### Fase 1, identificação

1. **Leitura** ([`reader.py`](parser/reader.py)). Abre o PDF, transforma falhas de
   arquivo em status e separa as linhas em cabeçalho, corpo e rodapé.
2. **Zonas confiáveis.** O cabeçalho confiável é o que se repete em todas as páginas ou
   fica acima da tabela na página 1. Qualquer linha com data ou valor vai para o corpo,
   em qualquer posição. Assim uma descrição de PIX no topo de uma página nunca vira
   cabeçalho.
3. **Evidências** ([`features.py`](parser/features.py)). Metadados, nomes de fontes,
   textos de cabeçalho e rodapé, títulos das colunas e o formato da linha de agência e
   conta (`agencia 9999 conta 9999999-9`). Todo dígito vira `9` e todo valor vira
   `<money>`, então os detectores nunca veem números reais.
4. **Detectores** ([`score/`](parser/score/)). Um por banco, com uma versão por arquivo.
   Cada regra tem o peso do tipo de evidência:

   | Evidência | Peso |
   |---|---|
   | fonte, linha de títulos das colunas | 0,40 |
   | cabeçalho e rodapé confiáveis | 0,30 |
   | metadados `creator` e `title` | 0,25 |
   | formato da conta | 0,20 |
   | `producer` | 0,05 |
   | texto do corpo | 0,02 |

   As regras se combinam como `1 − Π(1 − peso)`. Corpo e `producer` contam uma vez só,
   então um extrato cheio de descrições com o nome de outro banco continua valendo 0,02.
5. **Classificador** ([`classify.py`](parser/classify.py)). Escolhe o primeiro colocado
   só se ele passar de 0,50 e abrir 0,25 de margem para o segundo. Na dúvida, devolve
   `unknown_bank`. Errar dizendo "não sei" é melhor do que errar o banco.

Há um teste para a armadilha clássica. Um extrato do Nubank com
`PIX itau.com.br/empresas` no meio da página e no topo da página 2 é classificado como
Nubank, e um extrato do Itaú com `nubank.com.br` numa descrição é classificado como Itaú.

### Fase 2, extração guiada pelo perfil

1. **Perfil** ([`profiles/`](parser/profiles/)). Diz em pontos quais regiões podem ser
   lidas e qual abordagem de extração usar, porque cada layout funciona de um jeito.

   | | Itaú v1 ("Lançamentos") | Itaú v2 (extrato mensal) |
   |---|---|---|
   | Regiões | lado direito da linha da conta, linha do período, colunas | linha do cabeçalho, colunas |
   | Início de uma linha | célula de data | qualquer valor em entradas, saídas ou saldo |
   | Data | em toda linha, `dd/mm/aaaa` | só na primeira linha do dia, `dd/mm`, as outras herdam |
   | Valor | uma coluna com sinal | entradas e saídas separadas |
   | Período | linha `Lançamentos do período` | mês e ano do cabeçalho (`nov 2026`) |
   | Saldo final | último `SALDO TOTAL DISPONÍVEL DIA` | `Saldo em C/C` |
   | Fim da tabela | fim das páginas | `Saldo final`, depois vêm rendimentos e cheque especial |

   O que fica fora das regiões nunca é lido. No v1 são as colunas Razão Social e CNPJ/CPF
   de terceiros, e no v2 são o bloco do cliente, o resumo e a legenda.
2. **Extração** ([`extract.py`](parser/extract.py)). Toda leitura usa `get_text` com
   `clip` igual a uma região do perfil. Uma linha da tabela começa numa célula de data
   com valor ou saldo na mesma altura, e cada linha de descrição vai para a data mais
   próxima.
3. **Normalização** ([`normalize.py`](parser/normalize.py)). Datas em ISO, valores
   positivos em string com ponto e duas casas (`Decimal`, nunca `float`), tipo `credit`
   ou `debit` e descrição normalizada em maiúsculas, sem acento.
4. **`occurrence`.** Lançamentos iguais no mesmo extrato (mesma data, valor, tipo e
   descrição normalizada) recebem 1, 2, 3 na ordem do PDF. É isso que permite ao C#
   separar duas compras idênticas no mesmo dia de um extrato enviado duas vezes.
5. **Conferência de saldo** ([`balances.py`](parser/balances.py)). Saldo inicial mais
   créditos menos débitos tem que dar o saldo final (`ok`). Se não der, é `mismatch`, e o
   C# manda a importação para revisão humana. Em contas com aplicação automática
   (`SALDO APLIC AUT MAIS` no Itaú v2), o banco move dinheiro para a aplicação e credita
   rendimento sem imprimir como lançamento, então a conta nunca fecha e o check é
   `unavailable`.

[`pipeline.py`](parser/pipeline.py) encadeia tudo, e [`result.py`](parser/result.py)
monta o JSON na ordem do contrato.

## Testes

```bash
pytest
```

O teste de integração do worker precisa de um RabbitMQ em `localhost:5672`. Sem ele, o
teste é pulado.

```bash
docker compose up -d rabbitmq
pytest -m integration -v
```

Os testes cobrem cada módulo e terminam nos golden files. Para cada PDF sintético, a
CLI roda num subprocesso e o stdout tem que ser **igual byte a byte** ao
`*.expected.json` ao lado do PDF. Esses arquivos são montados a partir dos dados que o
gerador escreveu no PDF, e não a partir da saída do parser. Assim um bug do parser
aparece como diferença.

## PDFs sintéticos

Os testes usam só PDFs fictícios em [`parser/samples/`](parser/samples/), com nomes,
contas e valores inventados. Eles copiam apenas a estrutura dos layouts reais: títulos,
posições das colunas, formato da conta e metadados.

```bash
python -m parser.samples.generate
```

O comando regrava os PDFs e os `*.expected.json`. O mesmo comando gera sempre os mesmos
bytes, com uma exceção. O `encrypted.pdf` só é criado quando não existe, porque a
criptografia sorteia um vetor de inicialização a cada execução.

| PDF | Para que serve |
|---|---|
| `itau_v1.pdf` | caso completo de sucesso, com compra repetida, descrição longa e `nubank.com.br` no topo da página 2 |
| `itau_v2.pdf` | Itaú extrato mensal com aplicação automática, datas herdadas e seções depois do `Saldo final` |
| `bb_v1.pdf`, `bb_v2.pdf` | BB "Consultas" do internet banking e layout PDFium, só identificação |
| `nubank_v1.pdf` | Nubank com a armadilha `PIX itau.com.br/empresas` |
| `unknown_bank.pdf`, `ambiguous.pdf` | banco sem detector e sinais fracos de dois bancos |
| `scanned.pdf`, `encrypted.pdf`, `invalid.pdf` | falhas de arquivo |

## Calibrar um layout real

Extratos reais ficam em `pdf/` e nunca entram no Git nem nos testes. Para descobrir a
estrutura de um layout novo sem expor o conteúdo, use o inspetor:

```bash
python -m parser.tools.inspect_layout pdf/<banco>/<arquivo>.pdf
```

Ele imprime só a estrutura: metadados técnicos, fontes, tamanho da página, linhas de
cabeçalho e rodapé, linhas repetidas, títulos das colunas e posições das colunas do
corpo. Todo dígito vira `9`, valores viram `<money>`, iniciais e palavras fora do
vocabulário de layout viram `*` e `***`, e linhas de lançamento mostram só o formato
(`<date> <text> <money>`). Mesmo assim, revise a saída antes de compartilhar.

## Adicionar um banco ou uma versão

1. Rode o inspetor no PDF real e anote as fontes, os títulos das colunas, o formato da
   conta e os textos fixos de cabeçalho e rodapé.
2. Crie as regras em `parser/score/<banco>/<versão>.py` e registre o detector em
   `parser/classify.py`.
3. Acrescente um PDF sintético com essa estrutura em `parser/samples/generate.py`.
4. Para extrair, crie o perfil em `parser/profiles/<banco>_<versão>.py`, registre-o em
   `parser/profiles/__init__.py` e acrescente o golden file em `EXPECTED`.

## Estrutura

```text
docs/contrato-parser.md     Contrato entre o parser e o serviço em C#
TASKS.md                    Plano, decisões e estrutura dos layouts reais
docker-compose.yml          RabbitMQ e o worker em container
Dockerfile                  Imagem do worker
.dockerignore               Só requirements.txt e parser/ entram na imagem
parser/
  index.py                  CLI, imprime o JSON e cuida dos exit codes
  worker.py                 Modo fila com RabbitMQ
  log.py                    Linha de log no stderr, com campos de uma lista fechada
  pipeline.py               Encadeia leitura, identificação e extração
  result.py                 Monta o JSON na ordem do contrato
  status.py                 Códigos de status do contrato
  reader.py                 Abre o PDF e separa as linhas em zonas
  patterns.py               Datas, valores, períodos, agência e conta
  features.py               Evidências mascaradas da fase 1
  classify.py               Escolhe banco e versão, ou unknown_bank
  score/                    Detectores. itau (v1, v2), nubank (v1) e bb (v1, v2). inter ainda vazio
  profiles/                 Perfis de extração. itau_v1 e itau_v2
  extract.py                Lê conta, período e linhas pelas regiões do perfil
  normalize.py              Campos do contrato e occurrence
  balances.py               Saldo inicial, final e conferência
  tools/inspect_layout.py   Inspetor de estrutura para PDFs reais
  samples/                  PDFs sintéticos, gerador e golden files
  study/                    Scripts de estudo com PyMuPDF
  tests/                    Testes com pytest
pdf/                        Extratos reais (ignorado pelo Git)
```

## Dados sensíveis

- Extratos reais ficam em `pdf/`, que é ignorado pelo Git e nunca entra nos testes.
- `parser/samples/` só tem PDFs fictícios gerados por script.
- A fase 1 só trabalha com texto mascarado, e a fase 2 só lê as regiões do perfil.
- Logs e stderr nunca mostram descrição, valor, nome, agência ou conta. Em caso de bug,
  o log mostra só o tipo da exceção e o arquivo e a linha do código, nunca a mensagem.
- Arquivos `*.txt` gerados e caches do Python são ignorados pelo Git. O
  `requirements.txt` é exceção.

## Bancos

- [x] Itaú. Identificação e extração das versões v1 ("Lançamentos") e v2 (extrato mensal)
- [x] Nubank. Identificação da v1
- [x] Banco do Brasil (BB). Identificação das versões v1 ("Consultas" do internet banking) e v2 (PDFium)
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

## Próximos passos

- Detector do Inter, assim que houver um extrato real para calibrar.
