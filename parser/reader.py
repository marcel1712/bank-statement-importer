"""Open a statement PDF and turn known file problems into a status.

Zones, repeated lines and metadata come in T06.
"""
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pymupdf

from parser import status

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
    data = Path(path).read_bytes()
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
