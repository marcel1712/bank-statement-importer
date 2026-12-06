# Contrato do parser Python (v2)

Este documento define o que o parser em Python precisa entregar para a API em C# conseguir usar o resultado sem adaptação. Pode ser passado direto para o agente que for escrever o código.

## Papel de cada lado

```text
Funcionário ──► API C# (.NET 10)
                 │ valida PDF, calcula SHA-256, cria Importação no SQL Server
                 │ salva o arquivo no S3 com a chave uploads/<sha256>.pdf
                 ▼
            RabbitMQ  fila statement.parse
                 ▼
            Parser Python (este repositório, pasta parser/)
                 │ classifica banco e versão, extrai conta, período e lançamentos
                 ▼
            RabbitMQ  fila statement.parsed
                 ▼
            Worker C#
                   grava lançamentos com chave única, atualiza status, registra log
```

O parser **só lê o PDF e devolve dados estruturados**. Ele não acessa banco de dados, não decide o que é duplicado e não sabe nada de usuário. Persistência, duplicidade, autenticação e auditoria ficam no C#.

## Regras que não podem ser quebradas

1. **Dinheiro nunca é float.** Valores saem como string decimal com ponto e duas casas (`"1250.50"`). O C# converte para `decimal`.
2. **Datas em ISO 8601** (`"2026-11-03"`).
3. **Saída determinística.** O mesmo PDF gera sempre o mesmo JSON, byte a byte (mesma ordem de lançamentos, mesmas chaves).
4. **Nada do conteúdo do extrato em log.** Logs e stderr só podem ter código de erro, quantidade de páginas, banco detectado e tempo. Nunca descrição, valor, nome, agência ou conta.
5. **Só dados fictícios no repositório.** PDFs reais ficam em `pdf/` (ignorado pelo Git). Testes usam PDFs sintéticos gerados por script em `parser/samples/`.
6. **Falha conhecida não é exceção.** Banco desconhecido, PDF sem texto ou criptografado viram `status` no JSON. Exceção só para bug.

## Modo CLI (hoje)

```bash
python -m parser.index caminho/do/extrato.pdf
```

- Imprime **um único JSON** no stdout.
- Exit code `0` sempre que conseguiu produzir o JSON, inclusive com `status` de erro conhecido.
- Exit code `1` só em erro inesperado (bug). Nesse caso stderr tem a mensagem técnica, sem conteúdo do extrato.

## Formato da saída

```json
{
  "schemaVersion": "1.0",
  "parserVersion": "0.1.0",
  "status": "success",
  "error": null,
  "file": { "sha256": "9f2c...", "pages": 3 },
  "bank": {
    "code": "itau",
    "layoutVersion": "v1",
    "score": 0.92,
    "runnerUp": { "code": "nubank", "score": 0.10 }
  },
  "account": { "agency": "1234", "number": "56789-0" },
  "period": { "start": "2026-11-01", "end": "2026-11-30" },
  "balances": { "opening": "1000.00", "closing": "1250.50", "check": "ok" },
  "transactions": [
    {
      "index": 0,
      "page": 1,
      "date": "2026-11-03",
      "description": "PIX RECEBIDO CLIENTE EXEMPLO",
      "normalizedDescription": "PIX RECEBIDO CLIENTE EXEMPLO",
      "amount": "350.50",
      "type": "credit",
      "occurrence": 1
    }
  ]
}
```

### Campos

| Campo | Regra |
|---|---|
| `status` | `success`, `unknown_bank`, `unsupported_version`, `no_text_layer` (PDF escaneado), `encrypted`, `invalid_pdf` |
| `error` | `null` no sucesso. Senão `{ "code": "<mesmo do status>", "message": "<texto técnico sem dados do extrato>" }` |
| `bank.code` | minúsculo, sem acento: `itau`, `nubank`, `bb`, `inter` |
| `bank.score` | 0 a 1. Se a diferença para o `runnerUp` não for clara, o status é `unknown_bank` |
| `account` | só dígitos e o hífen do dígito verificador |
| `amount` | sempre positivo. O sentido vai em `type` (`credit` ou `debit`) |
| `normalizedDescription` | maiúsculas, sem acento, espaços múltiplos viram um, sem espaços nas pontas |
| `occurrence` | começa em 1. Se houver dois lançamentos iguais (mesma data, valor, tipo e descrição normalizada) no mesmo extrato, o segundo tem `2`. É isso que permite ao C# diferenciar duas compras idênticas no mesmo dia de um lançamento duplicado |
| `balances.check` | `ok` se saldo inicial + créditos − débitos = saldo final, `mismatch` se não bater, `unavailable` se o extrato não tiver os saldos |
| `index` | ordem em que o lançamento aparece no PDF |

Quando `status` não for `success`, `bank`, `account`, `period`, `balances` e `transactions` podem vir `null`, mas as chaves continuam presentes.

## Como o C# vai usar isso

- **Chave de duplicidade** de cada lançamento, calculada no C#:
  `SHA-256(agency | number | date | amount | type | normalizedDescription | occurrence)`
  com índice único em (conta, chave). Reenviar o mesmo extrato, ou um extrato de período sobreposto, não duplica nada.
- `balances.check = mismatch` marca a importação para revisão humana em vez de concluir sozinha.
- `status` diferente de `success` vira estado `Erro` na importação, com o código mostrado para o usuário.

## Modo fila (sexta)

`python -m parser.worker` consome `statement.parse` e publica em `statement.parsed`.

Mensagem de entrada:

```json
{ "importId": "uuid", "storageKey": "uploads/<sha256>.pdf", "sha256": "...", "correlationId": "uuid" }
```

Mensagem de saída: o mesmo envelope com o JSON acima no campo `result`.

- O parser baixa o PDF do bucket pela `storageKey` e lê os bytes em memória, sem gravar em disco. Ele só tem permissão de leitura no bucket.
- `storageKey` precisa ser exatamente `uploads/` + 64 caracteres hex minúsculos + `.pdf`. Qualquer outra coisa é mensagem inválida e vai para a DLQ sem chegar ao bucket.
- Objeto que não existe no bucket também vai para a DLQ.
- Configuração por ambiente: `S3_BUCKET` (obrigatório), `S3_ENDPOINT_URL` (só para o emulador local) e as credenciais pela cadeia padrão da AWS. Na AWS as credenciais vêm do papel do contêiner.

### Mudança da v1 para a v2

O envelope trocou `filePath` (caminho num volume compartilhado) por `storageKey` (chave no S3). O JSON do resultado não mudou e continua com `schemaVersion` 1.0. Os dois lados precisam subir juntos, porque um parser v1 recusa a mensagem v2 por falta de `filePath` e o contrário também.

- `ack` só depois que a publicação em `statement.parsed` for confirmada.
- A mesma mensagem pode chegar duas vezes. Como o parser é determinístico e não grava nada, reprocessar é seguro. Quem garante que não duplica é o C#.
- O `correlationId` aparece em toda linha de log, para seguir uma importação pelos três serviços.

## O que fazer hoje (ordem)

1. `requirements.txt` com versões fixas (pymupdf, pytest) e a versão do Python anotada no README.
2. Script `parser/samples/generate.py` que cria um PDF sintético no layout do banco que você já conhece, com dados inventados.
3. `reader.py` com zonas (cabeçalho, corpo, rodapé), blocos repetidos e metadados, aproveitando o `study/script.py`.
4. `patterns.py` com agência, conta e período.
5. `classify.py` e um detector completo para **um** banco e versão, com fallback `unknown_bank`.
6. Extração de lançamentos para esse mesmo banco, com `normalizedDescription`, `occurrence` e `balances.check`.
7. `index.py` montando o JSON deste contrato.
8. Testes com pytest: PDF sintético gera exatamente o JSON esperado (arquivo `expected.json` ao lado), um PDF de outro banco gera `unknown_bank`, um PDF sem texto gera `no_text_layer`.
9. Atualizar o README trocando "Future TypeScript API" por "API em C# / .NET 10".

Segundo banco, PDF escaneado e OCR ficam para depois.
