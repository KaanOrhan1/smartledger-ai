from datetime import UTC, datetime
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger, mask_phone
from app.models import ChatMessage, Transaction, User
from app.schemas.expense import ParsedExpense
from app.services.expense_parser import ExpenseParser
from app.services.help_commands import ONBOARDING_MESSAGE, is_help_command
from app.services.income_logging import IncomeDetector, log_income
from app.services.spending_copilot import MessageIntent, QueryDetector, SpendingCopilot
from app.services.transaction_corrections import TransactionCorrectionDetector, TransactionCorrectionService
from app.services.user_controls import UserControlService, detect_user_control_command, stopped_user_reply

logger = get_logger(__name__)


@dataclass(frozen=True)
class MessageHandlingResult:
    reply: str
    user_deleted: bool = False


def process_text_message(
    db: Session,
    whatsapp_number: str,
    body: str,
    parser: ExpenseParser,
    provider: str,
    provider_message_sid: str | None = None,
    reference_time: datetime | None = None,
) -> str:
    user = get_or_create_user(db, normalize_whatsapp_number(whatsapp_number))
    store_inbound_message(db, user, body, provider=provider, provider_message_sid=provider_message_sid)
    db.flush()

    result = handle_text_message(db, user, body, parser, reference_time=reference_time)
    if not result.user_deleted:
        store_outbound_message(db, user, result.reply, provider=provider)
    return result.reply


def reply_to_text_message(
    db: Session,
    user: User,
    body: str,
    parser: ExpenseParser,
    reference_time: datetime | None = None,
) -> str:
    return handle_text_message(db, user, body, parser, reference_time=reference_time).reply


def handle_text_message(
    db: Session,
    user: User,
    body: str,
    parser: ExpenseParser,
    reference_time: datetime | None = None,
) -> MessageHandlingResult:
    control_command = detect_user_control_command(body)
    if control_command:
        reply, user_deleted = UserControlService().handle(db, user, control_command)
        return MessageHandlingResult(reply=reply, user_deleted=user_deleted)

    if is_help_command(body):
        return MessageHandlingResult(reply=ONBOARDING_MESSAGE)

    if user.processing_disabled:
        return MessageHandlingResult(reply=stopped_user_reply())

    now = reference_time or datetime.now(UTC)
    correction = TransactionCorrectionDetector().detect(body)
    if correction:
        return MessageHandlingResult(reply=TransactionCorrectionService().apply(db, user, correction, reference_time=now))

    income = IncomeDetector().parse(body, reference_time=now)
    if income:
        return MessageHandlingResult(reply=log_income(db, user, income))

    detector = QueryDetector()
    question = detector.parse_question(body)
    if question and detector.detect(body) == MessageIntent.SPENDING_QUESTION:
        return MessageHandlingResult(reply=SpendingCopilot().answer(db, user, question, reference_time=now))

    parsed = parser.parse(body, reference_time=now)
    return MessageHandlingResult(reply=handle_parsed_expense(db, user, body, parsed))


def get_or_create_user(db: Session, phone_number: str) -> User:
    if not phone_number.strip():
        raise ValueError("phone_number is required")
    user = db.scalar(select(User).where(User.phone_number == phone_number))
    if user:
        logger.info("user_found", extra={"user_id": str(user.id), "phone": mask_phone(phone_number)})
        return user
    user = User(phone_number=phone_number)
    db.add(user)
    db.flush()
    logger.info("user_created", extra={"user_id": str(user.id), "phone": mask_phone(phone_number)})
    return user


def store_inbound_message(
    db: Session,
    user: User,
    body: str,
    provider: str,
    provider_message_sid: str | None = None,
) -> None:
    db.add(
        ChatMessage(
            user_id=user.id,
            direction="inbound",
            provider=provider,
            provider_message_sid=provider_message_sid,
            body=body,
        )
    )


def store_outbound_message(db: Session, user: User, reply: str, provider: str) -> None:
    db.add(ChatMessage(user_id=user.id, direction="outbound", provider=provider, body=reply))


def handle_parsed_expense(db: Session, user: User, raw_text: str, parsed: ParsedExpense) -> str:
    if parsed.amount is None:
        return "I could not find an amount. Try: 'GBP 12.50 lunch at Pret today'."

    if parsed.needs_review or parsed.confidence_score < Decimal("0.800"):
        logger.info(
            "parser_needs_review",
            extra={
                "user_id": str(user.id),
                "confidence_score": str(parsed.confidence_score),
                "needs_review": parsed.needs_review,
            },
        )
        merchant = f" at {parsed.merchant}" if parsed.merchant else ""
        category = f" under {parsed.category}" if parsed.category else ""
        return f"I found {format_money(parsed.amount)}{merchant}{category}, but I need confirmation before logging it."

    transaction = Transaction(
        user_id=user.id,
        amount=parsed.amount,
        currency=parsed.currency,
        merchant=parsed.merchant,
        category=parsed.category,
        description=parsed.description,
        raw_text=raw_text,
        occurred_at=parsed.occurred_at or datetime.now(UTC),
        confidence_score=parsed.confidence_score,
        needs_review=parsed.needs_review,
    )
    db.add(transaction)
    logger.info(
        "transaction_created",
        extra={
            "user_id": str(user.id),
            "amount": str(parsed.amount),
            "currency": parsed.currency,
            "category": parsed.category,
        },
    )

    merchant = f" at {parsed.merchant}" if parsed.merchant else ""
    category = f" under {parsed.category}" if parsed.category else ""
    review = " I marked it for review." if parsed.needs_review else ""
    return f"Logged {format_money(parsed.amount)}{merchant}{category}.{review}"


def normalize_whatsapp_number(value: str) -> str:
    return value.removeprefix("whatsapp:").strip()


def format_money(amount: Decimal) -> str:
    return f"\u00a3{amount:.2f}"
