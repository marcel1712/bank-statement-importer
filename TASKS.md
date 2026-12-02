# Tarefas do parser

Plano baseado em `docs/contrato-parser.md`. Uma tarefa por sessão, na ordem abaixo.
Marque `[x]` quando a tarefa estiver pronta e os testes passarem.

Regras que valem para todas as tarefas
- Dinheiro sempre em `Decimal`, saída em string com ponto e duas casas.
- Nenhum conteúdo de extrato em log, print ou arquivo gerado.
- Falha conhecida vira `status`, exceção só para bug.
- Os PDFs de `pdf/` só são lidos pelo `parser.tools.inspect_layout`, que imprime estrutura mascarada. Nunca extrair texto bruto deles. Testes usam só PDFs sintéticos de `parser/samples/`.
- Comentários curtos em inglês, no tom do `parser/study/script.py`.

Decisões aprovadas em 2026-12-02
- Banco reconhecido sem perfil de extração gera `unsupported_version`, com `bank.code` e `bank.layoutVersion` preenchidos e o resto `null`.
- Em `unknown_bank` o campo `bank` é `null`. O stderr registra código e score do primeiro e do segundo colocados.
- JSON com `indent=2`, chaves na ordem do contrato, UTF-8 sem escapar acentos, `score` com duas casas e quebra de linha no fim.
- Python 3.10.
- Até segunda só Itaú (completo) e Nubank (identificação). BB e Inter ficam para depois do worker.
- Itaú v2 com aplicação automática (`SALDO APLIC AUT MAIS`) tem `opening` = `Saldo anterior`, `closing` = `Saldo em C/C` e `check` = `unavailable`, porque o banco move dinheiro para a aplicação e credita rendimento sem imprimir como lançamento (decidido em 2026-12-02). As versões continuam v1 = Lançamentos e v2 = mensal, mesmo com os arquivos de `pdf/itau/` nomeados ao contrário.
- BB tem duas versões. v1 é o extrato "Consultas" do internet banking (impressão do Chrome e download iText têm a mesma tabela), v2 é o layout do PDFium. O Inter fica sem detector até existir um extrato real em `pdf/inter/` (decidido em 2026-12-02).
- Layout identificado em que a conta (ou o período, quando também não há lançamentos) não aparece na região do perfil vira `unsupported_version`, com `bank` preenchido.
- Itaú v1 é a exportação "Lançamentos" do internet banking. Itaú v2 é o extrato mensal (eStatements), só identificação por enquanto.
- Zona confiável não é só porcentagem da página. Cabeçalho confiável é o que fica acima da linha de títulos das colunas na página 1, mais as linhas repetidas na mesma posição em todas as páginas. Linha com cara de lançamento (data e valor) é sempre corpo, em qualquer posição.
- Nome de fonte é sinal forte. `producer` é sinal fraco, porque vários bancos usam o mesmo gerador.
- PDFs sintéticos não embutem fontes proprietárias. O peso das fontes é testado com objetos `Features` montados à mão.

---

## Referência. Estrutura dos layouts reais

Levantada com `inspect_layout` em 2026-12-02. Só estrutura, nenhum dado de cliente.

**Itaú v1, "Lançamentos"**
- metadados `producer=openhtmltopdf.com`, `title=Lançamentos`
- fonte `ItauDisplay-Regular` (9.0 no corpo)
- página 1 com nome e CNPJ do cliente, depois `Agência 9999 Conta 9999999-9`
- títulos `Data | Lançamentos | Razão Social | CNPJ/CPF | Valor (R$) | Saldo (R$)`
- colunas aproximadas, data x0≈35, lançamento x0≈90, razão social x0≈230, CNPJ/CPF x0≈365, valor x1≈510, saldo x1≈560
- datas `dd/mm/aaaa`, uma coluna de valor com sinal, linhas `SALDO TOTAL DISPONÍVEL DIA` com saldo
- páginas de continuação começam direto com lançamentos, sem cabeçalho repetido
- última página tem bloco fixo com Central, SAC, Ouvidoria e deficiente auditivo
- as colunas Razão Social e CNPJ/CPF são de terceiros e nunca são lidas

**Itaú v2, extrato mensal**
- metadados `creator=eStatements`, `producer=PDF Export`
- fontes `MyriadPro-*` e `POSTP_Novo_ExtCons`
- cabeçalho repetido `extrato mensal` e `ag 9999 cc 99999-9 <mês> 9999` (o período é o mês do cabeçalho)
- página 1 com bloco do cliente, resumo e legenda à esquerda (x 56–160). Tabela `Conta Corrente | Movimentação` com títulos em y 587, nas outras páginas em y 85
- títulos `data | descrição | entradas R$ (créditos) | saídas R$ (débitos) | saldo R$`, data x 150, descrição x 208, entradas terminam em ~396, saídas em ~456, saldo em ~549
- datas `dd/mm` sem ano e só na primeira linha do dia, descrições de uma linha
- `Saldo anterior`, `SALDO APLIC AUT MAIS` por dia (saldo da aplicação automática), `Saldo em C/C` e `Saldo final` (= C/C + aplicação)
- depois de `Saldo final` vêm lançamentos futuros, rendimentos e cheque especial, com valores nas mesmas colunas

**Nubank v1**
- metadados `producer=openhtmltopdf.com` (o mesmo do Itaú v1)
- fontes `Graphik-*` e `GraphikApp-*`
- cabeçalho repetido com CNPJ, `Agência 9999 Conta 999999999-9`
- sem linha de títulos de colunas, lançamentos agrupados por dia
- rodapé da página 1 com `ouvidoria@nubank.com.br` e `Extrato gerado dia ...`

**BB v1, "Consultas" do internet banking**
- impressão do Chrome (`producer=Skia/PDF`, `title=Banco do Brasil`, cabeçalho do navegador `dd/mm/aaaa, hh:mm Banco do Brasil` em toda página) ou download iText (sem título)
- cabeçalho `Consultas - Extrato de conta corrente`
- títulos `Dt. balancete | Dt. movimento | Ag. origem | Lote | Histórico | Documento | Valor R$ | Saldo`
- rodapé do download iText com `Central de Atendimento BB` e `Ouvidoria BB`

**BB v2, PDFium**
- `producer=PDFium`, `creator=PDFium`, nenhum texto com o nome do banco
- cabeçalho repetido `Extrato de Conta Corrente`, `Cliente ...`, `Agência: 999-9 Conta: 99999-9`
- títulos `Dia | Lote | Documento | Histórico | Valor`, valores com `(+)` e `(-)` e linhas `Saldo do dia`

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

### [x] T02. Script de calibração para PDFs reais
**Objetivo.** Ter um script que imprime só a estrutura de um PDF real, para o gerador sintético e os detectores imitarem o layout de verdade.
**Arquivos.** criar `parser/tools/inspect_layout.py`
- imprime metadados técnicos (producer, creator, formato), tamanho da página, quantidade de páginas, nomes e tamanhos de fontes
- imprime coordenadas dos blocos por zona (cabeçalho 15%, corpo, rodapé 10%) e quais blocos se repetem em todas as páginas
- imprime texto só de cabeçalho, rodapé e linha de títulos de colunas, com todo dígito trocado por `9` e palavras desconhecidas mascaradas
- nunca imprime texto do corpo, valores, nomes ou números de conta
**Pronto quando.** Rodando no `parser/samples/exstatement.pdf` a saída não tem nenhum dígito real nem texto do corpo. Teste automático confere isso num PDF sintético.
**Como verificar.**
```bash
python -m parser.tools.inspect_layout parser/samples/exstatement.pdf
```

### [x] T02b. Máscara de letras soltas no inspector
**Objetivo.** Parar de vazar iniciais de nomes (como `M. O. D. J.`), que hoje passam porque letra solta não é mascarada.
**Arquivos.** `parser/tools/inspect_layout.py`, `parser/tests/test_inspect_layout.py`
- letra solta vira `*`, com exceção de padrões fixos como `S.A.` e `R$`
- cabeçalho e rodapé também passam a mascarar linhas com cara de lançamento (data e valor), que só mostram o formato
**Pronto quando.** Teste com um nome em iniciais inventadas não encontra as iniciais na saída, e `S.A.` continua aparecendo.
**Como verificar.** `pytest parser/tests/test_inspect_layout.py`

### [x] T03. Gerador do PDF sintético Itaú v1 ("Lançamentos")
**Objetivo.** Criar um PDF fictício e determinístico com a estrutura do Itaú v1 descrita na referência acima.
**Arquivos.** criar `parser/samples/__init__.py`, `parser/samples/generate.py`, o PDF gerado `parser/samples/itau_v1.pdf` e `parser/tests/test_samples.py`
- metadados `producer=openhtmltopdf.com` e `title=Lançamentos`, com data de criação fixa e sem novo `/ID` para o hash ficar estável
- página 1 com empresa e CNPJ inventados, `Agência 9999 Conta 9999999-9` inventados e a linha de títulos das colunas
- 3 páginas, continuação começando direto com lançamentos, bloco de SAC e Ouvidoria só no fim
- colunas nas posições aproximadas da referência, valor com sinal alinhado à direita
- saldo anterior, linhas `SALDO TOTAL DISPONÍVEL DIA` e saldo final batendo com os lançamentos
- colunas Razão Social e CNPJ/CPF preenchidas com dados inventados, para provar depois que nunca são lidas
- dois lançamentos idênticos no mesmo dia, para testar `occurrence`
- uma descrição com nome de outro banco (`PIX nubank.com.br`) logo no topo de uma página de continuação
- uma descrição quebrada em duas linhas
**Pronto quando.** Rodar o gerador duas vezes produz o mesmo SHA-256, e o `inspect_layout` no sintético mostra os mesmos títulos de colunas e o mesmo formato de conta da referência.
**Como verificar.**
```bash
python -m parser.samples.generate && sha256sum parser/samples/*.pdf
python -m parser.samples.generate && sha256sum parser/samples/*.pdf
python -m parser.tools.inspect_layout parser/samples/itau_v1.pdf
pytest parser/tests/test_samples.py
```

### [x] T04. PDFs sintéticos de casos de borda e outros layouts
**Objetivo.** Ter um PDF para cada caminho de erro e para cada detector.
**Arquivos.** estender `parser/samples/generate.py` e `parser/tests/test_samples.py`
- `nubank_v1.pdf` com o mesmo `producer` do Itaú v1, rodapé com `ouvidoria@nubank.com.br`, sem linha de títulos, e a armadilha `PIX itau.com.br/empresas` duas vezes, uma no meio do corpo e outra no topo de uma página de continuação
- `itau_v2.pdf` no estilo extrato mensal, só o suficiente para a identificação
- `unknown_bank.pdf` no estilo "Banco Exemplo S.A."
- `ambiguous.pdf` com sinais fracos de dois bancos
- `scanned.pdf` só com imagem, sem camada de texto
- `encrypted.pdf` com senha. A criptografia sorteia o vetor de inicialização, então ele só é gerado quando não existe e os testes conferem as propriedades dele em vez dos bytes
- `invalid.pdf` que não é PDF
**Pronto quando.** Todos são gerados por script, com hash estável (menos o `encrypted.pdf`), e nenhum usa dado real.
**Como verificar.** `python -m parser.samples.generate && pytest parser/tests/test_samples.py`

---

## Bloco B. Leitura de zonas e features (fase 1, sem dados do cliente)

### [x] T05. Abrir o PDF e classificar falhas de arquivo
**Objetivo.** `reader.py` abre o PDF e devolve um status conhecido em vez de exceção.
**Arquivos.** `parser/reader.py`, `parser/status.py`, `parser/tests/test_reader.py`
- `invalid_pdf`, `encrypted` e `no_text_layer` (nenhuma página com texto)
- PDF que o MuPDF precisou reparar (arquivo cortado) também vira `invalid_pdf`, para não devolver extrato pela metade
- avisos do MuPDF desligados, para não sujar o stderr
- arquivo inexistente continua sendo exceção, porque é erro de quem chamou
- SHA-256 do arquivo e quantidade de páginas
**Pronto quando.** Cada PDF de borda da T04 gera o status certo.
**Como verificar.** `pytest parser/tests/test_reader.py`

### [x] T06. Linhas, zonas confiáveis e metadados
**Objetivo.** Trazer as ideias do `study/script.py` para código limpo, sem estado global, com a regra de zona confiável das decisões.
**Arquivos.** `parser/reader.py`, `parser/tests/test_reader.py`
- linhas com bbox, fonte e tamanho, juntando as que estão na mesma altura (como o `merge_rows` do inspector)
- linhas repetidas na mesma posição em todas as páginas
- cabeçalho confiável acima da linha de títulos da página 1, ou acima do primeiro lançamento quando não há títulos
- linha com cara de lançamento vai para o corpo em qualquer posição
- porcentagem da página fica só como limite máximo do cabeçalho e do rodapé
- metadados técnicos, fontes e tamanho da página
- `has_date`, `has_money` e `is_column_title` foram adiantados no `parser/patterns.py` porque esta tarefa depende deles
**Pronto quando.** No `itau_v1.pdf` o topo das páginas de continuação cai no corpo, e no `nubank_v1.pdf` o cabeçalho repetido e o rodapé saem como confiáveis.
**Como verificar.** `pytest parser/tests/test_reader.py`

### [x] T07. Padrões de texto
**Objetivo.** Regex de agência e conta, período, datas e valores em formato brasileiro.
**Arquivos.** `parser/patterns.py`, `parser/tests/test_patterns.py`
- formatos de conta dos layouts da referência (`Agência 9999 Conta 9999999-9`, `ag 9999 cc 99999-9`, `Agência 9999 Conta 999999999-9`), só verificando na fase 1 e extraindo na fase 2
- `1.250,50` e `-1.250,50` viram `Decimal`, nunca float
- datas `03/11/2026` e `03/11` com o ano vindo do período
- detector de linha com cara de lançamento, usado pela T06
**Pronto quando.** Testes cobrem formatos válidos, inválidos e o sinal negativo.
**Como verificar.** `pytest parser/tests/test_patterns.py`

### [x] T08. Features da fase 1
**Objetivo.** Montar o objeto `Features`, com as evidências separadas por zona, para os detectores usarem.
**Arquivos.** `parser/features.py`, `parser/tests/test_features.py`
- metadados, nomes de fontes, tamanho da página
- texto do cabeçalho confiável, do rodapé e das linhas repetidas
- títulos das colunas na ordem
- formato de agência e conta guardado só como forma mascarada (`agencia 9999 conta 9999999-9`), sem os números
- texto do corpo só em memória, marcado como evidência fraca
- todo texto normalizado sem acento, em minúsculas, com dinheiro como `<money>` e dígitos como `9`
- campos com valor padrão, para os testes montarem `Features` à mão
**Pronto quando.** `Features` do `itau_v1.pdf` não contém agência, conta nem valores, e o teste confere isso.
**Como verificar.** `pytest parser/tests/test_features.py`

---

## Bloco C. Identificação de banco e versão

### [x] T09. Base dos detectores e pesos
**Objetivo.** Definir o resultado de um detector e os pesos de cada tipo de evidência num lugar só.
**Arquivos.** `parser/score/base.py`, `parser/tests/score/test_base.py`
- `DetectorResult` com banco, versão, pontuação de 0 a 1 e as regras que casaram
- pesos fixos. Fonte, títulos de colunas, cabeçalho confiável e rodapé valem muito. Formato de conta vale médio. `producer` vale pouco. Corpo vale quase nada
- regras combinam como `1 − Π(1 − peso)`. Corpo, `producer` e conta no corpo contam uma vez só
- `Detector` com regras do banco e regras por versão. A versão só é escolhida se as regras dela sozinhas passarem de 0,25, senão fica `None` (vira `unsupported_version` na T12)
- `MIN_SCORE = 0.50`
**Pronto quando.** Texto no corpo sozinho nunca passa do limite mínimo de pontuação, e `producer` sozinho também não.
**Como verificar.** `pytest parser/tests/score/test_base.py`

### [x] T10. Detector Itaú v1 e v2
**Objetivo.** Árvore determinística do Itaú com os sinais da referência, primeiro metadados e fontes, depois cabeçalho e rodapé, depois títulos das colunas.
**Arquivos.** `parser/score/itau/__init__.py`, `v1.py`, `v2.py`, `parser/tests/score/test_itau.py`
- regra de títulos aceita a sequência contida na linha, para a legenda `A = agendamento` do v2
- nova regra `header_line` de linha exata, porque o Bradesco tem `Extrato Mensal / Por Período` no cabeçalho
- nos PDFs reais o Itaú v1 deu 0,79 e o v2 deu 0,86, o Nubank deu 0,05 e os outros bancos 0
**Pronto quando.** `itau_v1.pdf` dá itaú v1, `itau_v2.pdf` dá itaú v2, Nubank e unknown dão pontuação baixa. `Features` montado à mão com a fonte `ItauDisplay-Regular` sobe a pontuação do v1.
**Como verificar.** `pytest parser/tests/score/test_itau.py`

### [x] T11. Detector Nubank (só identificação)
**Objetivo.** Reconhecer o Nubank v1, que é o que o teste da armadilha do PIX precisa.
**Arquivos.** `parser/score/nubank/__init__.py`, `parser/score/nubank/v1.py`, `parser/tests/score/test_nubank.py`
- regras do banco, fonte `Graphik` e `ouvidoria@nubank.com.br` no rodapé confiável
- regras da v1, `producer`, formato da conta e `Extrato gerado dia` no rodapé
- nos PDFs reais o Nubank deu 0,78 na v1, o Itaú v1 deu 0,05 e os outros bancos 0
**Pronto quando.** `nubank_v1.pdf` é reconhecido como nubank v1 e fica baixo no detector do Itaú, e o Itaú fica baixo no detector do Nubank, mesmo com o `producer` igual. `Features` montado à mão com fontes `Graphik` sobe a pontuação do Nubank.
**Como verificar.** `pytest parser/tests/score/`

### [x] T12. Classificador e a armadilha do nome do banco
**Objetivo.** Rodar todos os detectores e escolher o vencedor só se a margem para o segundo for clara.
**Arquivos.** `parser/classify.py`, `parser/tests/test_classify.py`
- `unknown_bank` se ninguém passar do mínimo ou a margem for pequena
- `unsupported_version` se o banco for reconhecido mas nenhuma versão casar
- ordem estável no empate
- mínimo 0,50 e margem mínima de 0,25 para o segundo colocado
- nos PDFs reais os dois Itaú e o Nubank saíram certos e os outros 10 deram `unknown_bank`
**Pronto quando.** Passam os testes
- `nubank_v1.pdf` com `PIX itau.com.br/empresas` no corpo e no topo de uma página de continuação é classificado como nubank
- `itau_v1.pdf` com `PIX nubank.com.br` é classificado como itaú v1
- `ambiguous.pdf` e `unknown_bank.pdf` dão `unknown_bank`
- todos os outros sintéticos dão o banco e a versão certos
**Como verificar.** `pytest parser/tests/test_classify.py -v`

---

## Bloco D. Extração guiada pelo perfil (Itaú v1)

### [x] T13. Perfil do layout Itaú v1
**Objetivo.** Descrever em dados quais regiões podem ser lidas e onde ficam as colunas.
**Arquivos.** criar `parser/profiles/__init__.py` (busca por banco e versão), `parser/profiles/base.py`, `parser/profiles/itau_v1.py`, `parser/tests/test_profiles.py`, e ajustar `parser/samples/generate.py`
- medido no real com sondas mascaradas. Saldo inicial `SALDO ANTERIOR`, período na linha `Lançamentos do período: dd/mm/aaaa até dd/mm/aaaa`, bloco de resumo com saldo e limite acima dela
- colunas data 30–88, descrição 88–227,5, valor 450–512, saldo 512–566. A faixa 227,5–450 (Razão Social e CNPJ/CPF) nunca é lida
- região da conta só no lado direito do cabeçalho, sem o nome e o CNPJ do cliente
- o sintético ganhou o bloco de resumo, a linha do período e descrições de duas linhas centradas na data, como no real
- região da linha de agência e conta na página 1
- faixas de x das colunas data, lançamento, valor e saldo. Razão Social e CNPJ/CPF ficam fora de qualquer região
- rótulos de saldo inicial, de `SALDO TOTAL DISPONÍVEL DIA` e do saldo final, e linhas para ignorar
- se o rótulo do saldo inicial não estiver claro, rodar o inspector com `--allow` no PDF real e confirmar com o Marcel
**Pronto quando.** `get_profile("itau", "v1")` devolve o perfil e banco sem perfil devolve `None`.
**Como verificar.** `pytest parser/tests/test_profiles.py`

### [x] T14. Conta e período
**Objetivo.** Ler agência, conta e período só pelas regiões (`clip`) do perfil.
**Arquivos.** criar `parser/extract.py`, `parser/tests/test_extract.py`
- o Itaú v1 real imprime um período na página 1 (visto com `find_period` na T07), então o perfil lê esse período e o sintético precisa ganhar essa linha
- período tirado da primeira e da última data dos lançamentos só quando o layout não imprime o período
**Pronto quando.** No `itau_v1.pdf` saem a agência, a conta e o período inventados. Um teste confirma que o nome e o CNPJ do cliente nunca aparecem no resultado.
**Como verificar.** `pytest parser/tests/test_extract.py`

### [x] T15. Linhas de lançamentos
**Objetivo.** Montar as linhas da tabela em data, descrição e valor com a página de cada uma.
**Arquivos.** `parser/extract.py`, `parser/tests/test_extract.py`
- agrupar palavras por linha usando as faixas de coluna do perfil
- uma linha de lançamento começa numa célula de data com x0 abaixo de `date_x0_max` e precisa de valor ou saldo na mesma altura. O bloco final do real tem `Atualizado em dd/mm/aaaa` dentro da coluna de data, e uma descrição pode ter uma data no meio
- cada linha de descrição vai para a data mais próxima dentro de `row_reach`, porque no real a descrição de duas linhas fica uma acima e outra abaixo da data
- juntar descrição quebrada em duas linhas
- separar saldo inicial, saldos do dia e saldo final dos lançamentos
- ignorar bloco de SAC e Ouvidoria e linhas fora da tabela
- linha de descrição entre duas datas sempre vai para a mais próxima, e acima da primeira ou abaixo da última só dentro de `row_reach`. Assim descrições de três linhas também funcionam
- no Itaú v1 real, saldo anterior mais os 58 lançamentos batem com os 20 saldos do dia, sem nenhuma diferença
**Pronto quando.** A lista de linhas brutas do `itau_v1.pdf` bate com o que o gerador escreveu, na mesma ordem, e nenhuma Razão Social ou CNPJ/CPF inventado aparece.
**Como verificar.** `pytest parser/tests/test_extract.py`

### [x] T16. Normalização
**Objetivo.** Converter as linhas brutas nos campos do contrato.
**Arquivos.** criar `parser/normalize.py`, `parser/tests/test_normalize.py`
- valor zero vira `credit`, e o dígito verificador `X` (usado pelo BB) é mantido na conta
- no Itaú v1 real os 58 lançamentos normalizam sem erro e todas as datas caem dentro do período
- `amount` positivo em string com duas casas, `type` credit ou debit pelo sinal
- data ISO, com o ano tirado do período quando a linha só tem dia e mês (necessário no Itaú v2 depois)
- `normalizedDescription` em maiúsculas, sem acento, com espaços colapsados
- `account` só com dígitos e o hífen
**Pronto quando.** Testes unitários cobrem acento, espaços, sinal, virada de ano (dezembro e janeiro).
**Como verificar.** `pytest parser/tests/test_normalize.py`

### [x] T17. Occurrence
**Objetivo.** Numerar lançamentos iguais (data, valor, tipo e descrição normalizada) dentro do mesmo extrato.
**Arquivos.** `parser/normalize.py`, `parser/tests/test_normalize.py`
- `normalize_transactions` já devolve os lançamentos numerados, na ordem do PDF
- o Itaú v1 real não tem lançamentos repetidos, todos ficaram com `occurrence` 1
**Pronto quando.** Os dois lançamentos idênticos do `itau_v1.pdf` saem com `occurrence` 1 e 2, e lançamentos diferentes ficam com 1.
**Como verificar.** `pytest parser/tests/test_normalize.py -k occurrence`

### [x] T18. Conferência de saldo
**Objetivo.** Calcular `balances.check` com `Decimal`.
**Arquivos.** criar `parser/balances.py`, `parser/tests/test_balances.py`
- saldo final vem do rótulo de fechamento do perfil e, sem ele, do último saldo do dia
- saldos podem ser negativos (conta no cheque especial), só o `amount` dos lançamentos é sempre positivo
- o Itaú v1 real dá `ok`
**Pronto quando.** Testes de `ok`, `mismatch` e `unavailable`.
**Como verificar.** `pytest parser/tests/test_balances.py`

---

## Bloco E. CLI, JSON do contrato e golden files

### [x] T19. Montagem do resultado
**Objetivo.** Juntar tudo num pipeline que devolve o dicionário do contrato em qualquer cenário.
**Arquivos.** criar `parser/result.py`, `parser/pipeline.py`, `parser/tests/test_result.py`
- todas as chaves sempre presentes, com `null` quando o status não é `success`
- `error` com `code` igual ao status e mensagem técnica sem dados do extrato
- `score` arredondado em duas casas para não variar entre máquinas
- layout identificado mas sem conta na região do perfil vira `unsupported_version` com `bank` preenchido (decidido em 2026-12-02). Vale também para extrato sem período impresso e sem lançamentos
- nos PDFs reais o Itaú v1 dá `success` com 58 lançamentos e `check: ok`, Itaú v2 e Nubank dão `unsupported_version` e os outros 10 dão `unknown_bank`
**Pronto quando.** Cada status do contrato gera um dicionário com as chaves certas.
**Como verificar.** `pytest parser/tests/test_result.py`

### [x] T20. CLI
**Objetivo.** `python -m parser.index arquivo.pdf` imprime um único JSON e usa os exit codes do contrato.
**Arquivos.** `parser/index.py`, criar `parser/log.py`, `parser/tests/test_cli.py`
- JSON com ordem fixa de chaves, UTF-8 e quebra de linha no fim
- exit 0 com status conhecido, exit 1 só para bug
- log no stderr só com status, páginas, banco e tempo
- uma linha de log `chave=valor` com campos de uma lista fechada. Em bug, só o tipo da exceção e o arquivo e linha do nosso código, nunca a mensagem, que pode ter o caminho ou texto do PDF
**Pronto quando.** Teste roda a CLI num subprocesso e confere stdout, stderr e exit code.
**Como verificar.**
```bash
python -m parser.index parser/samples/itau_v1.pdf
python -m parser.index parser/samples/scanned.pdf; echo "exit $?"
pytest parser/tests/test_cli.py
```

### [x] T21. Golden files e testes de ponta a ponta
**Objetivo.** Travar a saída com JSON esperado e provar que nada vaza para o log.
**Arquivos.** criar `parser/samples/itau_v1.expected.json` e os `.expected.json` dos casos de erro, `parser/tests/test_golden.py`
- os `.expected.json` são montados pelo gerador a partir dos dados que ele escreveu no PDF, nunca a partir da saída do parser. Pontuações e mensagens ficam escritas à mão, então mudar um peso obriga a atualizar o golden
- `python -m parser.samples.generate` grava os PDFs e os `.expected.json`
- `itau_v1.pdf` gera exatamente o `expected.json`, byte a byte
- rodar duas vezes gera a mesma saída
- `nubank_v1.pdf` e `itau_v2.pdf` geram `unsupported_version` com `bank.code` e `bank.layoutVersion` preenchidos
- `unknown_bank.pdf` gera `bank` null e o stderr mostra código e score do primeiro e do segundo colocados
- `scanned.pdf`, `encrypted.pdf` e `invalid.pdf` geram o status certo
- nenhuma descrição, valor, agência, conta, Razão Social ou CNPJ/CPF do sintético aparece no stderr
**Pronto quando.** `pytest` inteiro passa.
**Como verificar.** `pytest -v`

### [x] T22. Revisão final do README
**Objetivo.** README explica como instalar, rodar a CLI, gerar os sintéticos, rodar a calibração e os testes, e marca Itaú no checklist.
**Arquivos.** `README.md`
**Pronto quando.** Seguindo só o README, um venv novo roda a CLI e os testes.
**Como verificar.** Seguir o README num clone limpo.
- verificado em 2026-12-02 num clone limpo com Python 3.10.12. 424 testes passam, a CLI bate com o golden e o gerador não muda nenhum arquivo

---

## Bloco F. Depois

### [x] T23. Modo fila com RabbitMQ
**Objetivo.** `python -m parser.worker` consome `statement.parse` e publica em `statement.parsed`, como no contrato.
**Arquivos.** criar `parser/worker.py`, `parser/tests/test_worker.py`, `docker-compose.yml` com RabbitMQ, adicionar `pika` com versão fixa
- ack só depois da confirmação da publicação
- `correlationId` em toda linha de log
- mensagem repetida reprocessa sem efeito colateral
- mensagem que não dá para processar (JSON inválido, campo faltando, arquivo inexistente ou bug) recebe nack sem requeue e vai para a dead letter queue `statement.parse.dlq` (decidido em 2026-12-02)
- `sha256` da mensagem diferente do arquivo não bloqueia nada, o resultado é publicado e o C# compara com `file.sha256` (decidido em 2026-12-02)
- se a publicação falhar, a mensagem volta para a fila com requeue, porque a falha é do broker e não da mensagem
**Pronto quando.** Teste com RabbitMQ local publica uma mensagem e recebe o resultado com o mesmo envelope.
**Como verificar.** `docker compose up -d rabbitmq && pytest parser/tests/test_worker.py`
- teste de integração e o processo `python -m parser.worker` verificados com o broker no ar. 444 testes passam

### [x] T24. Detector BB (só identificação)
**Objetivo.** Reconhecer o Banco do Brasil, mesmo sem extração.
**Arquivos.** `parser/samples/generate.py` (`bb_v1.pdf` e `bb_v2.pdf` com golden files), `parser/score/bb/` (`v1.py`, `v2.py`), `parser/classify.py`, `parser/tests/score/test_bb.py`
- regras do banco, `Banco do Brasil` no título dos metadados e no cabeçalho, `Ouvidoria BB` no rodapé
- v1 pelo cabeçalho `Consultas - Extrato de conta corrente` e pelos títulos. v2 pela linha exata `Extrato de Conta Corrente`, formato da conta, títulos e `producer`
- nos PDFs reais os três BB foram reconhecidos (Chrome 0,69 e iText 0,58 na v1, PDFium 0,68 na v2), sem falso positivo nos outros bancos
- o `unknown_bank.pdf` sintético passou a ter o BB em primeiro com 0,30 por causa de `Extrato de Conta Corrente`, e continua `unknown_bank`
**Pronto quando.** Cada PDF sintético é reconhecido pelo próprio detector, fica baixo nos outros, e o classificador devolve `unsupported_version` para eles.
**Como verificar.** `pytest parser/tests/score/ parser/tests/test_classify.py parser/tests/test_golden.py`

### [x] T25. Extração do Itaú v2 (extrato mensal)
**Objetivo.** Perfil e extração do extrato mensal, com entradas e saídas em colunas separadas e datas sem ano.
**Arquivos.** `parser/profiles/itau_v2.py`, `parser/profiles/base.py`, `parser/extract.py`, `parser/balances.py`, `parser/patterns.py`, `parser/samples/generate.py`, `parser/tests/test_itau_v2.py` e golden file do v2
- a abordagem agora é escolhida pelo perfil. v1 começa a linha pela data, v2 por qualquer valor, herda a data, lê entradas e saídas, tira o período do mês do cabeçalho, descarta o saldo da aplicação e para em `Saldo final`
- no real, o mensal dá `success` com 3 lançamentos e `check: unavailable`, e o Lançamentos continua com 58 e `ok`
- o sintético do v2 foi refeito igual ao real, com bloco do cliente, legenda, datas herdadas, aplicação automática e as seções depois de `Saldo final`
**Pronto quando.** `itau_v2.pdf` gera `success` com o JSON esperado.
**Como verificar.** `pytest -v`

### [ ] T26. Detector Inter (só identificação)
**Objetivo.** Reconhecer o Inter, mesmo sem extração.
**Arquivos.** `parser/samples/generate.py` (`inter_v1.pdf` e golden file), `parser/score/inter/` (`v1.py`), `parser/classify.py`, `parser/tests/score/test_inter.py`
- espera um extrato real em `pdf/inter/` para calibrar com o inspector mascarado. Sem ele não há regras, para não inventar o layout
**Pronto quando.** O sintético é reconhecido como inter v1, fica baixo nos outros detectores e o real é reconhecido sem falso positivo.
**Como verificar.** `pytest parser/tests/score/ parser/tests/test_classify.py parser/tests/test_golden.py`

### [x] T27. Dockerfile do parser
**Objetivo.** O serviço em C# conseguir subir o modo fila pelo Docker Compose.
**Arquivos.** criar `Dockerfile`, `.dockerignore`, `parser/tests/test_docker.py`, serviço `parser` no `docker-compose.yml`
- Python 3.10 slim, `requirements.txt` com versões fixas, só a pasta `parser/`, usuário sem privilégios, comando `python -m parser.worker` e `RABBITMQ_URL` por variável de ambiente
- o `.dockerignore` ignora tudo e libera só `requirements.txt` e `parser/`, e ainda barra `pdf/`, PDFs, `.txt` gerados, `.git`, `.venv` e caches
- o serviço espera o RabbitMQ saudável, tem `restart: unless-stopped` e monta o volume `statement-uploads` em `/data/uploads` somente leitura
- o healthcheck do RabbitMQ passou a usar `check_port_connectivity`, que só fica saudável quando a porta AMQP aceita conexão
- `init: true` para o `docker stop` encerrar o worker na hora
**Pronto quando.** A imagem sobe pelo compose, consome uma mensagem e não contém nenhum extrato.
**Como verificar.** `pytest parser/tests/test_docker.py` e `docker compose up -d --build`
