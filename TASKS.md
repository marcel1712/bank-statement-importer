# Tarefas do parser

Plano baseado em `docs/contrato-parser.md`. Uma tarefa por sessão, na ordem abaixo.
Marque `[x]` quando a tarefa estiver pronta e os testes passarem.

Regras que valem para todas as tarefas
- Dinheiro sempre em `Decimal`, saída em string com ponto e duas casas.
- Nenhum conteúdo de extrato em log, print ou arquivo gerado.
- Falha conhecida vira `status`, exceção só para bug.
- Ninguém abre os PDFs de `pdf/`. Testes usam só PDFs sintéticos de `parser/samples/`.
- Comentários curtos em inglês, no tom do `parser/study/script.py`.

Decisões aprovadas em 2026-12-02
- Banco reconhecido sem perfil de extração gera `unsupported_version`, com `bank.code` e `bank.layoutVersion` preenchidos e o resto `null`.
- Em `unknown_bank` o campo `bank` é `null`. O stderr registra código e score do primeiro e do segundo colocados.
- JSON com `indent=2`, chaves na ordem do contrato, UTF-8 sem escapar acentos, `score` com duas casas e quebra de linha no fim.
- Python 3.10.
- Até segunda só Itaú (completo) e Nubank (identificação). BB e Inter ficam para depois do worker.

---

## Bloco A. Ambiente e PDFs sintéticos

### [x] T01. Ambiente, pacote e limpeza
**Objetivo.** Deixar o repositório pronto para rodar `python -m parser.index` e `pytest`, e alinhar o escopo (só o parser em Python).
**Arquivos.**
- criar `requirements.txt` (pymupdf e pytest com versão fixa)
- criar `parser/__init__.py`, `parser/score/__init__.py`, `parser/tests/__init__.py`, `pytest.ini` (testpaths = parser/tests)
- remover `api/`
- `README.md` dizendo que o repositório é o parser de extratos em Python, consumido por um serviço em C#/.NET 10 pelo contrato em `docs/contrato-parser.md`, com a versão do Python (3.10) e como instalar e testar
- `parser/reader.py` e `parser/index.py` voltam a ser stubs, sem as funções que leem a página inteira e sem o `print` do conteúdo
**Pronto quando.** `pip install -r requirements.txt` funciona num venv limpo, `pytest` roda sem erro de import, `python -m parser.index --help` mostra a ajuda.
**Como verificar.**
```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
pytest
python -m parser.index --help
```

### [ ] T02. Script de calibração para PDFs reais (você roda, eu não vejo o PDF)
**Objetivo.** Ter um script que imprime só a estrutura de um PDF real do Itaú, para o gerador sintético e o detector imitarem o layout de verdade.
**Arquivos.** criar `parser/tools/inspect_layout.py`
- imprime metadados técnicos (producer, creator, formato), tamanho da página, quantidade de páginas, nomes e tamanhos de fontes
- imprime coordenadas dos blocos por zona (cabeçalho 15%, corpo, rodapé 10%) e quais blocos se repetem em todas as páginas
- imprime texto só de cabeçalho, rodapé e linha de títulos de colunas, com todo dígito trocado por `9` e palavras desconhecidas mascaradas, para você revisar antes de me mandar
- nunca imprime texto do corpo, valores, nomes ou números de conta
**Pronto quando.** Rodando no `parser/samples/exstatement.pdf` a saída não tem nenhum dígito real nem texto do corpo. Teste automático confere isso num PDF sintético.
**Como verificar.**
```bash
python -m parser.tools.inspect_layout parser/samples/exstatement.pdf
# depois, na sua máquina
python -m parser.tools.inspect_layout pdf/itau/<arquivo>.pdf > /tmp/itau_layout.out
```
Você revisa o `/tmp/itau_layout.out` e cola aqui só o que estiver ok.

### [ ] T03. Gerador do PDF sintético Itaú v1
**Objetivo.** Criar um PDF fictício e determinístico que imita a estrutura do Itaú v1 calibrada na T02.
**Arquivos.** criar `parser/samples/generate.py` e o PDF gerado `parser/samples/itau_v1.pdf`
- 2 ou 3 páginas, cabeçalho e rodapé repetidos, títulos de colunas, agência e conta inventadas
- saldo inicial e saldo final
- dois lançamentos idênticos no mesmo dia (para testar `occurrence`)
- uma descrição com nome de outro banco (ex. `PIX nubank.com.br`)
- descrição quebrada em duas linhas
- metadados e datas fixos para o arquivo sair igual byte a byte
**Pronto quando.** Rodar o gerador duas vezes produz o mesmo SHA-256.
**Como verificar.**
```bash
python -m parser.samples.generate && sha256sum parser/samples/*.pdf
python -m parser.samples.generate && sha256sum parser/samples/*.pdf
pytest parser/tests/test_samples.py
```

### [ ] T04. PDFs sintéticos de casos de borda e outros bancos
**Objetivo.** Ter um PDF para cada caminho de erro e para cada detector.
**Arquivos.** estender `parser/samples/generate.py`
- `nubank_v1.pdf` com a descrição `PIX itau.com.br/empresas` no corpo (a armadilha)
- `itau_v2.pdf` (só o suficiente para a identificação)
- `unknown_bank.pdf` no estilo "Banco Exemplo S.A."
- `ambiguous.pdf` com sinais fracos de dois bancos
- `scanned.pdf` só com imagem, sem camada de texto
- `encrypted.pdf` com senha
- `invalid.pdf` que não é PDF
**Pronto quando.** Todos são gerados por script, com hash estável, e nenhum usa dado real.
**Como verificar.** `python -m parser.samples.generate && pytest parser/tests/test_samples.py`

---

## Bloco B. Leitura de zonas e features (fase 1, sem dados do cliente)

### [ ] T05. Abrir o PDF e classificar falhas de arquivo
**Objetivo.** `reader.py` abre o PDF e devolve um status conhecido em vez de exceção.
**Arquivos.** `parser/reader.py`, `parser/tests/test_reader.py`
- `invalid_pdf`, `encrypted` e `no_text_layer` (nenhuma página com texto)
- SHA-256 do arquivo e quantidade de páginas
**Pronto quando.** Cada PDF de borda da T04 gera o status certo.
**Como verificar.** `pytest parser/tests/test_reader.py`

### [ ] T06. Zonas, blocos repetidos e metadados
**Objetivo.** Trazer as ideias do `study/script.py` para código limpo, sem estado global.
**Arquivos.** `parser/reader.py`, `parser/tests/test_reader.py`
- separação em cabeçalho, corpo e rodapé por porcentagem configurável
- blocos repetidos na mesma posição em todas as páginas
- metadados técnicos, fontes e tamanho da página
**Pronto quando.** No `itau_v1.pdf` o cabeçalho e o rodapé saem nas zonas certas e aparecem como repetidos.
**Como verificar.** `pytest parser/tests/test_reader.py`

### [ ] T07. Padrões de texto
**Objetivo.** Regex de agência e conta, período, datas e valores em formato brasileiro.
**Arquivos.** `parser/patterns.py`, `parser/tests/test_patterns.py`
- só verificar o formato da linha de agência e conta (fase 1) e extrair os números (fase 2)
- `1.250,50` e `-1.250,50` viram `Decimal`, nunca float
- datas `03/11/2026` e `03/11` com o ano vindo do período
**Pronto quando.** Testes cobrem formatos válidos, inválidos e o sinal negativo.
**Como verificar.** `pytest parser/tests/test_patterns.py`

### [ ] T08. Features da fase 1
**Objetivo.** Montar o objeto `Features`, com as evidências separadas por zona, para os detectores usarem.
**Arquivos.** `parser/features.py`, `parser/tests/test_features.py`
- metadados, fontes, tamanho da página
- texto de cabeçalho e rodapé, texto repetido
- títulos das colunas na ordem
- formato de agência e conta como verdadeiro ou falso, sem guardar os números
- texto do corpo só em memória, marcado como evidência fraca
**Pronto quando.** `Features` do `itau_v1.pdf` não contém agência, conta nem valores, e o teste confere isso.
**Como verificar.** `pytest parser/tests/test_features.py`

---

## Bloco C. Identificação de banco e versão

### [ ] T09. Base dos detectores e pesos por zona
**Objetivo.** Definir o resultado de um detector e os pesos de cada zona num lugar só.
**Arquivos.** `parser/score/base.py`, `parser/tests/score/test_base.py`
- `DetectorResult` com banco, versão, pontuação de 0 a 1 e as regras que casaram
- pesos fixos por zona (metadados e cabeçalho valem muito, corpo vale quase nada)
**Pronto quando.** Texto no corpo sozinho nunca passa do limite mínimo de pontuação.
**Como verificar.** `pytest parser/tests/score/test_base.py`

### [ ] T10. Detector Itaú v1 e v2
**Objetivo.** Árvore determinística do Itaú, primeiro metadados, depois cabeçalho e rodapé, depois títulos das colunas.
**Arquivos.** `parser/score/itau/__init__.py`, `v1.py`, `v2.py`, `parser/tests/score/test_itau.py`
**Pronto quando.** `itau_v1.pdf` dá itaú v1, `itau_v2.pdf` dá itaú v2, Nubank e unknown dão pontuação baixa.
**Como verificar.** `pytest parser/tests/score/test_itau.py`

### [ ] T11. Detector Nubank (só identificação)
**Objetivo.** Reconhecer o Nubank v1, que é o que o teste da armadilha do PIX precisa.
**Arquivos.** `parser/score/nubank/__init__.py`, `parser/score/nubank/v1.py`, `parser/tests/score/test_nubank.py`
**Pronto quando.** `nubank_v1.pdf` é reconhecido como nubank v1 e fica baixo no detector do Itaú, e o Itaú fica baixo no detector do Nubank.
**Como verificar.** `pytest parser/tests/score/`

### [ ] T12. Classificador e a armadilha do nome no corpo
**Objetivo.** Rodar todos os detectores e escolher o vencedor só se a margem para o segundo for clara.
**Arquivos.** `parser/classify.py`, `parser/tests/test_classify.py`
- `unknown_bank` se ninguém passar do mínimo ou a margem for pequena
- `unsupported_version` se o banco for reconhecido mas nenhuma versão casar
- ordem estável no empate
**Pronto quando.** Passam os testes
- `nubank_v1.pdf` com `PIX itau.com.br/empresas` é classificado como nubank
- `ambiguous.pdf` e `unknown_bank.pdf` dão `unknown_bank`
- todos os outros sintéticos dão o banco e a versão certos
**Como verificar.** `pytest parser/tests/test_classify.py -v`

---

## Bloco D. Extração guiada pelo perfil (Itaú v1)

### [ ] T13. Perfil do layout Itaú v1
**Objetivo.** Descrever em dados quais regiões podem ser lidas e onde ficam as colunas.
**Arquivos.** criar `parser/profiles/__init__.py` (busca por banco e versão), `parser/profiles/base.py`, `parser/profiles/itau_v1.py`, `parser/tests/test_profiles.py`
- regiões de agência e conta, de período e da tabela
- faixas de x das colunas de data, descrição e valor
- como reconhecer saldo inicial, saldo final e linhas para ignorar
**Pronto quando.** `get_profile("itau", "v1")` devolve o perfil e banco sem perfil devolve `None`.
**Como verificar.** `pytest parser/tests/test_profiles.py`

### [ ] T14. Conta e período
**Objetivo.** Ler agência, conta e período só pelas regiões (`clip`) do perfil.
**Arquivos.** criar `parser/extract.py`, `parser/tests/test_extract.py`
**Pronto quando.** No `itau_v1.pdf` saem a agência, a conta e o período inventados. Um teste confirma que o nome do titular nunca aparece no resultado.
**Como verificar.** `pytest parser/tests/test_extract.py`

### [ ] T15. Linhas de lançamentos
**Objetivo.** Montar as linhas da tabela em data, descrição e valor com a página de cada uma.
**Arquivos.** `parser/extract.py`, `parser/tests/test_extract.py`
- agrupar palavras por linha usando as faixas de coluna do perfil
- juntar descrição quebrada em duas linhas
- separar saldo inicial e final dos lançamentos
- ignorar cabeçalho, rodapé e linhas fora da tabela
**Pronto quando.** A lista de linhas brutas do `itau_v1.pdf` bate com o que o gerador escreveu, na mesma ordem.
**Como verificar.** `pytest parser/tests/test_extract.py`

### [ ] T16. Normalização
**Objetivo.** Converter as linhas brutas nos campos do contrato.
**Arquivos.** criar `parser/normalize.py`, `parser/tests/test_normalize.py`
- `amount` positivo em string com duas casas, `type` credit ou debit
- data ISO, com o ano tirado do período quando a linha só tem dia e mês
- `normalizedDescription` em maiúsculas, sem acento, com espaços colapsados
- `account` só com dígitos e o hífen
**Pronto quando.** Testes unitários cobrem acento, espaços, sinal, virada de ano (dezembro e janeiro).
**Como verificar.** `pytest parser/tests/test_normalize.py`

### [ ] T17. Occurrence
**Objetivo.** Numerar lançamentos iguais (data, valor, tipo e descrição normalizada) dentro do mesmo extrato.
**Arquivos.** `parser/normalize.py`, `parser/tests/test_normalize.py`
**Pronto quando.** Os dois lançamentos idênticos do `itau_v1.pdf` saem com `occurrence` 1 e 2, e lançamentos diferentes ficam com 1.
**Como verificar.** `pytest parser/tests/test_normalize.py -k occurrence`

### [ ] T18. Conferência de saldo
**Objetivo.** Calcular `balances.check` com `Decimal`.
**Arquivos.** criar `parser/balances.py`, `parser/tests/test_balances.py`
**Pronto quando.** Testes de `ok`, `mismatch` e `unavailable`.
**Como verificar.** `pytest parser/tests/test_balances.py`

---

## Bloco E. CLI, JSON do contrato e golden files

### [ ] T19. Montagem do resultado
**Objetivo.** Juntar tudo num pipeline que devolve o dicionário do contrato em qualquer cenário.
**Arquivos.** criar `parser/result.py`, `parser/pipeline.py`, `parser/tests/test_result.py`
- todas as chaves sempre presentes, com `null` quando o status não é `success`
- `error` com `code` igual ao status e mensagem técnica sem dados do extrato
- `score` arredondado em duas casas para não variar entre máquinas
**Pronto quando.** Cada status do contrato gera um dicionário com as chaves certas.
**Como verificar.** `pytest parser/tests/test_result.py`

### [ ] T20. CLI
**Objetivo.** `python -m parser.index arquivo.pdf` imprime um único JSON e usa os exit codes do contrato.
**Arquivos.** `parser/index.py`, criar `parser/log.py`, `parser/tests/test_cli.py`
- JSON com ordem fixa de chaves, UTF-8 e quebra de linha no fim
- exit 0 com status conhecido, exit 1 só para bug
- log no stderr só com status, páginas, banco e tempo
**Pronto quando.** Teste roda a CLI num subprocesso e confere stdout, stderr e exit code.
**Como verificar.**
```bash
python -m parser.index parser/samples/itau_v1.pdf
python -m parser.index parser/samples/scanned.pdf; echo "exit $?"
pytest parser/tests/test_cli.py
```

### [ ] T21. Golden files e testes de ponta a ponta
**Objetivo.** Travar a saída com JSON esperado e provar que nada vaza para o log.
**Arquivos.** criar `parser/samples/itau_v1.expected.json` e os `.expected.json` dos casos de erro, `parser/tests/test_golden.py`
- `itau_v1.pdf` gera exatamente o `expected.json`, byte a byte
- rodar duas vezes gera a mesma saída
- `nubank_v1.pdf` gera `unsupported_version` com `bank.code` e `bank.layoutVersion` preenchidos
- `unknown_bank.pdf` gera `bank` null e o stderr mostra código e score do primeiro e do segundo colocados
- `unknown_bank.pdf`, `scanned.pdf`, `encrypted.pdf` e `invalid.pdf` geram o status certo
- nenhuma descrição, valor, agência ou conta do sintético aparece no stderr
**Pronto quando.** `pytest` inteiro passa.
**Como verificar.** `pytest -v`

### [ ] T22. Revisão final do README
**Objetivo.** README explica como instalar, rodar a CLI, gerar os sintéticos, rodar a calibração e os testes, e marca Itaú no checklist.
**Arquivos.** `README.md`
**Pronto quando.** Seguindo só o README, um venv novo roda a CLI e os testes.
**Como verificar.** Seguir o README num clone limpo.

---

## Bloco F. Depois

### [ ] T23. Modo fila com RabbitMQ
**Objetivo.** `python -m parser.worker` consome `statement.parse` e publica em `statement.parsed`, como no contrato.
**Arquivos.** criar `parser/worker.py`, `parser/tests/test_worker.py`, `docker-compose.yml` com RabbitMQ, adicionar `pika` com versão fixa
- ack só depois da confirmação da publicação
- `correlationId` em toda linha de log
- mensagem repetida reprocessa sem efeito colateral
**Pronto quando.** Teste com RabbitMQ local publica uma mensagem e recebe o resultado com o mesmo envelope.
**Como verificar.** `docker compose up -d rabbitmq && pytest parser/tests/test_worker.py`

### [ ] T24. Detectores BB e Inter (só identificação)
**Objetivo.** Reconhecer Banco do Brasil e Inter, mesmo sem extração.
**Arquivos.** `parser/samples/generate.py` (`bb_v1.pdf` e `inter_v1.pdf`), `parser/score/bb/` (`v1.py`), `parser/score/inter/` (`v1.py`), testes em `parser/tests/score/`
**Pronto quando.** Cada PDF sintético é reconhecido pelo próprio detector, fica baixo nos outros, e o classificador devolve `unsupported_version` para eles.
**Como verificar.** `pytest parser/tests/score/ parser/tests/test_classify.py`
