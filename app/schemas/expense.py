from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class ParsedExpense(BaseModel):
    amount: Decimal | None = Field(default=None, decimal_places=2)
    currency: str = "GBP"
    merchant: str | None = None
    category: str | None = None
    description: str | None = None
    occurred_at: datetime | None = None
    confidence_score: Decimal = Field(default=Decimal("0.000"), ge=0, le=1)
    needs_review: bool = True
