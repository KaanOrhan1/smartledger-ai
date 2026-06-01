import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from app.models import Income, User


@dataclass(frozen=True)
class ParsedIncome:
    amount: Decimal
    source: str
    raw_text: str
    occurred_at: datetime


class IncomeDetector:
    sources = ("salary", "income", "freelance", "bonus")
    amount_pattern = re.compile(
        r"(?:\u00a3|gbp\s*)?(?P<amount>\d+(?:[.,]\d{1,2})?)",
        re.IGNORECASE,
    )

    def parse(self, text: str, reference_time: datetime | None = None) -> ParsedIncome | None:
        stripped = text.strip()
        lowered = stripped.lower()
        source = next((source for source in self.sources if lowered.startswith(source)), None)
        if source is None:
            return None

        amount_match = self.amount_pattern.search(stripped)
        if not amount_match:
            return None

        try:
            amount = Decimal(amount_match.group("amount").replace(",", ".")).quantize(Decimal("0.01"))
        except InvalidOperation:
            return None

        return ParsedIncome(
            amount=amount,
            source=source.title(),
            raw_text=stripped,
            occurred_at=reference_time or datetime.now(UTC),
        )


def log_income(db: Session, user: User, income: ParsedIncome) -> str:
    db.add(
        Income(
            user_id=user.id,
            amount=income.amount,
            currency="GBP",
            source=income.source,
            raw_text=income.raw_text,
            occurred_at=income.occurred_at,
        )
    )
    return f"Logged income {_money(income.amount)} from {income.source}."


def _money(amount: Decimal) -> str:
    return f"\u00a3{amount:.2f}"
