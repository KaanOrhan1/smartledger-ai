import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import Enum

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.models import Income, Transaction, User


class MessageIntent(str, Enum):
    EXPENSE_LOG = "expense_log"
    SPENDING_QUESTION = "spending_question"


class SpendingQuestionType(str, Enum):
    TOTAL_MONTH = "total_month"
    TOTAL_WEEK = "total_week"
    MERCHANT = "merchant"
    CATEGORY = "category"
    BIGGEST_CATEGORY = "biggest_category"
    TOP_MERCHANTS = "top_merchants"
    COMPARE_MONTHS = "compare_months"
    MONEY_FLOW = "money_flow"
    AFFORDABILITY = "affordability"
    LAST_10 = "last_10"


@dataclass(frozen=True)
class SpendingQuestion:
    question_type: SpendingQuestionType
    period: str | None = None
    merchant: str | None = None
    category: str | None = None
    amount: Decimal | None = None
    item: str | None = None


class QueryDetector:
    category_aliases = {
        "food": "Eating Out",
        "eating out": "Eating Out",
        "restaurant": "Eating Out",
        "restaurants": "Eating Out",
        "groceries": "Groceries",
        "grocery": "Groceries",
        "transport": "Transport",
        "travel": "Transport",
        "shopping": "Shopping",
        "bills": "Bills",
        "entertainment": "Entertainment",
        "health": "Health",
        "other": "Other",
    }

    def detect(self, text: str) -> MessageIntent:
        return MessageIntent.SPENDING_QUESTION if self.parse_question(text) else MessageIntent.EXPENSE_LOG

    def parse_question(self, text: str) -> SpendingQuestion | None:
        lowered = text.strip().lower()
        if not lowered:
            return None
        if not self._looks_like_spending_question(lowered):
            return None

        affordability = self._affordability_from_text(text)
        if affordability:
            return affordability

        if re.search(r"\b(last|show)\b.*\b(10|ten)\b.*\bexpenses?\b", lowered):
            return SpendingQuestion(SpendingQuestionType.LAST_10)

        if "top" in lowered and "merchant" in lowered:
            return SpendingQuestion(SpendingQuestionType.TOP_MERCHANTS, period=self._period_from_text(lowered) or "month")

        if "compare" in lowered and "this month" in lowered and "last month" in lowered:
            return SpendingQuestion(SpendingQuestionType.COMPARE_MONTHS)

        if "where" in lowered and "money" in lowered and "go" in lowered:
            return SpendingQuestion(SpendingQuestionType.MONEY_FLOW, period=self._period_from_text(lowered) or "month")

        if "biggest" in lowered and "category" in lowered:
            return SpendingQuestion(SpendingQuestionType.BIGGEST_CATEGORY, period=self._period_from_text(lowered) or "month")

        period = self._period_from_text(lowered)
        merchant = self._merchant_from_text(text)
        if merchant:
            return SpendingQuestion(SpendingQuestionType.MERCHANT, period=period or "month", merchant=merchant)

        category = self._category_from_text(lowered)
        if category:
            return SpendingQuestion(SpendingQuestionType.CATEGORY, period=period or "month", category=category)

        if "how much" in lowered and ("spent" in lowered or "spend" in lowered):
            if period == "week":
                return SpendingQuestion(SpendingQuestionType.TOTAL_WEEK, period="week")
            if period == "month" or "spent" in lowered or "spend" in lowered:
                return SpendingQuestion(SpendingQuestionType.TOTAL_MONTH, period="month")

        return None

    def _looks_like_spending_question(self, lowered: str) -> bool:
        return (
            lowered.startswith("how much")
            or lowered.startswith("what was")
            or lowered.startswith("what are")
            or lowered.startswith("compare")
            or lowered.startswith("where")
            or lowered.startswith("can i afford")
            or lowered.startswith("show ")
            or lowered.startswith("show my")
        )

    def _period_from_text(self, lowered: str) -> str | None:
        if "week" in lowered:
            return "week"
        if "month" in lowered:
            return "month"
        return None

    def _merchant_from_text(self, text: str) -> str | None:
        match = re.search(r"\b(?:on|at|with)\s+([A-Za-z0-9&' .-]+?)(?:\s+this\s+(?:month|week)|\?|$)", text, re.IGNORECASE)
        if not match:
            return None
        merchant = match.group(1).strip(" .-?")
        if merchant.lower() in self.category_aliases:
            return None
        return merchant or None

    def _category_from_text(self, lowered: str) -> str | None:
        for alias, category in self.category_aliases.items():
            if re.search(rf"\b{re.escape(alias)}\b", lowered):
                return category
        return None

    def _affordability_from_text(self, text: str) -> SpendingQuestion | None:
        match = re.search(
            r"\bcan\s+i\s+afford\s+(?:a|an)?\s*(?:\u00a3|gbp\s*)?(?P<amount>\d+(?:[.,]\d{1,2})?)\s*(?P<item>[A-Za-z0-9&' .-]+)?",
            text,
            re.IGNORECASE,
        )
        if not match:
            return None
        amount = Decimal(match.group("amount").replace(",", ".")).quantize(Decimal("0.01"))
        item = (match.group("item") or "purchase").strip(" .-?") or "purchase"
        item = re.sub(r"\s+this\s+month$", "", item, flags=re.IGNORECASE).strip() or "purchase"
        return SpendingQuestion(SpendingQuestionType.AFFORDABILITY, amount=amount, item=item)


class SpendingCopilot:
    def answer(self, db: Session, user: User, question: SpendingQuestion, reference_time: datetime | None = None) -> str:
        now = reference_time or datetime.now(UTC)
        if question.question_type == SpendingQuestionType.LAST_10:
            return self._last_10_expenses(db, user)
        if question.question_type == SpendingQuestionType.TOP_MERCHANTS:
            return self.top_merchants(db, user, question.period or "month", now)
        if question.question_type == SpendingQuestionType.COMPARE_MONTHS:
            return self.compare_this_month_vs_last_month(db, user, now)
        if question.question_type == SpendingQuestionType.MONEY_FLOW:
            return self.money_flow(db, user, question.period or "month", now)
        if question.question_type == SpendingQuestionType.AFFORDABILITY:
            return self.affordability(db, user, question.amount or Decimal("0.00"), question.item or "purchase", now)
        if question.question_type == SpendingQuestionType.BIGGEST_CATEGORY:
            return self._biggest_category(db, user, question.period or "month", now)
        if question.question_type == SpendingQuestionType.MERCHANT:
            return self._spend_by_merchant(db, user, question.merchant or "", question.period or "month", now)
        if question.question_type == SpendingQuestionType.CATEGORY:
            return self._spend_by_category(db, user, question.category or "Other", question.period or "month", now)
        if question.question_type == SpendingQuestionType.TOTAL_WEEK:
            return self._total_spend(db, user, "week", now)
        return self._total_spend(db, user, "month", now)

    def _total_spend(self, db: Session, user: User, period: str, now: datetime) -> str:
        start, end = self._period_bounds(period, now)
        total, count = self._sum_and_count(db, user, start, end)
        return f"You spent {self._money(total)} this {period} across {count} transactions."

    def _spend_by_merchant(self, db: Session, user: User, merchant: str, period: str, now: datetime) -> str:
        start, end = self._period_bounds(period, now)
        total, count = self._sum_and_count(db, user, start, end, merchant=merchant)
        return f"You spent {self._money(total)} on {merchant} this {period} across {count} transactions."

    def _spend_by_category(self, db: Session, user: User, category: str, period: str, now: datetime) -> str:
        start, end = self._period_bounds(period, now)
        total, count = self._sum_and_count(db, user, start, end, category=category)
        return f"You spent {self._money(total)} on {category} this {period} across {count} transactions."

    def _biggest_category(self, db: Session, user: User, period: str, now: datetime) -> str:
        start, end = self._period_bounds(period, now)
        row = db.execute(
            select(Transaction.category, func.coalesce(func.sum(Transaction.amount), 0).label("total"))
            .where(
                Transaction.user_id == user.id,
                Transaction.occurred_at >= start,
                Transaction.occurred_at < end,
            )
            .group_by(Transaction.category)
            .order_by(desc("total"))
            .limit(1)
        ).first()
        if row is None:
            return f"No spending found this {period}."
        category = row[0] or "Other"
        return f"Your biggest category this {period} is {category} ({self._money(row[1])})."

    def top_merchants(self, db: Session, user: User, period: str, now: datetime) -> str:
        start, end = self._period_bounds(period, now)
        rows = db.execute(
            select(
                func.coalesce(Transaction.merchant, "Unknown").label("merchant"),
                func.coalesce(func.sum(Transaction.amount), 0).label("total"),
            )
            .where(
                Transaction.user_id == user.id,
                Transaction.occurred_at >= start,
                Transaction.occurred_at < end,
            )
            .group_by(func.coalesce(Transaction.merchant, "Unknown"))
            .order_by(desc("total"), "merchant")
            .limit(5)
        ).all()
        if not rows:
            return f"No spending found this {period}."
        lines = [f"{index}. {merchant}: {self._money(total)}" for index, (merchant, total) in enumerate(rows, start=1)]
        return f"Top merchants this {period}:\n" + "\n".join(lines)

    def compare_this_month_vs_last_month(self, db: Session, user: User, now: datetime) -> str:
        this_start, this_end = self._period_bounds("month", now)
        last_end = this_start
        if this_start.month == 1:
            last_start = this_start.replace(year=this_start.year - 1, month=12)
        else:
            last_start = this_start.replace(month=this_start.month - 1)

        this_total, _this_count = self._sum_and_count(db, user, this_start, this_end)
        last_total, _last_count = self._sum_and_count(db, user, last_start, last_end)
        difference = this_total - last_total

        if difference > 0:
            movement = f"up {self._money(difference)}"
        elif difference < 0:
            movement = f"down {self._money(abs(difference))}"
        else:
            movement = "unchanged"

        return f"This month: {self._money(this_total)}. Last month: {self._money(last_total)}. You're {movement}."

    def money_flow(self, db: Session, user: User, period: str, now: datetime) -> str:
        start, end = self._period_bounds(period, now)
        rows = db.execute(
            select(
                func.coalesce(Transaction.category, "Other").label("category"),
                func.coalesce(func.sum(Transaction.amount), 0).label("total"),
            )
            .where(
                Transaction.user_id == user.id,
                Transaction.occurred_at >= start,
                Transaction.occurred_at < end,
            )
            .group_by(func.coalesce(Transaction.category, "Other"))
            .order_by(desc("total"), "category")
            .limit(5)
        ).all()
        if not rows:
            return f"No spending found this {period}."
        lines = [f"{category}: {self._money(total)}" for category, total in rows]
        return f"Where your money went this {period}:\n" + "\n".join(lines)

    def affordability(self, db: Session, user: User, purchase_amount: Decimal, item: str, now: datetime) -> str:
        income_average = self._monthly_average(db, user, Income.amount, Income.occurred_at, Income)
        spending_average = self._monthly_average(db, user, Transaction.amount, Transaction.occurred_at, Transaction)

        if income_average is None and spending_average is None:
            return "I need logged income and spending history before I can assess affordability."
        if income_average is None:
            return "I need logged income before I can assess affordability."
        if spending_average is None:
            return "I need spending history before I can assess affordability."

        monthly_buffer = income_average - spending_average
        item_label = item or "purchase"
        if monthly_buffer >= purchase_amount:
            assessment = "appears affordable"
        elif monthly_buffer > 0:
            assessment = "may be tight"
        else:
            assessment = "does not look affordable"

        buffer_note = "but would reduce your monthly buffer significantly" if purchase_amount > monthly_buffer * Decimal("0.5") else "within your usual monthly buffer"
        return (
            f"Based on your logged income ({self._money(income_average)}/month) and average spending "
            f"({self._money(spending_average)}/month), a {self._money(purchase_amount)} {item_label} "
            f"{assessment}, {buffer_note}."
        )

    def _monthly_average(self, db: Session, user: User, amount_column, occurred_at_column, model) -> Decimal | None:
        rows = db.execute(
            select(amount_column, occurred_at_column).where(model.user_id == user.id)
        ).all()
        if not rows:
            return None

        totals_by_month: dict[tuple[int, int], Decimal] = {}
        for amount, occurred_at in rows:
            month_key = (occurred_at.year, occurred_at.month)
            totals_by_month[month_key] = totals_by_month.get(month_key, Decimal("0.00")) + Decimal(amount)

        if not totals_by_month:
            return None
        total = sum(totals_by_month.values(), Decimal("0.00"))
        return (total / Decimal(len(totals_by_month))).quantize(Decimal("0.01"))

    def _last_10_expenses(self, db: Session, user: User) -> str:
        transactions = db.scalars(
            select(Transaction)
            .where(Transaction.user_id == user.id)
            .order_by(Transaction.occurred_at.desc(), Transaction.created_at.desc())
            .limit(10)
        ).all()
        if not transactions:
            return "No expenses found yet."
        lines = []
        for transaction in transactions:
            merchant = transaction.merchant or transaction.category or "Expense"
            lines.append(f"{transaction.occurred_at:%d %b}: {merchant} {self._money(transaction.amount)}")
        return "Last expenses:\n" + "\n".join(lines)

    def _sum_and_count(
        self,
        db: Session,
        user: User,
        start: datetime,
        end: datetime,
        merchant: str | None = None,
        category: str | None = None,
    ) -> tuple[Decimal, int]:
        filters = [
            Transaction.user_id == user.id,
            Transaction.occurred_at >= start,
            Transaction.occurred_at < end,
        ]
        if merchant:
            filters.append(Transaction.merchant.ilike(merchant))
        if category:
            filters.append(Transaction.category == category)
        row = db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0), func.count(Transaction.id)).where(*filters)
        ).one()
        return Decimal(row[0] or 0), int(row[1] or 0)

    def _period_bounds(self, period: str, now: datetime) -> tuple[datetime, datetime]:
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        if period == "week":
            start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
            return start, start + timedelta(days=7)
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if start.month == 12:
            end = start.replace(year=start.year + 1, month=1)
        else:
            end = start.replace(month=start.month + 1)
        return start, end

    def _money(self, amount: Decimal) -> str:
        return f"\u00a3{amount:.2f}"
