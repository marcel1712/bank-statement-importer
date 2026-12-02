import pytest

from parser.features import Features
from parser.score import base

STRONG_KINDS = (base.FONT, base.COLUMN_TITLES, base.HEADER, base.FOOTER)
WEAK_KINDS = (base.PRODUCER, base.BODY_ACCOUNT, base.BODY)


def always(name, kind):
    return base.Rule(name, kind, lambda f: True)


def test_weights_follow_the_trust_in_each_zone():
    for strong in STRONG_KINDS:
        assert base.WEIGHTS[strong] > base.WEIGHTS[base.ACCOUNT] > base.WEIGHTS[base.PRODUCER]
    assert base.WEIGHTS[base.PRODUCER] > base.WEIGHTS[base.BODY]
    assert set(base.WEIGHTS) == set(base.TREE_ORDER)


def test_body_alone_never_reaches_the_minimum():
    # a statement full of pix descriptions naming the same bank
    rules = [always(f"body:{n}", base.BODY) for n in range(50)]
    assert base.combine(rules) == pytest.approx(base.WEIGHTS[base.BODY])
    assert base.combine(rules) < base.MIN_SCORE


def test_producer_alone_never_reaches_the_minimum():
    rules = [always("producer:a", base.PRODUCER), always("producer:b", base.PRODUCER)]
    assert base.combine(rules) == pytest.approx(base.WEIGHTS[base.PRODUCER])
    assert base.combine(rules) < base.MIN_SCORE


def test_all_weak_evidence_together_stays_below_the_minimum():
    rules = [always(f"{kind}:{n}", kind) for kind in WEAK_KINDS for n in range(10)]
    assert base.combine(rules) < 0.15


def test_strong_evidence_reaches_the_minimum():
    assert base.combine([always("font", base.FONT), always("titles", base.COLUMN_TITLES)]) >= base.MIN_SCORE


def test_score_is_between_zero_and_one():
    assert base.combine([]) == 0.0
    every_kind = [always(f"{kind}:{n}", kind) for kind in base.TREE_ORDER for n in range(5)]
    assert 0.0 < base.combine(every_kind) < 1.0


def test_each_extra_rule_adds_less():
    one = base.combine([always("a", base.HEADER)])
    two = base.combine([always("a", base.HEADER), always("b", base.HEADER)])
    three = base.combine([always(n, base.HEADER) for n in "abc"])
    assert two - one > three - two > 0


# rule builders

FEATURES = Features(
    metadata={"producer": "openhtmltopdf.com", "creator": "", "title": "lancamentos"},
    fonts=("ItauDisplay-Regular", "MyriadPro-SemiCn"),
    header_text=("extrato mensal",),
    footer_text=("ouvidoria: 9999 999 9999 | ouvidoria@nubank.com.br",),
    column_titles=("data lancamentos razao social cnpj/cpf valor (r$) saldo (r$)",),
    account_shape="agencia 9999 conta 9999999-9",
    body_account_shape="ag 9999 cc 99999-9",
    weak_body_text=("pix recebido itau.com.br/empresas",),
)


@pytest.mark.parametrize("rule, expected", [
    (base.font("ItauDisplay"), True),
    (base.font("myriadpro"), True),
    (base.font("Graphik"), False),
    (base.producer("openhtmltopdf.com"), True),
    (base.producer("PDF Export"), False),
    (base.metadata("title", "Lançamentos"), True),
    (base.metadata("creator", "eStatements"), False),
    (base.header("Extrato Mensal"), True),
    (base.header("nubank"), False),
    (base.header_line("extrato mensal"), True),
    (base.header_line("extrato"), False),
    (base.footer("ouvidoria@nubank.com.br"), True),
    (base.column_titles("Data Lançamentos Razão Social CNPJ/CPF Valor (R$) Saldo (R$)"), True),
    (base.column_titles("Data Lançamentos Valor (R$) Saldo (R$)"), False),
    (base.account_shape("agencia 9999 conta 9999999-9"), True),
    (base.account_shape("ag 9999 cc 99999-9"), False),
    (base.body_account_shape("ag 9999 cc 99999-9"), True),
    (base.body("itau.com.br"), True),
])
def test_rule_builders(rule, expected):
    assert rule.check(FEATURES) is expected


def test_rule_kinds():
    assert base.font("x").kind == base.FONT
    assert base.producer("x").kind == base.PRODUCER
    assert base.metadata("title", "x").kind == base.METADATA
    assert base.body("x").kind == base.BODY


# detector

FAKE = base.Detector(
    bank="fake",
    bank_rules=(base.footer("ouvidoria@nubank.com.br"),),
    versions=(
        ("v1", (base.column_titles("Data Lançamentos Razão Social CNPJ/CPF Valor (R$) Saldo (R$)"),
                base.metadata("title", "Lançamentos"))),
        ("v2", (base.header("extrato mensal"),)),
    ),
)


def test_detector_picks_the_best_version():
    result = FAKE.detect(FEATURES)
    assert result.bank == "fake"
    assert result.version == "v1"
    assert result.score == pytest.approx(1 - (1 - 0.30) * (1 - 0.40) * (1 - 0.25))


def test_matched_rules_come_in_tree_order():
    result = FAKE.detect(FEATURES)
    assert result.matched == (
        "title:Lançamentos",
        "footer:ouvidoria@nubank.com.br",
        "titles:Data Lançamentos Razão Social CNPJ/CPF Valor (R$) Saldo (R$)",
    )


def test_tie_goes_to_the_first_version():
    detector = base.Detector("fake", versions=(("v1", (always("a", base.HEADER),)),
                                               ("v2", (always("b", base.HEADER),))))
    assert detector.detect(Features()).version == "v1"


def test_bank_without_a_known_version():
    # strong bank evidence but the version rules only see the producer
    detector = base.Detector(
        "fake",
        bank_rules=(always("font", base.FONT), always("footer", base.FOOTER)),
        versions=(("v1", (always("producer", base.PRODUCER),)),),
    )
    result = detector.detect(Features())
    assert result.version is None
    assert result.score >= base.MIN_SCORE


def test_nothing_matches():
    result = FAKE.detect(Features())
    assert result.score == 0.0
    assert result.matched == ()
    assert result.version is None


def test_detection_is_deterministic():
    assert FAKE.detect(FEATURES) == FAKE.detect(FEATURES)
