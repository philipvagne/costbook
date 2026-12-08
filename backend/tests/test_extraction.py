"""The extractor interface, its validation, and the fake with its scenarios."""

import pytest

from app.config import Settings
from app.extraction import (
    ExtractionResult,
    ExtractorError,
    build_extractor,
    validated,
)
from app.fake_extractor import SCENARIOS, FakeExtractor, scenario_in


def settings(**overrides) -> Settings:
    return Settings(database_url="postgresql+psycopg://unused", _env_file=None, **overrides)


# --- Validation: whatever an extractor says is cleaned, never trusted ------------------------


def test_an_empty_answer_is_fine_everything_is_blank():
    result = validated({"document_type": "unreadable"})
    assert result.lines == [] and result.supplier_name is None


def test_an_extra_field_is_refused():
    with pytest.raises(ExtractorError):
        validated({"document_type": "invoice", "save_it": True})
    with pytest.raises(ExtractorError):
        validated({"document_type": "invoice", "lines": [{"text": "a", "price_usd": "1"}]})


def test_an_unknown_document_type_is_refused():
    with pytest.raises(ExtractorError):
        validated({"document_type": "poem"})


def test_more_than_200_lines_is_refused():
    with pytest.raises(ExtractorError):
        validated({"document_type": "invoice", "lines": [{"text": "x"}] * 201})
    exactly_200 = {"document_type": "invoice", "lines": [{"text": "x"}] * 200}
    assert len(validated(exactly_200).lines) == 200


def test_text_loses_control_characters_and_is_cut():
    result = validated(
        {
            "document_type": "invoice",
            "supplier_name": "Fiktiva\x00 \x07AB\n\tSverige",
            "lines": [{"text": "x" * 500}],
        }
    )
    assert result.supplier_name == "Fiktiva AB Sverige"
    assert len(result.lines[0].text) == 200


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        ("1056.00", "1056.00"),
        ("1056,5", "1056.5"),
        (" 12 ", "12"),
        (12, "12"),
        ("1 056,00", None),  # thousands separator: blank, never guessed
        ("1e5", None),
        ("NaN", None),
        ("abc", None),
        ("", None),
        (1.5, None),  # a float is refused outright
        (True, None),
        ("-5", None),  # a plain amount is never negative
        ("1.23456", None),  # more than 4 decimals
    ],
)
def test_amounts_are_plain_numbers_or_blank(given, kept):
    line = validated({"document_type": "invoice", "lines": [{"quantity": given}]}).lines[0]
    assert line.quantity == kept


def test_only_a_line_total_may_be_negative():
    line = validated({"document_type": "invoice", "lines": [{"line_total": "-100,00"}]}).lines[0]
    assert line.line_total == "-100.00"
    assert (
        validated({"document_type": "invoice", "lines": [{"line_total": "--1"}]})
        .lines[0]
        .line_total
        is None
    )


def test_dates_and_units_are_checked():
    result = validated(
        {
            "document_type": "invoice",
            "invoice_date": "2026-02-30",
            "lines": [{"unit": "CL"}, {"unit": "oz"}, {"unit": "piece"}],
        }
    )
    assert result.invoice_date is None
    assert [line.unit for line in result.lines] == ["cl", None, "piece"]
    assert validated({"document_type": "invoice", "invoice_date": "2026-06-10"}).invoice_date == (
        "2026-06-10"
    )


def test_the_result_never_has_a_float_anywhere():
    for name, scenario in SCENARIOS.items():
        text = validated(scenario).model_dump_json()
        assert "e+" not in text, name


# --- The fake ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("file", "scenario"),
    [
        (b"%PDF-1.4 SCENARIO: clean", "clean"),
        (b"xx SCENARIO: credit note yy", "credit_note"),
        (b"SCENARIO:unreadable", "unreadable"),
        (b"SCENARIO: FAILURE", "failure"),
        (b"SCENARIO: nonsense", "clean"),
        (b"no marker at all", "clean"),
        (b"", "clean"),
    ],
)
def test_the_marker_chooses_the_scenario(file, scenario):
    assert scenario_in(file) == scenario


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_every_scenario_passes_the_same_validation_as_a_real_answer(name):
    result = FakeExtractor().extract(f"SCENARIO: {name}".encode(), "application/pdf")
    assert isinstance(result, ExtractionResult)


def test_the_clean_scenario_has_pack_text_and_a_pant_line_under_its_product():
    lines = FakeExtractor().extract(b"", "application/pdf").lines
    assert lines[0].text.endswith("24x33cl BRK") and lines[1].text.startswith("Pant")


def test_the_failure_scenario_fails_without_a_message_about_the_file():
    with pytest.raises(ExtractorError) as caught:
        FakeExtractor().extract(b"SCENARIO: failure secret-content", "application/pdf")
    assert "secret-content" not in str(caught.value)


def test_the_credit_note_and_unreadable_scenarios_say_what_they_are():
    fake = FakeExtractor()
    assert fake.extract(b"SCENARIO: credit note", "x").document_type == "credit_note"
    assert fake.extract(b"SCENARIO: unreadable", "x").document_type == "unreadable"


# --- Choosing the extractor ----------------------------------------------------------------


def test_the_fake_is_allowed_in_development():
    assert isinstance(build_extractor(settings(app_env="development")), FakeExtractor)


@pytest.mark.parametrize("env", ["production", "staging", "test", ""])
def test_the_fake_is_refused_outside_development(env):
    with pytest.raises(RuntimeError, match="only allowed when APP_ENV=development"):
        build_extractor(settings(app_env=env, extractor="fake"))


def test_the_default_extractor_setting_is_the_fake():
    assert settings().extractor == "fake"


def test_an_unknown_or_unbuilt_extractor_is_refused():
    with pytest.raises(RuntimeError, match="Unknown EXTRACTOR"):
        build_extractor(settings(app_env="development", extractor="magic"))
    with pytest.raises(RuntimeError, match="not built yet"):
        build_extractor(settings(app_env="development", extractor="anthropic"))
