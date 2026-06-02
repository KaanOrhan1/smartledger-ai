from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import Income, Transaction, User
from app.services.spending_copilot import MessageIntent, QueryDetector, SpendingCopilot, SpendingQuestionType


def test_query_detector_distinguishes_expense_logging_messages() -> None:
    detector = QueryDetector()

    assert detector.detect("Tesco \u00a332") == MessageIntent.EXPENSE_LOG
    assert detector.detect("Uber \u00a314") == MessageIntent.EXPENSE_LOG
    assert detector.detect("Lunch \u00a312") == MessageIntent.EXPENSE_LOG


def test_total_spend_this_month(db_session: Session) -> None:
    user = _seed_user_with_transactions(db_session)

    answer = SpendingCopilot().answer(
        db_session,
        user,
        QueryDetector().parse_question("How much have I spent this month?"),
        reference_time=_now(),
    )

    assert answer == "You spent \u00a3380.00 this month across 11 transactions."


def test_total_spend_this_week(db_session: Session) -> None:
    user = _seed_user_with_transactions(db_session)

    answer = SpendingCopilot().answer(
        db_session,
        user,
        QueryDetector().parse_question("How much did I spend this week?"),
        reference_time=_now(),
    )

    assert answer == "You spent \u00a3368.00 this week across 10 transactions."


def test_spend_by_merchant(db_session: Session) -> None:
    user = _seed_user_with_transactions(db_session)

    answer = SpendingCopilot().answer(
        db_session,
        user,
        QueryDetector().parse_question("How much did I spend on Uber this month?"),
        reference_time=_now(),
    )

    assert answer == "You spent \u00a3124.00 on Uber this month across 8 transactions."


def test_spend_by_category(db_session: Session) -> None:
    user = _seed_user_with_transactions(db_session)

    answer = SpendingCopilot().answer(
        db_session,
        user,
        QueryDetector().parse_question("How much did I spend on food this week?"),
        reference_time=_now(),
    )

    assert answer == "You spent \u00a3218.00 on Eating Out this week across 2 transactions."


def test_biggest_category(db_session: Session) -> None:
    user = _seed_user_with_transactions(db_session)

    answer = SpendingCopilot().answer(
        db_session,
        user,
        QueryDetector().parse_question("What was my biggest spending category this month?"),
        reference_time=_now(),
    )

    assert answer == "Your biggest category this month is Eating Out (\u00a3218.00)."


def test_top_5_merchants_this_month(db_session: Session) -> None:
    user = _seed_user_with_transactions(db_session)
    question = QueryDetector().parse_question("What are my top 5 merchants this month?")

    assert question is not None
    assert question.question_type == SpendingQuestionType.TOP_MERCHANTS

    answer = SpendingCopilot().answer(db_session, user, question, reference_time=_now())

    assert answer == (
        "Top merchants this month:\n"
        "1. Uber: \u00a3124.00\n"
        "2. Nando's: \u00a3118.00\n"
        "3. Dishoom: \u00a3100.00\n"
        "4. Tesco: \u00a338.00"
    )


def test_compare_this_month_vs_last_month(db_session: Session) -> None:
    user = _seed_user_with_transactions(db_session)
    question = QueryDetector().parse_question("Compare this month vs last month spending.")

    assert question is not None
    assert question.question_type == SpendingQuestionType.COMPARE_MONTHS

    answer = SpendingCopilot().answer(db_session, user, question, reference_time=_now())

    assert answer == "This month: \u00a3380.00. Last month: \u00a31059.00. You're down \u00a3679.00."


def test_where_did_my_money_go_this_month(db_session: Session) -> None:
    user = _seed_user_with_transactions(db_session)
    question = QueryDetector().parse_question("Where did my money go this month?")

    assert question is not None
    assert question.question_type == SpendingQuestionType.MONEY_FLOW

    answer = SpendingCopilot().answer(db_session, user, question, reference_time=_now())

    assert answer == (
        "Where your money went this month:\n"
        "Eating Out: \u00a3218.00\n"
        "Transport: \u00a3124.00\n"
        "Groceries: \u00a338.00"
    )


def test_affordability_with_income_and_spending_history(db_session: Session) -> None:
    user = _seed_user_with_transactions(db_session)
    _add_income(db_session, user, Decimal("2400.00"), "Salary", _now())
    _add_income(db_session, user, Decimal("2400.00"), "Salary", datetime(2026, 5, 20, 12, 0, tzinfo=UTC))
    db_session.commit()
    question = QueryDetector().parse_question("Can I afford a \u00a3700 holiday?")

    assert question is not None
    assert question.question_type == SpendingQuestionType.AFFORDABILITY

    answer = SpendingCopilot().answer(db_session, user, question, reference_time=_now())

    assert answer == (
        "Based on your logged income (\u00a32400.00/month) and average spending "
        "(\u00a3719.50/month), a \u00a3700.00 holiday appears affordable, "
        "within your usual monthly buffer."
    )


def test_affordability_purchase_this_month_cleans_item_label(db_session: Session) -> None:
    user = _seed_user_with_transactions(db_session)
    _add_income(db_session, user, Decimal("2400.00"), "Salary", _now())
    db_session.commit()
    question = QueryDetector().parse_question("Can I afford a \u00a3300 purchase this month?")

    assert question is not None
    assert question.item == "purchase"

    answer = SpendingCopilot().answer(db_session, user, question, reference_time=_now())

    assert "a \u00a3300.00 purchase appears affordable" in answer


def test_affordability_laptop_question_with_income_and_spending_history(db_session: Session) -> None:
    user = _seed_user_with_transactions(db_session)
    _add_income(db_session, user, Decimal("2400.00"), "Salary", _now())
    db_session.commit()
    question = QueryDetector().parse_question("Can I afford a \u00a31200 laptop?")

    assert question is not None
    assert question.question_type == SpendingQuestionType.AFFORDABILITY
    assert question.amount == Decimal("1200.00")
    assert question.item == "laptop"

    answer = SpendingCopilot().answer(db_session, user, question, reference_time=_now())

    assert answer == (
        "Based on your logged income (\u00a32400.00/month) and average spending "
        "(\u00a3719.50/month), a \u00a31200.00 laptop appears affordable, "
        "but would reduce your monthly buffer significantly."
    )


def test_affordability_missing_income(db_session: Session) -> None:
    user = _seed_user_with_transactions(db_session)
    question = QueryDetector().parse_question("Can I afford a \u00a31200 laptop?")

    answer = SpendingCopilot().answer(db_session, user, question, reference_time=_now())

    assert answer == "I need logged income before I can assess affordability."


def test_affordability_missing_spending_history(db_session: Session) -> None:
    user = User(phone_number="+447700900998")
    db_session.add(user)
    db_session.flush()
    _add_income(db_session, user, Decimal("2400.00"), "Salary", _now())
    db_session.commit()
    question = QueryDetector().parse_question("Can I afford a \u00a31200 laptop?")

    answer = SpendingCopilot().answer(db_session, user, question, reference_time=_now())

    assert answer == "I need spending history before I can assess affordability."


def test_affordability_missing_income_and_spending_history(db_session: Session) -> None:
    user = User(phone_number="+447700900997")
    db_session.add(user)
    db_session.commit()
    question = QueryDetector().parse_question("Can I afford a \u00a31200 laptop?")

    answer = SpendingCopilot().answer(db_session, user, question, reference_time=_now())

    assert answer == "I need logged income and spending history before I can assess affordability."


def test_last_10_expenses(db_session: Session) -> None:
    user = _seed_user_with_transactions(db_session)

    answer = SpendingCopilot().answer(
        db_session,
        user,
        QueryDetector().parse_question("Show my last 10 expenses."),
        reference_time=_now(),
    )

    assert answer.startswith("Last expenses:\n")
    assert "Uber \u00a320.00" in answer
    assert "Nando's \u00a3118.00" in answer


def _seed_user_with_transactions(db: Session) -> User:
    user = User(phone_number="+447700900999")
    db.add(user)
    db.flush()

    amounts = [Decimal("10.00"), Decimal("12.00"), Decimal("14.00"), Decimal("16.00"), Decimal("18.00"), Decimal("20.00"), Decimal("22.00"), Decimal("12.00")]
    for index, amount in enumerate(amounts):
        _add_transaction(db, user, amount, "Uber", "Transport", _now() - timedelta(days=index))

    _add_transaction(db, user, Decimal("100.00"), "Dishoom", "Eating Out", _now() - timedelta(days=1))
    _add_transaction(db, user, Decimal("118.00"), "Nando's", "Eating Out", _now() - timedelta(days=2))
    _add_transaction(db, user, Decimal("38.00"), "Tesco", "Groceries", _now() - timedelta(days=3))
    _add_transaction(db, user, Decimal("60.00"), "Amazon", "Shopping", datetime(2026, 5, 31, 12, 0, tzinfo=UTC))
    _add_transaction(db, user, Decimal("999.00"), "Old Shop", "Shopping", datetime(2026, 5, 1, 12, 0, tzinfo=UTC))

    db.commit()
    return user


def _add_transaction(db: Session, user: User, amount: Decimal, merchant: str, category: str, occurred_at: datetime) -> None:
    db.add(
        Transaction(
            user_id=user.id,
            amount=amount,
            currency="GBP",
            merchant=merchant,
            category=category,
            description=f"{merchant} {amount}",
            raw_text=f"{merchant} {amount}",
            occurred_at=occurred_at,
            confidence_score=Decimal("0.900"),
            needs_review=False,
        )
    )


def _add_income(db: Session, user: User, amount: Decimal, source: str, occurred_at: datetime) -> None:
    db.add(
        Income(
            user_id=user.id,
            amount=amount,
            currency="GBP",
            source=source,
            raw_text=f"{source} {amount}",
            occurred_at=occurred_at,
        )
    )


def _now() -> datetime:
    return datetime(2026, 6, 21, 12, 0, tzinfo=UTC)
