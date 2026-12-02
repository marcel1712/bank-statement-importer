"""Status codes from docs/contrato-parser.md. Known failures become one of these, never an exception."""

SUCCESS = "success"
UNKNOWN_BANK = "unknown_bank"
UNSUPPORTED_VERSION = "unsupported_version"
NO_TEXT_LAYER = "no_text_layer"
ENCRYPTED = "encrypted"
INVALID_PDF = "invalid_pdf"

ALL = (SUCCESS, UNKNOWN_BANK, UNSUPPORTED_VERSION, NO_TEXT_LAYER, ENCRYPTED, INVALID_PDF)
