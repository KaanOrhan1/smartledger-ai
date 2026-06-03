from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.main import create_app
from app.models import ChatMessage, Income, Transaction, User


@pytest.fixture(autouse=True)
def reset_environment_settings() -> Iterator[None]:
    original_environment = settings.environment
    original_gemini_api_key = settings.gemini_api_key
    settings.environment = "test"
    settings.gemini_api_key = ""
    try:
        yield
    finally:
        settings.environment = original_environment
        settings.gemini_api_key = original_gemini_api_key


def test_health_endpoint(client) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "smartledger-ai"}


def test_dev_endpoint_logs_expense(client, db_session: Session) -> None:
    response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "Tesco \u00a332"},
    )

    assert response.status_code == 200
    assert response.json() == {"reply": "Logged \u00a332.00 at Tesco under Groceries."}

    user = db_session.scalar(select(User).where(User.phone_number == "+447123456789"))
    assert user is not None
    transaction = db_session.scalar(select(Transaction).where(Transaction.user_id == user.id))
    assert transaction is not None
    assert transaction.amount == Decimal("32.00")
    assert transaction.merchant == "Tesco"
    assert transaction.category == "Groceries"

    messages = db_session.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id)).all()
    assert [message.direction for message in messages] == ["inbound", "outbound"]


def test_dev_endpoint_logs_income_separately_from_expenses(client, db_session: Session) -> None:
    response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "Salary \u00a32400"},
    )

    assert response.status_code == 200
    assert response.json() == {"reply": "Logged income \u00a32400.00 from Salary."}

    income = db_session.scalar(select(Income))
    assert income is not None
    assert income.amount == Decimal("2400.00")
    assert income.source == "Salary"
    assert db_session.scalar(select(Transaction)) is None


def test_dev_endpoint_logs_supported_income_sources(client, db_session: Session) -> None:
    examples = [
        ("Income \u00a3500", Decimal("500.00"), "Income"),
        ("Freelance \u00a3300", Decimal("300.00"), "Freelance"),
        ("Bonus \u00a31000", Decimal("1000.00"), "Bonus"),
    ]

    for index, (body, amount, source) in enumerate(examples):
        response = client.post(
            "/dev/message",
            json={"whatsapp_number": f"+44712345678{index}", "body": body},
        )

        assert response.status_code == 200
        assert response.json() == {"reply": f"Logged income \u00a3{amount:.2f} from {source}."}

    incomes = db_session.scalars(select(Income).order_by(Income.source)).all()
    assert [(income.source, income.amount) for income in incomes] == [
        ("Bonus", Decimal("1000.00")),
        ("Freelance", Decimal("300.00")),
        ("Income", Decimal("500.00")),
    ]
    assert db_session.scalar(select(Transaction)) is None


def test_dev_message_still_works_without_external_api_key(client, db_session: Session) -> None:
    settings.gemini_api_key = ""

    response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "\u00a314 Deliveroo last night"},
    )

    assert response.status_code == 200
    assert response.json() == {"reply": "Logged \u00a314.00 at Deliveroo under Eating Out."}
    assert db_session.scalar(select(Transaction)).amount == Decimal("14.00")


def test_dev_endpoint_answers_spending_question(client, db_session: Session) -> None:
    user = User(phone_number="+447123456789")
    db_session.add(user)
    db_session.flush()
    db_session.add(
        Transaction(
            user_id=user.id,
            amount=Decimal("32.00"),
            currency="GBP",
            merchant="Tesco",
            category="Groceries",
            description="Tesco",
            raw_text="Tesco GBP 32",
            occurred_at=datetime.now(UTC),
            confidence_score=Decimal("0.900"),
            needs_review=False,
        )
    )
    db_session.commit()

    response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "How much have I spent this month?"},
    )

    assert response.status_code == 200
    assert response.json() == {"reply": "You spent \u00a332.00 this month across 1 transactions."}
    assert len(db_session.scalars(select(Transaction)).all()) == 1


def test_dev_endpoint_answers_affordability_question(client, db_session: Session) -> None:
    user = User(phone_number="+447123456789")
    db_session.add(user)
    db_session.flush()
    db_session.add(
        Income(
            user_id=user.id,
            amount=Decimal("2400.00"),
            currency="GBP",
            source="Salary",
            raw_text="Salary GBP 2400",
            occurred_at=datetime.now(UTC),
        )
    )
    db_session.add(
        Transaction(
            user_id=user.id,
            amount=Decimal("2100.00"),
            currency="GBP",
            merchant="Monthly Spending",
            category="Other",
            description="Monthly Spending",
            raw_text="Monthly Spending",
            occurred_at=datetime.now(UTC),
            confidence_score=Decimal("0.900"),
            needs_review=False,
        )
    )
    db_session.commit()

    response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "Can I afford a \u00a3700 holiday?"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "reply": (
            "Based on your logged income (\u00a32400.00/month) and average spending "
            "(\u00a32100.00/month), a \u00a3700.00 holiday may be tight, "
            "but would reduce your monthly buffer significantly."
        )
    }


def test_dev_endpoint_handles_correction(client, db_session: Session) -> None:
    user = User(phone_number="+447123456789")
    db_session.add(user)
    db_session.flush()
    transaction = Transaction(
        user_id=user.id,
        amount=Decimal("32.00"),
        currency="GBP",
        merchant="Tesco",
        category="Groceries",
        description="Tesco",
        raw_text="Tesco GBP 32",
        occurred_at=datetime.now(UTC),
        confidence_score=Decimal("0.900"),
        needs_review=False,
        created_at=datetime.now(UTC),
    )
    db_session.add(transaction)
    db_session.commit()

    response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "actually \u00a323"},
    )

    assert response.status_code == 200
    assert response.json() == {"reply": "Updated your last transaction to \u00a323.00."}
    db_session.refresh(transaction)
    assert transaction.amount == Decimal("23.00")
    assert len(db_session.scalars(select(Transaction)).all()) == 1


def test_privacy_command_explains_stored_data_and_gemini_status(client) -> None:
    response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "privacy"},
    )

    assert response.status_code == 200
    reply = response.json()["reply"]
    assert "WhatsApp number, income records, expenses, and chat messages" in reply
    assert "Gemini extraction is currently disabled" in reply
    assert "delete my data" in reply


def test_export_my_data_returns_structured_summary(client, db_session: Session) -> None:
    user = User(phone_number="+447123456789")
    db_session.add(user)
    db_session.flush()
    db_session.add(
        Income(
            user_id=user.id,
            amount=Decimal("2400.00"),
            currency="GBP",
            source="Salary",
            raw_text="Salary GBP 2400",
            occurred_at=datetime.now(UTC),
        )
    )
    db_session.add(
        Transaction(
            user_id=user.id,
            amount=Decimal("32.00"),
            currency="GBP",
            merchant="Tesco",
            category="Groceries",
            description="Tesco",
            raw_text="Tesco GBP 32",
            occurred_at=datetime.now(UTC),
            confidence_score=Decimal("0.900"),
            needs_review=False,
        )
    )
    db_session.commit()

    response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "export my data"},
    )

    assert response.status_code == 200
    reply = response.json()["reply"]
    assert "Your SmartLedger data:" in reply
    assert "Profile: +447123456789, processing active" in reply
    assert "Income records: 1" in reply
    assert "- Salary: \u00a32400.00" in reply
    assert "Expenses: 1" in reply
    assert "- Tesco: \u00a332.00 (Groceries)" in reply
    assert "Recent messages:" in reply


def test_delete_my_data_requires_confirmation(client, db_session: Session) -> None:
    client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "Salary \u00a32400"},
    )

    response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "delete my data"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "reply": (
            "To confirm deletion, send 'delete my data' again. "
            "This will permanently remove your profile, messages, income, and expenses."
        )
    }
    assert db_session.scalar(select(User).where(User.phone_number == "+447123456789")) is not None
    assert db_session.scalar(select(Income)) is not None


def test_delete_my_data_confirmed_deletes_all_user_data(client, db_session: Session) -> None:
    client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "Salary \u00a32400"},
    )
    client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "Tesco \u00a332"},
    )
    client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "delete my data"},
    )

    response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "delete my data"},
    )

    assert response.status_code == 200
    assert response.json() == {"reply": "Deleted your SmartLedger data."}
    assert db_session.scalar(select(User)) is None
    assert db_session.scalar(select(Income)) is None
    assert db_session.scalar(select(Transaction)) is None
    assert db_session.scalar(select(ChatMessage)) is None


def test_stop_disables_future_processing(client, db_session: Session) -> None:
    stop_response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "stop"},
    )

    assert stop_response.status_code == 200
    assert "SmartLedger is stopped" in stop_response.json()["reply"]

    expense_response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "Tesco \u00a332"},
    )

    assert expense_response.status_code == 200
    assert "did not process" in expense_response.json()["reply"]
    user = db_session.scalar(select(User).where(User.phone_number == "+447123456789"))
    assert user is not None
    assert user.processing_disabled is True
    assert db_session.scalar(select(Transaction)) is None


def test_help_includes_privacy_commands(client) -> None:
    response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "help"},
    )

    assert response.status_code == 200
    reply = response.json()["reply"]
    assert "privacy" in reply
    assert "export my data" in reply
    assert "delete my data" in reply
    assert "stop" in reply


def test_dev_endpoint_disabled_outside_local_or_test() -> None:
    settings.environment = "production"
    production_app = create_app()

    response = TestClient(production_app).post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "Tesco \u00a332"},
    )

    assert response.status_code == 404


def test_dev_endpoint_is_not_registered_in_production() -> None:
    settings.environment = "production"
    production_app = create_app()

    paths = {route.path for route in production_app.routes}
    assert "/dev/message" not in paths
