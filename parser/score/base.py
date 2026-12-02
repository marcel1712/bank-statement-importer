"""Shared pieces of the bank detectors.

A detector is a list of rules. Each rule checks one piece of evidence in the Features
and has a weight that depends only on the kind of evidence.
Rules combine as 1 minus the product of (1 minus weight), so the score stays between 0 and 1
and every extra rule adds a bit less than the one before it.
"""
from dataclasses import dataclass, field
from typing import Callable, Optional

from parser.features import Features
from parser.patterns import fold

# kinds of evidence, in the order the decision tree looks at them
METADATA = "metadata"
FONT = "font"
PRODUCER = "producer"
HEADER = "header"
FOOTER = "footer"
ACCOUNT = "account"
COLUMN_TITLES = "column_titles"
BODY_ACCOUNT = "body_account"
BODY = "body"

TREE_ORDER = (METADATA, FONT, PRODUCER, HEADER, FOOTER, ACCOUNT, COLUMN_TITLES, BODY_ACCOUNT, BODY)

WEIGHTS = {
    # fonts and title rows are part of the template and nobody types them in a pix
    FONT: 0.40,
    COLUMN_TITLES: 0.40,
    # trusted header and footer, the bank name or contacts show up here
    HEADER: 0.30,
    FOOTER: 0.30,
    # creator and title are set by the bank system
    METADATA: 0.25,
    ACCOUNT: 0.20,
    # several banks use the same pdf library, so the producer only helps a little
    PRODUCER: 0.05,
    BODY_ACCOUNT: 0.05,
    # the body is written by whoever made the transaction, it counts almost nothing
    BODY: 0.02,
}

# these kinds count once even when many rules of the kind match
# so a statement full of pix descriptions with a bank name still scores almost nothing
CAPPED_KINDS = {PRODUCER, BODY_ACCOUNT, BODY}

# below this a detector is not sure enough to claim the file
MIN_SCORE = 0.50

# the version rules alone need this much to name a version
# below it the bank can still be known but the version is unsupported
VERSION_MIN_SCORE = 0.25


@dataclass(frozen=True)
class Rule:
    name: str
    kind: str
    check: Callable[[Features], bool] = field(compare=False)

    @property
    def weight(self) -> float:
        return WEIGHTS[self.kind]


@dataclass(frozen=True)
class DetectorResult:
    bank: str
    version: Optional[str]
    score: float
    # names of the rules that matched, in tree order, handy to explain a decision
    matched: tuple = ()


def combine(rules) -> float:
    counted = []
    seen_capped = set()
    for rule in rules:
        if rule.kind in CAPPED_KINDS:
            if rule.kind in seen_capped:
                continue
            seen_capped.add(rule.kind)
        counted.append(rule.weight)
    remaining = 1.0
    for weight in counted:
        remaining *= 1.0 - weight
    return 1.0 - remaining


def matching(features: Features, rules) -> list:
    matched = [rule for rule in rules if rule.check(features)]
    # sorting by tree order keeps the result the same whatever order the rules were written in
    return sorted(matched, key=lambda r: (TREE_ORDER.index(r.kind), r.name))


@dataclass(frozen=True)
class Detector:
    bank: str
    # evidence of the bank that holds for every version
    bank_rules: tuple = ()
    # pairs of version name and its rules, the first one wins a tie
    versions: tuple = ()

    def detect(self, features: Features) -> DetectorResult:
        bank_matched = matching(features, self.bank_rules)
        best = None
        for version, rules in self.versions:
            version_matched = matching(features, rules)
            version_score = combine(version_matched)
            score = combine(bank_matched + version_matched)
            if best is None or score > best[0]:
                best = (score, version, version_score, version_matched)

        if best is None:
            return DetectorResult(self.bank, None, combine(bank_matched), names(bank_matched))

        score, version, version_score, version_matched = best
        if version_score < VERSION_MIN_SCORE:
            # the bank looks right but no layout we know fits it
            version = None
        everything = sorted(bank_matched + version_matched, key=lambda r: (TREE_ORDER.index(r.kind), r.name))
        return DetectorResult(self.bank, version, score, names(everything))


def names(rules) -> tuple:
    return tuple(rule.name for rule in rules)


# rule builders, every needle is folded so accents and case never matter

def any_contains(texts, needle: str) -> bool:
    needle = fold(needle)
    return any(needle in text for text in texts)


def font(prefix: str) -> Rule:
    # subset names vary in the suffix, like MyriadPro-SemiCn and MyriadPro-BoldSemiCn
    return Rule(f"font:{prefix}", FONT,
                lambda f: any(name.lower().startswith(prefix.lower()) for name in f.fonts))


def producer(value: str) -> Rule:
    return Rule(f"producer:{value}", PRODUCER, lambda f: f.metadata.get("producer", "") == fold(value))


def metadata(key: str, value: str) -> Rule:
    return Rule(f"{key}:{value}", METADATA, lambda f: f.metadata.get(key, "") == fold(value))


def header(needle: str) -> Rule:
    return Rule(f"header:{needle}", HEADER, lambda f: any_contains(f.header_text, needle))


def header_line(text: str) -> Rule:
    # the whole line has to be this text, for short labels that other banks also use inside a longer line
    return Rule(f"header_line:{text}", HEADER, lambda f: fold(text) in f.header_text)


def footer(needle: str) -> Rule:
    return Rule(f"footer:{needle}", FOOTER, lambda f: any_contains(f.footer_text, needle))


def column_titles(titles: str) -> Rule:
    # the titles have to show up together and in the same order, this is the fingerprint of the layout
    # a legend can share the row, like the A = agendamento of the Itaú monthly statement
    return Rule(f"titles:{titles}", COLUMN_TITLES,
                lambda f: any(fold(titles) in row for row in f.column_titles))


def account_shape(shape: str) -> Rule:
    return Rule(f"account:{shape}", ACCOUNT, lambda f: f.account_shape == shape)


def body_account_shape(shape: str) -> Rule:
    return Rule(f"body_account:{shape}", BODY_ACCOUNT, lambda f: f.body_account_shape == shape)


def body(needle: str) -> Rule:
    return Rule(f"body:{needle}", BODY, lambda f: any_contains(f.weak_body_text, needle))
