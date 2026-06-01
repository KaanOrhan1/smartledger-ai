import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from enum import Enum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Transaction, User

NO_RECENT_TRANSACTION_REPLY = "I couldn't find a recent transaction to correct."


class CorrectionType(str, Enum):
    AMOUNT = "amount"
    MERCHANT = "merchant"
    CATEGORY = "category"
    DELETE = "delete"


@dataclass(frozen=True)
class TransactionCorrection:
    correction_type: CorrectionType
    value: Decimal | str | None = None


class TransactionCorrectionDetector:
    amount_pattern = re.compile(
        r"(?:\u00a3|gbp\s*)?(?P<amount>\d+(?:[.,]\d{1,2})?)\s*(?:pounds?|quid)?",
        re.IGNORECASE,
    )
    merchant_pattern = re.compile(r"\bmerchant\s+was\s+(?P<merchant>[A-Za-z0-9&' .-]{2,80})", re.IGNORECASE)
    category_pattern = re.compile(
        r"\b(?:wrong\s+category,\s*)?(?:category\s+was|it\s+was)\s+(?P<category>[A-Za-z ]{3,40})",
        re.IGNORECASE,
    )
    delete_pattern = re.compile(r"\b(delete that|undo last)\b", re.IGNORECASE)
    amount_triggers = ("no it was", "change it to", "actually")

    categories = {
        "groceries": "Groceries",
        "transport": "Transport",
        "eating out": "Eating Out",
        "food": "Eating Out",
        "shopping": "Shopping",
        "bills": "Bills",
        "entertainment": "Entertainment",
        "health": "Health",
        "other": "Other",
    }

    def detect(self, text: str) -> TransactionCorrection | None:
        lowered = text.strip().lower()
        if not lowered:
            return None

        if self.delete_pattern.search(lowered):
            return TransactionCorrection(CorrectionType.DELETE)

        merchant_match = self.merchant_pattern.search(text)
        if merchant_match:
            merchant = merchant_match.group("merchant").strip(" .")
            return TransactionCorrection(CorrectionType.MERCHANT, merchant)

        category_match = self.category_pattern.search(text)
        if category_match and ("category" in lowered or "wrong category" in lowered):
            category = self._normalize_category(category_match.group("category"))
            if category:
                return TransactionCorrection(CorrectionType.CATEGORY, category)

        if any(trigger in lowered for trigger in self.amount_triggers):
            amount = self._amount_from_text(text)
            if amount is not None:
                return TransactionCorrection(CorrectionType.AMOUNT, amount)

        return None

    def _amount_from_text(self, text: str) -> Decimal | None:
        match = self.amount_pattern.search(text)
        if not match:
            return None
        try:
            return Decimal(match.group("amount").replace(",", ".")).quantize(Decimal("0.01"))
        except InvalidOperation:
            return None

    def _normalize_category(self, raw_category: str) -> str | None:
        normalized = raw_category.strip(" .").lower()
        return self.categories.get(normalized)


class TransactionCorrectionService:
    def apply(
        self,
        db: Session,
        user: User,
        correction: TransactionCorrection,
        reference_time: datetime | None = None,
    ) -> str:
        transaction = self._latest_recent_transaction(db, user, reference_time or datetime.now(UTC))
        if transaction is None:
            return NO_RECENT_TRANSACTION_REPLY

        if correction.correction_type == CorrectionType.DELETE:
            db.delete(transaction)
            return "Deleted your last transaction."

        if correction.correction_type == CorrectionType.AMOUNT:
            amount = correction.value
            if not isinstance(amount, Decimal):
                return NO_RECENT_TRANSACTION_REPLY
            transaction.amount = amount
            transaction.needs_review = False
            return f"Updated your last transaction to \u00a3{amount:.2f}."

        if correction.correction_type == CorrectionType.MERCHANT:
            merchant = str(correction.value or "").strip()
            transaction.merchant = merchant
            transaction.needs_review = False
            return f"Changed the merchant to {merchant}."

        category = str(correction.value or "").strip()
        transaction.category = category
        transaction.needs_review = False
        return f"Changed the category to {category}."

    def _latest_recent_transaction(self, db: Session, user: User, now: datetime) -> Transaction | None:
        cutoff = now - timedelta(minutes=10)
        return db.scalar(
            select(Transaction)
            .where(
                Transaction.user_id == user.id,
                Transaction.created_at >= cutoff,
            )
            .order_by(Transaction.created_at.desc(), Transaction.occurred_at.desc())
            .limit(1)
        )
