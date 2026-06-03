from decimal import Decimal
from enum import Enum

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import ChatMessage, Income, Transaction, User


class UserControlCommand(str, Enum):
    PRIVACY = "privacy"
    EXPORT = "export"
    DELETE = "delete"
    STOP = "stop"


def detect_user_control_command(text: str) -> UserControlCommand | None:
    normalized = text.strip().lower()
    if normalized == "privacy":
        return UserControlCommand.PRIVACY
    if normalized == "export my data":
        return UserControlCommand.EXPORT
    if normalized == "delete my data":
        return UserControlCommand.DELETE
    if normalized == "stop":
        return UserControlCommand.STOP
    return None


class UserControlService:
    def handle(self, db: Session, user: User, command: UserControlCommand) -> tuple[str, bool]:
        if command == UserControlCommand.PRIVACY:
            return self.privacy(), False
        if command == UserControlCommand.EXPORT:
            return self.export_data(db, user), False
        if command == UserControlCommand.DELETE:
            return self.delete_data(db, user)
        if command == UserControlCommand.STOP:
            user.processing_disabled = True
            return "SmartLedger is stopped. I won't process new expenses or questions. Send privacy, export my data, or delete my data anytime.", False
        raise ValueError(f"Unsupported user control command: {command}")

    def privacy(self) -> str:
        gemini_status = "enabled" if settings.gemini_api_key.strip() else "disabled"
        return (
            "Privacy: I store your WhatsApp number, income records, expenses, and chat messages so I can answer your questions. "
            f"Gemini extraction is currently {gemini_status}. "
            "Send 'export my data' to see a summary or 'delete my data' twice to remove your data."
        )

    def export_data(self, db: Session, user: User) -> str:
        incomes = db.scalars(select(Income).where(Income.user_id == user.id).order_by(Income.occurred_at.desc()).limit(10)).all()
        expenses = db.scalars(select(Transaction).where(Transaction.user_id == user.id).order_by(Transaction.occurred_at.desc()).limit(10)).all()
        messages = db.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id).order_by(ChatMessage.created_at.desc()).limit(5)).all()

        income_count = db.scalar(select(func.count()).select_from(Income).where(Income.user_id == user.id)) or 0
        expense_count = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.user_id == user.id)) or 0
        message_count = db.scalar(select(func.count()).select_from(ChatMessage).where(ChatMessage.user_id == user.id)) or 0

        lines = [
            "Your SmartLedger data:",
            f"Profile: {user.phone_number}, processing {'stopped' if user.processing_disabled else 'active'}",
            f"Income records: {income_count}",
        ]
        lines.extend(f"- {income.source}: {_money(income.amount)}" for income in incomes[:3])
        lines.append(f"Expenses: {expense_count}")
        lines.extend(f"- {expense.merchant or 'Unknown'}: {_money(expense.amount)} ({expense.category or 'Other'})" for expense in expenses[:5])
        lines.append(f"Recent messages: {message_count}")
        lines.extend(f"- {message.direction}: {message.body[:80]}" for message in messages[:3])
        return "\n".join(lines)

    def delete_data(self, db: Session, user: User) -> tuple[str, bool]:
        delete_requests = db.scalar(
            select(func.count())
            .select_from(ChatMessage)
            .where(
                ChatMessage.user_id == user.id,
                ChatMessage.direction == "inbound",
                func.lower(ChatMessage.body) == "delete my data",
            )
        )
        if (delete_requests or 0) < 2:
            return (
                "To confirm deletion, send 'delete my data' again. This will permanently remove your profile, messages, income, and expenses.",
                False,
            )

        db.delete(user)
        db.flush()
        return "Deleted your SmartLedger data.", True


def stopped_user_reply() -> str:
    return "SmartLedger is stopped, so I did not process that. Send help for options, or delete my data to remove your data."


def _money(amount: Decimal) -> str:
    return f"\u00a3{amount:.2f}"
