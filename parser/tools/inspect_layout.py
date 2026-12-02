"""Print only the structure of a statement PDF so a real layout can be calibrated safely.

Run with python -m parser.tools.inspect_layout path/to/statement.pdf

The output is meant to be reviewed by a person before it is shared.
Every digit becomes 9 and every word outside a fixed layout vocabulary becomes ***.
Body text is never printed, only counts and column positions.
"""
import argparse
import re
import sys
import unicodedata
from collections import Counter, defaultdict

import pymupdf

# words that show up in the fixed parts of a statement layout
# anything else could be a name or an address so it gets masked
LAYOUT_WORDS = {
    # bank and product names
    "banco", "bank", "itau", "unibanco", "personnalite", "nubank", "nu", "pagamentos",
    "brasil", "inter", "sa", "ip", "instituicao", "pagamento", "financeira",
    # statement labels
    "extrato", "extratos", "conta", "contas", "corrente", "poupanca", "agencia", "ag",
    "cc", "numero", "periodo", "mensal", "consolidado", "movimentacao", "movimentacoes",
    "lancamento", "lancamentos", "lanc", "data", "datas", "descricao", "historico",
    "valor", "valores", "saldo", "saldos", "anterior", "inicial", "final", "total",
    "totais", "entradas", "saidas", "entrada", "saida", "credito", "creditos", "debito",
    "debitos", "documento", "doc", "dcto", "tipo", "detalhe", "detalhes", "disponivel",
    "bloqueado", "limite", "cheque", "especial", "juros", "iof", "tarifa", "tarifas",
    "rendimento", "rendimentos", "aplicacao", "resgate", "pagina", "pag", "emitido",
    "emissao", "gerado", "impresso", "hora", "horario", "dia", "dias", "mes", "ano",
    "cpf", "cnpj", "nome", "cliente", "titular", "razao", "social", "empresa",
    # customer service footers
    "ouvidoria", "sac", "atendimento", "central", "relacionamento", "deficiente",
    "auditivo", "fala", "capitais", "regioes", "metropolitanas", "demais", "localidades",
    "duvidas", "reclamacoes", "cancelamentos", "informacoes", "consulte", "acesse",
    "app", "internet", "site", "www", "http", "https", "com", "br",
    # months and weekdays
    "janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto",
    "setembro", "outubro", "novembro", "dezembro", "jan", "fev", "mar", "abr", "mai",
    "jun", "jul", "ago", "set", "out", "nov", "dez",
    # small connecting words and currency
    "de", "da", "do", "das", "dos", "a", "o", "as", "os", "e", "em", "no", "na", "nos",
    "nas", "para", "por", "com", "ate", "seu", "sua", "r", "rs", "h",
}

# fixed tokens made of single letters that are safe to show
FIXED_TOKENS = {"s.a.", "s.a", "s/a", "r$", "(r$)"}

# rows this close to a transaction row in the header or footer are treated as part of it
# because long descriptions wrap into a second line
TABLE_MARGIN = 12

# words that usually form the title row of the transactions table
COLUMN_WORDS = {
    "data", "lancamento", "lancamentos", "lanc", "descricao", "historico", "valor",
    "saldo", "documento", "doc", "dcto", "entradas", "saidas", "credito", "debito",
    "movimentacao", "tipo", "detalhe",
}

DATE_RE = re.compile(r"^\d{2}/\d{2}(/\d{2,4})?$")
MONEY_RE = re.compile(r"^(R\$)?-?[\d.]*\d,\d{2}-?[CD]?$")
LETTERS_RE = re.compile(r"[^\W\d_]+")
# a lone letter followed by a dot, like the J. in a shortened name
INITIAL_RE = re.compile(r"(?<![^\W\d_])[^\W\d_]\.")


def fold(text: str) -> str:
    # compare without accents and case so Agência and AGENCIA are the same word
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def mask_text(text: str, extra_words: set) -> str:
    allowed = LAYOUT_WORDS | extra_words
    out = []
    for token in text.split():
        # even with the digits masked the shape of a value tells its size
        if MONEY_RE.match(token.strip(".:;()")):
            out.append("<money>")
            continue
        folded = fold(token)
        if folded.strip(",;:|") in FIXED_TOKENS:
            out.append(token)
            continue
        runs = LETTERS_RE.findall(folded)
        safe = not INITIAL_RE.search(folded) and all(run in allowed for run in runs)
        if safe:
            out.append(re.sub(r"\d", "9", token))
        elif runs and all(len(run) == 1 for run in runs):
            # initials of a name leak too much even one letter at a time
            out.append("*")
        else:
            out.append("***")
    return " ".join(out)


def zone_of(y0: float, y1: float, height: float, header_ratio: float, footer_ratio: float) -> str:
    # same rule as the study script, a line crossing a limit stays in the body
    if y1 <= height * header_ratio:
        return "header"
    if y0 >= height * (1 - footer_ratio):
        return "footer"
    return "body"


def page_lines(page):
    # dict mode gives each line with its spans, so we get the fonts and sizes together
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            yield {
                "bbox": tuple(round(v) for v in line["bbox"]),
                "text": " ".join(s["text"].strip() for s in spans),
                "fonts": [(s["font"], round(s["size"], 1), bool(s["flags"] & 16)) for s in spans],
            }


def merge_rows(lines, tolerance=2.0):
    # pdf writers often put each column title in its own line
    # so lines sitting at the same height are joined into one row
    rows = []
    for line in sorted(lines, key=lambda l: ((l["bbox"][1] + l["bbox"][3]) / 2, l["bbox"][0])):
        center = (line["bbox"][1] + line["bbox"][3]) / 2
        if rows and abs(center - rows[-1]["center"]) <= tolerance:
            rows[-1]["lines"].append(line)
        else:
            rows.append({"center": center, "lines": [line]})
    merged = []
    for row in rows:
        parts = sorted(row["lines"], key=lambda l: l["bbox"][0])
        bbox = (
            min(p["bbox"][0] for p in parts), min(p["bbox"][1] for p in parts),
            max(p["bbox"][2] for p in parts), max(p["bbox"][3] for p in parts),
        )
        merged.append({"bbox": bbox, "text": " ".join(p["text"] for p in parts)})
    return merged


def classify_word(word: str) -> str:
    if DATE_RE.match(word):
        return "date"
    if MONEY_RE.match(word):
        return "money"
    return "text"


def looks_like_transaction(text: str) -> bool:
    kinds = {classify_word(w.strip(".:;()")) for w in text.split()}
    return "date" in kinds and "money" in kinds


def row_shape(text: str) -> str:
    # only the order of dates, text and money is shown, never the words
    shape = []
    for word in text.split():
        kind = classify_word(word.strip(".:;()"))
        if not shape or shape[-1] != kind:
            shape.append(kind)
    return " ".join(f"<{kind}>" for kind in shape)


def is_column_title(text: str) -> bool:
    words = set(LETTERS_RE.findall(fold(text)))
    return len(words & COLUMN_WORDS) >= 2


def print_metadata(doc, extra_words):
    meta = doc.metadata or {}
    print("== metadata")
    # producer and creator are software names, so only the digits are hidden
    for key in ("format", "producer", "creator"):
        print(f"{key}: {re.sub(r'[0-9]', '9', meta.get(key) or '')}")
    # these fields can carry a customer name, so they go through the full mask
    for key in ("title", "author", "subject", "keywords"):
        print(f"{key}: {mask_text(meta.get(key) or '', extra_words)}")
    print(f"has_creation_date: {bool(meta.get('creationDate'))}")
    print(f"has_mod_date: {bool(meta.get('modDate'))}")


def inspect(doc, header_ratio, footer_ratio, max_pages, extra_words):
    page_count = doc.page_count
    pages = range(min(page_count, max_pages) if max_pages else page_count)

    print("== document")
    print(f"pages: {page_count}")
    sizes = Counter((round(doc[i].rect.width), round(doc[i].rect.height)) for i in pages)
    for (w, h), n in sorted(sizes.items()):
        print(f"page_size: {w} x {h} ({n} pages)")
    print_metadata(doc, extra_words)

    fonts = defaultdict(Counter)
    positions = defaultdict(set)
    masked_by_position = {}
    column_titles = {}
    body_columns = Counter()
    body_lines = 0
    text_pages = 0

    for i in pages:
        page = doc[i]
        height = page.rect.height
        lines = list(page_lines(page))
        if lines:
            text_pages += 1
        body = []
        edges = {"header": [], "footer": []}
        for line in lines:
            x0, y0, x1, y1 = line["bbox"]
            zone = zone_of(y0, y1, height, header_ratio, footer_ratio)
            for font in line["fonts"]:
                fonts[zone][font] += 1
            if zone == "body":
                body.append(line)
            else:
                edges[zone].append(line)

        for zone, zone_lines in edges.items():
            rows = merge_rows(zone_lines)
            # when the table runs into the header or footer zone those rows are
            # transactions, so they only show their shape
            table = [r for r in rows if looks_like_transaction(r["text"])]
            if table:
                top = min(r["bbox"][1] for r in table) - TABLE_MARGIN
                bottom = max(r["bbox"][3] for r in table) + TABLE_MARGIN
            for row in rows:
                key = (zone, row["bbox"])
                positions[key].add(i)
                if table and row["bbox"][3] >= top and row["bbox"][1] <= bottom:
                    masked_by_position[key] = row_shape(row["text"])
                else:
                    masked_by_position[key] = mask_text(row["text"], extra_words)

        body_lines += len(body)
        for row in merge_rows(body):
            if is_column_title(row["text"]):
                masked = mask_text(row["text"], extra_words)
                column_titles.setdefault(masked, (i + 1, row["bbox"]))

        # the body only gives column positions, never the words themselves
        rows = defaultdict(list)
        for x0, y0, x1, y1, word, block_no, line_no, _ in page.get_text("words"):
            if zone_of(y0, y1, height, header_ratio, footer_ratio) == "body":
                rows[(block_no, line_no)].append((x0, x1, word))
        for words in rows.values():
            seen_text = False
            for x0, x1, word in words:
                kind = classify_word(word)
                if kind == "money":
                    # money is right aligned so the right edge is the stable one
                    body_columns[(kind, "x1", 5 * round(x1 / 5))] += 1
                elif kind == "date":
                    body_columns[(kind, "x0", 5 * round(x0 / 5))] += 1
                elif not seen_text:
                    # only the first text word of a row, where the description starts
                    body_columns[(kind, "x0", 5 * round(x0 / 5))] += 1
                    seen_text = True

    print("== text layer")
    print(f"pages_with_text: {text_pages} of {len(pages)} inspected")

    print("== fonts by zone (font, size, bold, spans)")
    for zone in ("header", "body", "footer"):
        for (name, size, bold), n in sorted(fonts[zone].items()):
            print(f"{zone}: {name} {size} bold={bold} x{n}")

    for zone in ("header", "footer"):
        print(f"== {zone} lines (page, bbox, masked text)")
        for (z, bbox), page_set in sorted(positions.items(), key=lambda kv: (min(kv[1]), kv[0][1][1], kv[0][1][0])):
            if z == zone:
                first = min(page_set) + 1
                print(f"p{first} {bbox} {masked_by_position[(z, bbox)]}")

    print("== repeated on every inspected page (zone, bbox, masked text)")
    for (zone, bbox), page_set in sorted(positions.items(), key=lambda kv: (kv[0][0], kv[0][1][1])):
        if len(page_set) == len(pages) and len(pages) > 1:
            print(f"{zone} {bbox} {masked_by_position[(zone, bbox)]}")

    print("== column title candidates (first page seen, bbox, masked text)")
    for masked, (page_no, bbox) in column_titles.items():
        print(f"p{page_no} {bbox} {masked}")

    print("== body columns (kind, edge, x, count)")
    print(f"body_lines: {body_lines}")
    for (kind, edge, x), n in sorted(body_columns.items(), key=lambda kv: kv[0][2]):
        # a single hit is noise and could point at one specific row
        if n >= 3:
            print(f"{kind} {edge}={x} x{n}")


def main(argv=None) -> int:
    arg_parser = argparse.ArgumentParser(
        prog="python -m parser.tools.inspect_layout",
        description="Print the structure of a statement PDF without its content.",
    )
    arg_parser.add_argument("pdf_path")
    arg_parser.add_argument("--header", type=float, default=0.15, help="header height as a fraction of the page")
    arg_parser.add_argument("--footer", type=float, default=0.10, help="footer height as a fraction of the page")
    arg_parser.add_argument("--pages", type=int, default=0, help="inspect only the first N pages")
    arg_parser.add_argument(
        "--allow", action="append", default=[],
        help="extra layout word to keep unmasked, only for words you checked are fixed text",
    )
    args = arg_parser.parse_args(argv)
    extra_words = {fold(w) for w in args.allow}

    try:
        doc = pymupdf.open(args.pdf_path)
    except Exception as exc:
        # the exception text can carry the file path, so only the type is printed
        print(f"status: invalid_pdf ({type(exc).__name__})")
        return 0

    with doc:
        if doc.needs_pass:
            print("status: encrypted")
            return 0
        print("status: ok")
        inspect(doc, args.header, args.footer, args.pages, extra_words)
    return 0


if __name__ == "__main__":
    sys.exit(main())
