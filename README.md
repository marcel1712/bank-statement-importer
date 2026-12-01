# bank-statement-importer

## Bank and payment platform support checklist

- [ ] Itaú
- [ ] Nubank
- [ ] Banco do Brasil (BB)
- [ ] C6 Bank
- [ ] Inter
- [ ] Santander
- [ ] Bradesco
- [ ] InfinitePay
- [ ] Sicoob
- [ ] Caixa Econômica Federal
- [ ] Sicredi
- [ ] Banco do Nordeste
- [ ] Banrisul
- [ ] BRB — Banco de Brasília
- [ ] BTG Pactual
- [ ] Safra
- [ ] Banco Original
- [ ] PagBank
- [ ] Mercado Pago
- [ ] PicPay
- [ ] Stone
- [ ] Cora
- [ ] Asaas

## Project structure

The production parser is scaffolded; implementation and tests are pending.
Learning experiments are preserved in `parser/study/script.py`.

```text
api/                      Future TypeScript API
parser/
  index.py                PDF path input and result output
  reader.py               PDF reading, zones, and repeated blocks
  features.py             Extracted-feature dataclass
  patterns.py             Agency and account regex
  classify.py             Detector selection and unknown fallback
  score/
    base.py               Shared detector result dataclass
    itau/                 Bank detector with v1.py and v2.py
    nubank/               Bank detector with v1.py
    bb/                   Banco do Brasil detector
    inter/                Inter detector
  study/                  Learning scripts
  tests/                  Reader, patterns, classification, and bank tests
  samples/                Synthetic PDF fixtures only (committed)
pdf/                      Real statements (ignored by Git)
```

Keep real statements in `pdf/`. Only entirely fictional PDFs belong in
`parser/samples/`; this folder starts empty. Generated `*.txt` output and Python
bytecode caches are ignored. `requirements.txt` is exempt from the text-file rule.
