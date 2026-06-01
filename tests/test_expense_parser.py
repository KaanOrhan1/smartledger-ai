from datetime import UTC, datetime
from decimal import Decimal

from app.services.expense_parser import GeminiExpenseParser, RuleBasedExpenseParser


def test_parser_extracts_amount_merchant_category_and_date() -> None:
    parser = RuleBasedExpenseParser()
    parsed = parser.parse("GBP 12.50 lunch at Pret yesterday", reference_time=datetime(2026, 6, 1, 9, 0, tzinfo=UTC))

    assert parsed.amount == Decimal("12.50")
    assert parsed.currency == "GBP"
    assert parsed.merchant == "Pret"
    assert parsed.category == "Eating Out"
    assert parsed.occurred_at == datetime(2026, 5, 31, 9, 0, tzinfo=UTC)
    assert parsed.needs_review is False


def test_parser_returns_reviewable_result_without_amount() -> None:
    parser = RuleBasedExpenseParser()
    parsed = parser.parse("coffee with client")

    assert parsed.amount is None
    assert parsed.needs_review is True
    assert parsed.confidence_score == Decimal("0.000")


def test_gemini_parser_falls_back_when_api_key_missing() -> None:
    parser = GeminiExpenseParser(api_key="")
    parsed = parser.parse("Tesco \u00a332", reference_time=datetime(2026, 6, 1, 9, 0, tzinfo=UTC))

    assert parsed.amount == Decimal("32.00")
    assert parsed.merchant == "Tesco"
    assert parsed.category == "Groceries"


def test_gemini_parser_falls_back_on_invalid_json() -> None:
    parser = GeminiExpenseParser(api_key="test-key", client=lambda _text, _reference_time: "not-json")
    parsed = parser.parse("Spent \u00a318 on Uber", reference_time=datetime(2026, 6, 1, 9, 0, tzinfo=UTC))

    assert parsed.amount == Decimal("18.00")
    assert parsed.merchant == "Uber"
    assert parsed.category == "Transport"


def test_invalid_gemini_shape_falls_back_safely() -> None:
    parser = GeminiExpenseParser(api_key="test-key", client=lambda _text, _reference_time: '["not", "an", "object"]')
    parsed = parser.parse("\u00a314 Deliveroo last night", reference_time=datetime(2026, 6, 1, 9, 0, tzinfo=UTC))

    assert parsed.amount == Decimal("14.00")
    assert parsed.merchant == "Deliveroo"
    assert parsed.category == "Eating Out"


def test_examples_parse_through_gemini_interface_with_strict_json() -> None:
    examples = [
        ("Tesco \u00a332", Decimal("32.00"), "Tesco", "Groceries"),
        ("Spent \u00a318 on Uber", Decimal("18.00"), "Uber", "Transport"),
        ("\u00a314 Deliveroo last night", Decimal("14.00"), "Deliveroo", "Eating Out"),
    ]

    def fake_gemini(text: str, _reference_time: datetime) -> str:
        amount, merchant, category = next((amount, merchant, category) for sample, amount, merchant, category in examples if sample == text)
        return (
            "{"
            f'"amount_gbp": "{amount}", '
            f'"merchant_name": "{merchant}", '
            f'"category": "{category}", '
            '"occurred_at": "2026-06-01T09:00:00+00:00", '
            '"confidence_score": 0.92, '
            '"needs_review": false'
            "}"
        )

    parser = GeminiExpenseParser(api_key="test-key", client=fake_gemini)

    for text, amount, merchant, category in examples:
        parsed = parser.parse(text, reference_time=datetime(2026, 6, 1, 9, 0, tzinfo=UTC))
        assert parsed.amount == amount
        assert parsed.merchant == merchant
        assert parsed.category == category
        assert parsed.currency == "GBP"
        assert parsed.needs_review is False


def test_examples_parse_with_rule_based_fallback() -> None:
    examples = [
        ("Tesco \u00a332", Decimal("32.00"), "Tesco", "Groceries"),
        ("Spent \u00a318 on Uber", Decimal("18.00"), "Uber", "Transport"),
        ("\u00a314 Deliveroo last night", Decimal("14.00"), "Deliveroo", "Eating Out"),
    ]

    parser = GeminiExpenseParser(api_key="")

    for text, amount, merchant, category in examples:
        parsed = parser.parse(text, reference_time=datetime(2026, 6, 1, 9, 0, tzinfo=UTC))
        assert parsed.amount == amount
        assert parsed.merchant == merchant
        assert parsed.category == category
        assert parsed.currency == "GBP"


def test_gemini_parser_returns_normalized_transaction_object() -> None:
    parser = GeminiExpenseParser(
        api_key="test-key",
        client=lambda _text, _reference_time: (
            "{"
            '"amount_gbp": 12, '
            '"merchant_name": "Pret", '
            '"category": "food", '
            '"occurred_at": "", '
            '"confidence_score": 0.82, '
            '"needs_review": false'
            "}"
        ),
    )

    parsed = parser.parse("Pret lunch", reference_time=datetime(2026, 6, 1, 9, 0, tzinfo=UTC))

    assert parsed.amount == Decimal("12.00")
    assert parsed.currency == "GBP"
    assert parsed.merchant == "Pret"
    assert parsed.category == "Eating Out"
    assert parsed.occurred_at == datetime(2026, 6, 1, 9, 0, tzinfo=UTC)
    assert parsed.confidence_score == Decimal("0.820")
    assert parsed.needs_review is False
