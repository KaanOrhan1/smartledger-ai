import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.core.config import settings
from app.core.logging import get_logger
from app.schemas.expense import ParsedExpense

logger = get_logger(__name__)


class ExpenseParser(Protocol):
    def parse(self, text: str, reference_time: datetime | None = None) -> ParsedExpense:
        """Extract one expense from a user message."""


class RuleBasedExpenseParser:
    amount_pattern = re.compile(
        "(?:(?P<symbol>GBP|USD|EUR|gbp|usd|eur|\\u00a3|\\$|\\u20ac)\\s*"
        "(?P<symbol_amount>\\d+(?:[.,]\\d{1,2})?)|"
        "(?P<code_amount>\\d+(?:[.,]\\d{1,2})?)\\s*"
        "(?P<code>gbp|pounds?|quid|usd|dollars?|eur|euros?))",
        re.IGNORECASE,
    )
    word_amount_pattern = re.compile(
        r"\b(?P<word>one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
        r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty)\s+"
        r"(?P<currency>pounds?|quid)\b",
        re.IGNORECASE,
    )
    merchant_pattern = re.compile(r"\b(?:at|from|to|on)\s+(?P<merchant>[A-Za-z0-9&' .-]{2,60})", re.IGNORECASE)

    category_keywords = {
        "Groceries": ("tesco", "groceries", "supermarket", "aldi", "lidl", "sainsbury", "waitrose"),
        "Transport": ("uber", "taxi", "train", "bus", "tube", "fuel", "parking"),
        "Eating Out": ("lunch", "dinner", "coffee", "restaurant", "meal", "breakfast", "deliveroo", "nando"),
        "Shopping": ("amazon", "clothes", "shopping"),
        "Bills": ("bill", "rent", "utilities", "electricity", "gas", "internet", "subscription"),
        "Entertainment": ("cinema", "movie", "concert", "netflix", "spotify"),
        "Health": ("pharmacy", "doctor", "dentist", "medicine"),
    }
    currency_by_symbol = {"\u00a3": "GBP", "$": "USD", "\u20ac": "EUR", "GBP": "GBP", "USD": "USD", "EUR": "EUR"}
    number_words = {
        "one": Decimal("1"),
        "two": Decimal("2"),
        "three": Decimal("3"),
        "four": Decimal("4"),
        "five": Decimal("5"),
        "six": Decimal("6"),
        "seven": Decimal("7"),
        "eight": Decimal("8"),
        "nine": Decimal("9"),
        "ten": Decimal("10"),
        "eleven": Decimal("11"),
        "twelve": Decimal("12"),
        "thirteen": Decimal("13"),
        "fourteen": Decimal("14"),
        "fifteen": Decimal("15"),
        "sixteen": Decimal("16"),
        "seventeen": Decimal("17"),
        "eighteen": Decimal("18"),
        "nineteen": Decimal("19"),
        "twenty": Decimal("20"),
        "thirty": Decimal("30"),
        "forty": Decimal("40"),
        "fifty": Decimal("50"),
    }

    def parse(self, text: str, reference_time: datetime | None = None) -> ParsedExpense:
        now = reference_time or datetime.now(UTC)
        amount_match = self.amount_pattern.search(text)
        word_amount_match = self.word_amount_pattern.search(text) if not amount_match else None
        if not amount_match and not word_amount_match:
            return ParsedExpense(description=text.strip() or None, occurred_at=now)

        amount = self._decimal_from_match(amount_match) if amount_match else self._decimal_from_word_match(word_amount_match)
        currency = self._currency_from_match(amount_match) if amount_match else "GBP"
        merchant = self._merchant_from_text(text)
        category = self._category_from_text(text)
        occurred_at = self._occurred_at_from_text(text, now)

        confidence = Decimal("0.650")
        if merchant:
            confidence += Decimal("0.200")
        if category:
            confidence += Decimal("0.100")
        if any(word in text.lower() for word in ("today", "yesterday")):
            confidence += Decimal("0.050")

        confidence = min(confidence, Decimal("0.950"))
        return ParsedExpense(
            amount=amount,
            currency=currency,
            merchant=merchant,
            category=category,
            description=text.strip(),
            occurred_at=occurred_at,
            confidence_score=confidence,
            needs_review=confidence < Decimal("0.800"),
        )

    def _decimal_from_match(self, match: re.Match[str] | None) -> Decimal | None:
        if match is None:
            return None
        raw_amount = match.group("symbol_amount") or match.group("code_amount")
        if raw_amount is None:
            return None
        try:
            return Decimal(raw_amount.replace(",", ".")).quantize(Decimal("0.01"))
        except InvalidOperation:
            return None

    def _decimal_from_word_match(self, match: re.Match[str] | None) -> Decimal | None:
        if match is None:
            return None
        return self.number_words[match.group("word").lower()].quantize(Decimal("0.01"))

    def _currency_from_match(self, match: re.Match[str] | None) -> str:
        if match is None:
            return "GBP"
        if match.group("symbol"):
            symbol = match.group("symbol")
            return self.currency_by_symbol[symbol.upper() if symbol.isalpha() else symbol]
        code = match.group("code").lower()
        if code in {"pound", "pounds", "quid", "gbp"}:
            return "GBP"
        if code in {"dollar", "dollars", "usd"}:
            return "USD"
        return "EUR"

    def _merchant_from_text(self, text: str) -> str | None:
        match = self.merchant_pattern.search(text)
        if match:
            merchant = re.split(r"\b(?:for|on|today|yesterday|about)\b", match.group("merchant"), flags=re.IGNORECASE)[0]
            return merchant.strip(" .-") or None

        amount_match = self.amount_pattern.search(text)
        if amount_match:
            before_amount = text[: amount_match.start()].strip()
            merchant = re.sub(r"^(spent|paid|grabbed|bought)\b", "", before_amount, flags=re.IGNORECASE).strip(" .-")
            if merchant:
                return merchant
            after_amount = text[amount_match.end() :].strip()
            trailing_merchant = re.split(
                r"\b(?:today|yesterday|last night|last week|this week|this month)\b",
                after_amount,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0]
            return trailing_merchant.strip(" .-") or None

        return None

    def _category_from_text(self, text: str) -> str | None:
        lowered = text.lower()
        for category, keywords in self.category_keywords.items():
            if any(keyword in lowered for keyword in keywords):
                return category
        return None

    def _occurred_at_from_text(self, text: str, now: datetime) -> datetime:
        if "yesterday" in text.lower():
            return now - timedelta(days=1)
        return now


class GeminiExpenseParser:
    categories = {
        "Groceries",
        "Transport",
        "Eating Out",
        "Shopping",
        "Bills",
        "Entertainment",
        "Health",
        "Other",
    }

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        fallback_parser: ExpenseParser | None = None,
        client: Any | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model = model or settings.gemini_model
        self.fallback_parser = fallback_parser or RuleBasedExpenseParser()
        self.client = client or self._call_gemini

    def parse(self, text: str, reference_time: datetime | None = None) -> ParsedExpense:
        if not self.api_key.strip():
            logger.info("parser_fallback", extra={"reason": "missing_gemini_api_key"})
            return self.fallback_parser.parse(text, reference_time=reference_time)

        try:
            raw_response = self.client(text, reference_time or datetime.now(UTC))
            data = self._load_json(raw_response)
            return self._parsed_expense_from_gemini(data, text, reference_time)
        except (KeyError, TypeError, ValueError, InvalidOperation, HTTPError, URLError, TimeoutError) as exc:
            logger.info("parser_fallback", extra={"reason": type(exc).__name__})
            return self.fallback_parser.parse(text, reference_time=reference_time)

    def _call_gemini(self, text: str, reference_time: datetime) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        payload = {
            "contents": [{"role": "user", "parts": [{"text": self._prompt(text, reference_time)}]}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
        }
        request = Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
            method="POST",
        )
        with urlopen(request, timeout=10) as response:
            body = json.loads(response.read().decode("utf-8"))
        return body["candidates"][0]["content"]["parts"][0]["text"]

    def _prompt(self, text: str, reference_time: datetime) -> str:
        return (
            "Extract one GBP expense from this WhatsApp message. "
            "Return strict JSON only, with no markdown and no extra text. "
            "Use this exact shape: "
            '{"amount_gbp": 0.00, "merchant_name": "", "category": "", "occurred_at": "", '
            '"confidence_score": 0.0, "needs_review": false}. '
            "Normalize category to one of: Groceries, Transport, Eating Out, Shopping, Bills, "
            "Entertainment, Health, Other. "
            "Use ISO 8601 for occurred_at. If the date is relative, resolve it from "
            f"{reference_time.isoformat()}. "
            f"Message: {text}"
        )

    def _load_json(self, raw_response: Any) -> dict[str, Any]:
        if not isinstance(raw_response, str):
            raise ValueError("Gemini response must be strict JSON text.")
        data = json.loads(raw_response)
        if not isinstance(data, dict):
            raise ValueError("Gemini response must be a JSON object.")
        return data

    def _parsed_expense_from_gemini(
        self,
        data: dict[str, Any],
        raw_text: str,
        reference_time: datetime | None,
    ) -> ParsedExpense:
        amount = Decimal(str(data["amount_gbp"])).quantize(Decimal("0.01"))
        category = self._normalize_category(str(data.get("category") or "Other"))
        occurred_at = self._parse_occurred_at(data.get("occurred_at"), reference_time)
        confidence = Decimal(str(data.get("confidence_score", 0))).quantize(Decimal("0.001"))
        confidence = max(Decimal("0.000"), min(confidence, Decimal("1.000")))

        return ParsedExpense(
            amount=amount,
            currency="GBP",
            merchant=str(data.get("merchant_name") or "").strip() or None,
            category=category,
            description=raw_text.strip() or None,
            occurred_at=occurred_at,
            confidence_score=confidence,
            needs_review=bool(data.get("needs_review", confidence < Decimal("0.800"))),
        )

    def _normalize_category(self, category: str) -> str:
        normalized = category.strip().lower().replace("_", " ")
        for allowed in self.categories:
            if allowed.lower() == normalized:
                return allowed
        aliases = {"food": "Eating Out", "restaurant": "Eating Out", "travel": "Transport"}
        return aliases.get(normalized, "Other")

    def _parse_occurred_at(self, value: Any, reference_time: datetime | None) -> datetime:
        if not value:
            return reference_time or datetime.now(UTC)
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed


def get_expense_parser() -> ExpenseParser:
    return GeminiExpenseParser()
