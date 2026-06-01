from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import ChatMessage, Transaction, User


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


def test_dev_endpoint_disabled_outside_local_or_test(client) -> None:
    settings.environment = "production"

    response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "Tesco \u00a332"},
    )

    assert response.status_code == 404


def test_dev_endpoint_uses_environment_only(client) -> None:
    settings.environment = "production"

    response = client.post(
        "/dev/message",
        json={"whatsapp_number": "+447123456789", "body": "Tesco \u00a332"},
    )

    assert response.status_code == 404
