from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from twilio.request_validator import RequestValidator

from app.core.config import settings
from app.models import ChatMessage, Transaction, User


@pytest.fixture(autouse=True)
def reset_twilio_settings() -> Iterator[None]:
    original_token = settings.twilio_auth_token
    original_environment = settings.environment
    original_public_webhook_base_url = settings.public_webhook_base_url
    original_max_request_body_bytes = settings.max_request_body_bytes
    settings.twilio_auth_token = ""
    settings.environment = "test"
    settings.public_webhook_base_url = ""
    settings.max_request_body_bytes = 65536
    try:
        yield
    finally:
        settings.twilio_auth_token = original_token
        settings.environment = original_environment
        settings.public_webhook_base_url = original_public_webhook_base_url
        settings.max_request_body_bytes = original_max_request_body_bytes


def test_valid_text_expense_webhook(client, db_session: Session) -> None:
    payload = _base_payload(Body="GBP 18.40 dinner at Dishoom today", MessageSid="SM123")

    response = client.post("/webhooks/twilio/whatsapp", data=payload)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/xml")
    assert "Logged \u00a318.40 at Dishoom under Eating Out." in response.text

    user = db_session.scalar(select(User).where(User.phone_number == "+447700900123"))
    assert user is not None

    transaction = db_session.scalar(select(Transaction).where(Transaction.user_id == user.id))
    assert transaction is not None
    assert transaction.amount == Decimal("18.40")
    assert transaction.category == "Eating Out"
    assert transaction.needs_review is False

    messages = db_session.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id)).all()
    assert [message.direction for message in messages] == ["inbound", "outbound"]
    assert messages[0].provider_message_sid == "SM123"


def test_media_message_is_rejected_politely(client, db_session: Session) -> None:
    payload = _base_payload(
        Body="receipt",
        MessageSid="SM124",
        NumMedia="1",
        MediaUrl0="https://api.twilio.com/media/example",
        MediaContentType0="image/jpeg",
    )

    response = client.post("/webhooks/twilio/whatsapp", data=payload)

    assert response.status_code == 200
    assert "I can only process text expenses right now" in response.text
    assert db_session.scalar(select(Transaction)) is None

    user = db_session.scalar(select(User).where(User.phone_number == "+447700900123"))
    assert user is not None
    messages = db_session.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id)).all()
    assert [message.direction for message in messages] == ["inbound", "outbound"]


def test_duplicate_message_sid_is_idempotent(client, db_session: Session) -> None:
    payload = _base_payload(Body="GBP 18.40 dinner at Dishoom today", MessageSid="SM125")

    first_response = client.post("/webhooks/twilio/whatsapp", data=payload)
    second_response = client.post("/webhooks/twilio/whatsapp", data=payload)

    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert "I already processed this WhatsApp message" in second_response.text

    transactions = db_session.scalars(select(Transaction)).all()
    assert len(transactions) == 1

    messages = db_session.scalars(select(ChatMessage)).all()
    assert len(messages) == 2
    assert [message.direction for message in messages] == ["inbound", "outbound"]


def test_duplicate_message_sid_integrity_error_is_idempotent(client, db_session: Session, monkeypatch) -> None:
    user = User(phone_number="+447700900123")
    db_session.add(user)
    db_session.flush()
    db_session.add(ChatMessage(user_id=user.id, direction="inbound", provider="twilio", provider_message_sid="SMRACE", body="original"))
    db_session.commit()
    monkeypatch.setattr("app.api.twilio._is_duplicate_message", lambda _db, _message_sid: False)

    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=_base_payload(Body="GBP 18.40 dinner at Dishoom today", MessageSid="SMRACE"),
    )

    assert response.status_code == 200
    assert "I already processed this WhatsApp message" in response.text
    assert db_session.scalar(select(Transaction)) is None


def test_invalid_twilio_signature_returns_403_when_token_is_set(client) -> None:
    settings.environment = "production"
    settings.twilio_auth_token = "secret-token"
    payload = _base_payload(Body="GBP 18.40 dinner at Dishoom today", MessageSid="SM126")

    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=payload,
        headers={"X-Twilio-Signature": "not-a-valid-signature"},
    )

    assert response.status_code == 403


def test_valid_twilio_signature_allows_request_when_token_is_set(client) -> None:
    settings.environment = "production"
    settings.twilio_auth_token = "secret-token"
    payload = _base_payload(Body="GBP 18.40 dinner at Dishoom today", MessageSid="SM127")
    url = "http://testserver/webhooks/twilio/whatsapp"
    signature = RequestValidator(settings.twilio_auth_token).compute_signature(url, payload)

    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=payload,
        headers={"X-Twilio-Signature": signature},
    )

    assert response.status_code == 200
    assert "Logged \u00a318.40 at Dishoom under Eating Out." in response.text


def test_public_webhook_base_url_is_used_for_twilio_signature(client) -> None:
    settings.environment = "production"
    settings.twilio_auth_token = "secret-token"
    settings.public_webhook_base_url = "https://hooks.example.com"
    payload = _base_payload(Body="GBP 18.40 dinner at Dishoom today", MessageSid="SMPUBLIC")
    signed_url = "https://hooks.example.com/webhooks/twilio/whatsapp"
    signature = RequestValidator(settings.twilio_auth_token).compute_signature(signed_url, payload)

    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=payload,
        headers={"X-Twilio-Signature": signature},
    )

    assert response.status_code == 200
    assert "Logged \u00a318.40 at Dishoom under Eating Out." in response.text


def test_local_mode_allows_unsigned_request_when_token_missing(client) -> None:
    settings.environment = "local"
    settings.twilio_auth_token = ""
    payload = _base_payload(Body="GBP 9.99 lunch at Pret today", MessageSid="SM128")

    response = client.post("/webhooks/twilio/whatsapp", data=payload)

    assert response.status_code == 200
    assert "Logged \u00a39.99 at Pret" in response.text


def test_missing_from_is_rejected_without_creating_user(client, db_session: Session) -> None:
    payload = _base_payload(From="", Body="GBP 18.40 dinner at Dishoom today", MessageSid="SM150")

    response = client.post("/webhooks/twilio/whatsapp", data=payload)

    assert response.status_code == 400
    assert db_session.scalar(select(User)) is None


def test_missing_body_without_media_is_rejected_without_creating_transaction(client, db_session: Session) -> None:
    payload = _base_payload(Body="", MessageSid="SM151", NumMedia="0")

    response = client.post("/webhooks/twilio/whatsapp", data=payload)

    assert response.status_code == 400
    assert db_session.scalar(select(Transaction)) is None


def test_missing_message_sid_is_rejected(client, db_session: Session) -> None:
    payload = _base_payload(Body="GBP 18.40 dinner at Dishoom today", MessageSid="")

    response = client.post("/webhooks/twilio/whatsapp", data=payload)

    assert response.status_code == 400
    assert db_session.scalar(select(Transaction)) is None


def test_missing_body_with_media_is_allowed_and_rejected_politely(client, db_session: Session) -> None:
    payload = _base_payload(Body="", MessageSid="SM152", NumMedia="1", MediaUrl0="https://example.com/audio.ogg")

    response = client.post("/webhooks/twilio/whatsapp", data=payload)

    assert response.status_code == 200
    assert "I can only process text expenses right now" in response.text
    assert db_session.scalar(select(Transaction)) is None


def test_oversized_twilio_request_is_rejected(client, db_session: Session) -> None:
    settings.max_request_body_bytes = 10

    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=_base_payload(Body="GBP 18.40 dinner at Dishoom today", MessageSid="SM154"),
    )

    assert response.status_code == 413
    assert db_session.scalar(select(Transaction)) is None


def test_whatsapp_webhook_handles_unparseable_message(client, db_session: Session) -> None:
    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=_base_payload(Body="client coffee", MessageSid="SM129"),
    )

    assert response.status_code == 200
    assert "I could not find an amount" in response.text
    assert db_session.scalar(select(Transaction)) is None


def test_low_confidence_expense_requires_confirmation_and_does_not_create_transaction(client, db_session: Session) -> None:
    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=_base_payload(Body="\u00a312", MessageSid="SM153"),
    )

    assert response.status_code == 200
    assert "I found \u00a312.00, but I need confirmation before logging it." in response.text
    assert db_session.scalar(select(Transaction)) is None


def test_spending_question_uses_sql_and_stores_outbound_reply(client, db_session: Session) -> None:
    user = User(phone_number="+447700900123")
    db_session.add(user)
    db_session.flush()
    db_session.add(
        Transaction(
            user_id=user.id,
            amount=Decimal("42.00"),
            currency="GBP",
            merchant="Uber",
            category="Transport",
            description="Uber",
            raw_text="Uber GBP 42",
            occurred_at=datetime.now(UTC),
            confidence_score=Decimal("0.900"),
            needs_review=False,
        )
    )
    db_session.commit()

    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=_base_payload(Body="How much have I spent this month?", MessageSid="SM130"),
    )

    assert response.status_code == 200
    assert "You spent \u00a342.00 this month across 1 transactions." in response.text
    assert len(db_session.scalars(select(Transaction)).all()) == 1

    messages = db_session.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id)).all()
    assert [message.direction for message in messages] == ["inbound", "outbound"]
    assert messages[-1].body == "You spent \u00a342.00 this month across 1 transactions."


def test_new_user_start_command_returns_onboarding(client, db_session: Session) -> None:
    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=_base_payload(Body="start", MessageSid="SM131"),
    )

    assert response.status_code == 200
    assert "Hey, I&#x27;m SmartLedger." in response.text
    assert "Tesco GBP 32" in response.text
    assert db_session.scalar(select(Transaction)) is None

    user = db_session.scalar(select(User).where(User.phone_number == "+447700900123"))
    assert user is not None
    messages = db_session.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id)).all()
    assert [message.direction for message in messages] == ["inbound", "outbound"]
    assert messages[0].body == "start"
    assert messages[1].body.startswith("Hey, I'm SmartLedger.")


def test_existing_user_help_command_returns_guidance_without_transaction(client, db_session: Session) -> None:
    user = User(phone_number="+447700900123")
    db_session.add(user)
    db_session.commit()

    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=_base_payload(Body="help", MessageSid="SM132"),
    )

    assert response.status_code == 200
    assert "How much did I spend this month?" in response.text
    assert "delete that" in response.text
    assert db_session.scalar(select(Transaction)) is None

    messages = db_session.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id)).all()
    assert [message.direction for message in messages] == ["inbound", "outbound"]


def test_examples_command_does_not_create_transaction(client, db_session: Session) -> None:
    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=_base_payload(Body="examples", MessageSid="SM133"),
    )

    assert response.status_code == 200
    assert "no it was GBP 23" in response.text
    assert db_session.scalar(select(Transaction)) is None


def test_correcting_latest_transaction_amount(client, db_session: Session) -> None:
    transaction = _seed_recent_transaction(db_session, amount=Decimal("18.00"))

    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=_base_payload(Body="no it was \u00a323", MessageSid="SM141"),
    )

    assert response.status_code == 200
    assert "Updated your last transaction to \u00a323.00." in response.text
    db_session.refresh(transaction)
    assert transaction.amount == Decimal("23.00")
    assert len(db_session.scalars(select(Transaction)).all()) == 1
    _assert_latest_chat_pair(db_session, "no it was \u00a323", "Updated your last transaction to \u00a323.00.")


def test_correcting_latest_transaction_merchant(client, db_session: Session) -> None:
    transaction = _seed_recent_transaction(db_session, merchant="Tesco")

    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=_base_payload(Body="merchant was Sainsbury's", MessageSid="SM142"),
    )

    assert response.status_code == 200
    assert "Changed the merchant to Sainsbury&#x27;s." in response.text
    db_session.refresh(transaction)
    assert transaction.merchant == "Sainsbury's"
    assert len(db_session.scalars(select(Transaction)).all()) == 1


def test_correcting_latest_transaction_category(client, db_session: Session) -> None:
    transaction = _seed_recent_transaction(db_session, category="Groceries")

    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=_base_payload(Body="wrong category, it was Eating Out", MessageSid="SM143"),
    )

    assert response.status_code == 200
    assert "Changed the category to Eating Out." in response.text
    db_session.refresh(transaction)
    assert transaction.category == "Eating Out"
    assert len(db_session.scalars(select(Transaction)).all()) == 1


def test_deleting_latest_transaction(client, db_session: Session) -> None:
    _seed_recent_transaction(db_session)

    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=_base_payload(Body="delete that", MessageSid="SM144"),
    )

    assert response.status_code == 200
    assert "Deleted your last transaction." in response.text
    assert db_session.scalar(select(Transaction)) is None


def test_no_recent_transaction_found_for_correction(client, db_session: Session) -> None:
    _seed_recent_transaction(db_session, created_at=datetime.now(UTC) - timedelta(minutes=11))

    response = client.post(
        "/webhooks/twilio/whatsapp",
        data=_base_payload(Body="actually \u00a323", MessageSid="SM145"),
    )

    assert response.status_code == 200
    assert "I couldn&#x27;t find a recent transaction to correct." in response.text
    transaction = db_session.scalar(select(Transaction))
    assert transaction is not None
    assert transaction.amount == Decimal("18.00")
    assert len(db_session.scalars(select(Transaction)).all()) == 1


def _base_payload(**overrides: str) -> dict[str, str]:
    payload = {
        "From": "whatsapp:+447700900123",
        "Body": "GBP 18.40 dinner at Dishoom today",
        "MessageSid": "SM123",
        "NumMedia": "0",
        "MediaUrl0": "",
        "MediaContentType0": "",
    }
    payload.update(overrides)
    return payload


def _seed_recent_transaction(
    db_session: Session,
    amount: Decimal = Decimal("18.00"),
    merchant: str = "Tesco",
    category: str = "Groceries",
    created_at: datetime | None = None,
) -> Transaction:
    user = User(phone_number="+447700900123")
    db_session.add(user)
    db_session.flush()
    transaction = Transaction(
        user_id=user.id,
        amount=amount,
        currency="GBP",
        merchant=merchant,
        category=category,
        description=f"{merchant} {amount}",
        raw_text=f"{merchant} {amount}",
        occurred_at=datetime.now(UTC),
        confidence_score=Decimal("0.900"),
        needs_review=False,
        created_at=created_at or datetime.now(UTC),
    )
    db_session.add(transaction)
    db_session.commit()
    return transaction


def _assert_latest_chat_pair(db_session: Session, inbound: str, outbound: str) -> None:
    messages = db_session.scalars(select(ChatMessage).order_by(ChatMessage.created_at, ChatMessage.direction)).all()
    assert messages[-2].direction == "inbound"
    assert messages[-2].body == inbound
    assert messages[-1].direction == "outbound"
    assert messages[-1].body == outbound
