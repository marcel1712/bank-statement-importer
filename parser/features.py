"""Evidence used by the bank detectors in phase 1.

Every text here is folded and masked. Money becomes <money> and every digit becomes 9,
so agency, account, CNPJ and values never reach the detectors.
Body text is kept only in memory and it is weak evidence, anyone can write a bank name in a pix.
"""
import re
from dataclasses import dataclass, field
from typing import Optional

from parser import patterns
from parser.reader import BODY, FOOTER, HEADER, Layout, read_layout


# every field has an empty default so tests can build features by hand
# that is how the font evidence gets tested, since synthetic pdfs cannot embed the real fonts
@dataclass(frozen=True)
class Features:
    page_count: int = 1
    page_size: tuple = (595, 842)
    metadata: dict = field(default_factory=dict)
    fonts: tuple = ()
    header_text: tuple = ()
    footer_text: tuple = ()
    repeated_text: tuple = ()
    column_titles: tuple = ()
    # format of the agency and account line, found in the trusted zones of page 1
    account_shape: Optional[str] = None
    # same format when it only shows up in the body, a weaker sign
    body_account_shape: Optional[str] = None
    weak_body_text: tuple = ()

    @property
    def has_account_line(self) -> bool:
        return self.account_shape is not None


def mask(text: str) -> str:
    # money goes first so a value does not leave its size behind as 9.999,99
    text = patterns.MONEY_RE.sub("<money>", text)
    text = re.sub(r"\d", "9", patterns.fold(text))
    return re.sub(r"\s+", " ", text).strip()


def unique(texts) -> tuple:
    # keeps the first time each text shows up, so the order is always the same
    seen = []
    for text in texts:
        if text and text not in seen:
            seen.append(text)
    return tuple(seen)


def extract_features(layout: Layout) -> Features:
    lines = layout.lines
    first_page = [line for line in lines if line.page == 0]

    # the account line is searched on the raw text and only its masked shape is kept
    trusted_first_page = " ".join(line.text for line in first_page if line.zone != BODY)
    body_first_page = " ".join(line.text for line in first_page if line.zone == BODY)

    return Features(
        page_count=len(layout.page_sizes),
        page_size=layout.page_sizes[0] if layout.page_sizes else (0, 0),
        metadata={key: patterns.fold(value) for key, value in layout.metadata.items()},
        fonts=tuple(layout.fonts),
        header_text=unique(mask(line.text) for line in lines if line.zone == HEADER),
        footer_text=unique(mask(line.text) for line in lines if line.zone == FOOTER),
        repeated_text=unique(mask(line.text) for line in lines if line.repeated),
        column_titles=unique(mask(text) for _, text in layout.title_rows),
        account_shape=patterns.account_shape(trusted_first_page),
        body_account_shape=patterns.account_shape(body_first_page),
        weak_body_text=unique(mask(line.text) for line in lines if line.zone == BODY),
    )


def features_from_pdf(doc) -> Features:
    return extract_features(read_layout(doc))
