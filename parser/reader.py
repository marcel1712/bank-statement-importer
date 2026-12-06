"""Open a statement PDF and read its lines with the zone each one belongs to.

open_pdf turns known file problems into a status.
read_layout splits the lines into header, body and footer.
"""
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import pymupdf

from parser import patterns, status

# mupdf prints repair warnings straight to stderr and the contract keeps stderr for our own log
pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)

# messages are fixed text so nothing from the file or its path ever ends up in them
MESSAGES = {
    status.INVALID_PDF: "file is not a readable pdf",
    status.ENCRYPTED: "pdf is protected by a password",
    status.NO_TEXT_LAYER: "pdf has no text layer, it is probably scanned",
}


@dataclass
class OpenedPdf:
    # status stays None while the file looks fine, the classifier decides the rest
    status: Optional[str]
    message: Optional[str]
    sha256: str
    pages: int
    doc: Optional[pymupdf.Document] = None

    @property
    def ok(self) -> bool:
        return self.status is None

    def close(self):
        if self.doc is not None:
            self.doc.close()
            self.doc = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def failed(code: str, sha256: str, pages: int = 0, doc=None) -> OpenedPdf:
    if doc is not None:
        doc.close()
    return OpenedPdf(status=code, message=MESSAGES[code], sha256=sha256, pages=pages)


def has_text(doc: pymupdf.Document) -> bool:
    # the text is read only to know it exists, it is never kept
    return any(page.get_text("text").strip() for page in doc)


def open_pdf(path) -> OpenedPdf:
    # a missing file is a problem of whoever called us, so it stays an exception
    return open_bytes(Path(path).read_bytes())


def open_bytes(data: bytes) -> OpenedPdf:
    # the worker gets the pdf from storage as bytes, it never touches the disk
    sha256 = hashlib.sha256(data).hexdigest()

    try:
        # opening from bytes keeps the file path out of any mupdf error
        doc = pymupdf.open(stream=data, filetype="pdf")
    except (pymupdf.FileDataError, RuntimeError):
        return failed(status.INVALID_PDF, sha256)

    if doc.needs_pass:
        return failed(status.ENCRYPTED, sha256, doc=doc)

    # a broken file that mupdf had to repair can silently lose pages or rows
    # so it is safer to say we cannot read it than to return half a statement
    if doc.is_repaired or doc.page_count == 0:
        return failed(status.INVALID_PDF, sha256, pages=doc.page_count, doc=doc)

    pages = doc.page_count
    if not has_text(doc):
        return failed(status.NO_TEXT_LAYER, sha256, pages=pages, doc=doc)

    return OpenedPdf(status=None, message=None, sha256=sha256, pages=pages, doc=doc)


HEADER = "header"
BODY = "body"
FOOTER = "footer"

# the percentages only cap how far the header and footer can go
HEADER_RATIO = 0.15
FOOTER_RATIO = 0.10

# how far a line can move between pages and still count as the same line
# the real Nubank header moves 6 points from page 1 to page 2
REPEAT_X_TOLERANCE = 3
REPEAT_Y_TOLERANCE = 8

# lines this close to a table row are part of it, a long description wraps into a second line
TABLE_MARGIN = 12

# lines sitting this close in height are on the same row
ROW_TOLERANCE = 2

TECHNICAL_METADATA = ("format", "producer", "creator", "title")


@dataclass(frozen=True)
class Line:
    page: int
    bbox: tuple
    text: str
    fonts: tuple
    zone: str = BODY
    repeated: bool = False

    @property
    def top(self) -> float:
        return self.bbox[1]

    @property
    def bottom(self) -> float:
        return self.bbox[3]


@dataclass
class Layout:
    lines: list
    metadata: dict
    page_sizes: list
    fonts: list
    # each title row is (page, text), in reading order
    title_rows: list = field(default_factory=list)

    def zone(self, name: str) -> list:
        return [line for line in self.lines if line.zone == name]


def font_name(raw: str) -> str:
    # embedded subsets get a random prefix like ABCDEF+ that says nothing about the layout
    return raw.split("+", 1)[1] if "+" in raw else raw


def raw_lines(page, page_index: int) -> list:
    lines = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            lines.append(Line(
                page=page_index,
                bbox=tuple(round(v, 1) for v in line["bbox"]),
                text=" ".join(s["text"].strip() for s in spans),
                fonts=tuple(sorted({font_name(s["font"]) for s in spans})),
            ))
    return sorted(lines, key=lambda l: (l.top, l.bbox[0]))


def group_rows(lines: list) -> list:
    # pdf writers put each cell in its own line, so the lines at the same height form a row
    rows = []
    for line in sorted(lines, key=lambda l: ((l.top + l.bottom) / 2, l.bbox[0])):
        center = (line.top + line.bottom) / 2
        if rows and abs(center - rows[-1][0]) <= ROW_TOLERANCE:
            rows[-1][1].append(line)
        else:
            rows.append((center, [line]))
    return [sorted(members, key=lambda l: l.bbox[0]) for _, members in rows]


def row_text(row: list) -> str:
    return " ".join(line.text for line in row)


def repeat_key(text: str) -> str:
    # page numbers change from page to page, so digits do not count
    return re.sub(r"\d", "9", text)


def find_repeated(pages: list) -> set:
    # a line is repeated when every page has the same text at about the same place
    if len(pages) < 2:
        return set()
    repeated = set()
    for line in pages[0]:
        key = repeat_key(line.text)
        matches = [line]
        for others in pages[1:]:
            match = next((
                o for o in others
                if repeat_key(o.text) == key
                and abs(o.bbox[0] - line.bbox[0]) <= REPEAT_X_TOLERANCE
                and abs(o.top - line.top) <= REPEAT_Y_TOLERANCE
            ), None)
            if match is None:
                break
            matches.append(match)
        else:
            repeated.update(matches)
    return repeated


def table_lines(rows: list) -> set:
    # a line belongs to the table when its row has money or the line itself has a date
    # this is the rule that keeps a pix description at the top of a page out of the header
    table = set()
    for row in rows:
        row_has_money = patterns.has_money(row_text(row))
        for line in row:
            if row_has_money or patterns.has_date(line.text):
                table.add(line)
    return table


def assign_zones(pages: list, sizes: list, header_ratio: float, footer_ratio: float):
    repeated = find_repeated(pages)
    title_rows = []
    result = []

    for page_index, lines in enumerate(pages):
        height = sizes[page_index][1]
        header_limit = height * header_ratio
        footer_limit = height * (1 - footer_ratio)
        rows = group_rows(lines)
        # template lines can carry a date, like a print date, and they are not the table
        table = table_lines(rows) - repeated

        titles = [row for row in rows if patterns.is_column_title(row_text(row))]
        title_rows.extend((page_index, row_text(row)) for row in titles)

        # on page 1 the trusted header ends where the table starts
        anchors = [row[0].top for row in titles] + [line.top for line in table]
        table_top = min(anchors) if anchors else height
        table_bottom = max((line.bottom for line in table), default=0)

        for line in lines:
            zone = BODY
            in_header = line.bottom <= header_limit
            in_footer = line.top >= footer_limit
            if line in repeated and (in_header or in_footer):
                # repeated on every page means it is part of the template
                zone = HEADER if in_header else FOOTER
            elif line in table:
                zone = BODY
            elif in_header and page_index == 0 and line.bottom <= table_top:
                zone = HEADER
            elif in_footer and line.top >= table_bottom + TABLE_MARGIN:
                zone = FOOTER
            result.append(Line(
                page=line.page, bbox=line.bbox, text=line.text, fonts=line.fonts,
                zone=zone, repeated=line in repeated,
            ))
    return result, title_rows


def read_layout(doc: pymupdf.Document, header_ratio: float = HEADER_RATIO,
                footer_ratio: float = FOOTER_RATIO) -> Layout:
    sizes = [(round(page.rect.width), round(page.rect.height)) for page in doc]
    pages = [raw_lines(page, i) for i, page in enumerate(doc)]
    lines, title_rows = assign_zones(pages, sizes, header_ratio, footer_ratio)

    meta = doc.metadata or {}
    # author, subject and keywords can carry the customer name, so they are left out
    metadata = {key: (meta.get(key) or "").strip() for key in TECHNICAL_METADATA}
    fonts = sorted({name for line in lines for name in line.fonts})
    return Layout(lines=lines, metadata=metadata, page_sizes=sizes, fonts=fonts, title_rows=title_rows)
