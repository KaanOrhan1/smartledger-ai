from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.services.expense_parser import ExpenseParser, get_expense_parser
from app.services.message_handler import process_text_message

router = APIRouter(prefix="/dev", tags=["dev"])


class DevMessageRequest(BaseModel):
    whatsapp_number: str
    body: str


class DevMessageResponse(BaseModel):
    reply: str


@router.post("/message", response_model=DevMessageResponse)
def dev_message(
    payload: DevMessageRequest,
    db: Session = Depends(get_db),
    parser: ExpenseParser = Depends(get_expense_parser),
) -> DevMessageResponse:
    if not _dev_endpoints_enabled():
        raise HTTPException(status_code=404, detail="Not found")

    reply = process_text_message(
        db,
        whatsapp_number=payload.whatsapp_number,
        body=payload.body,
        parser=parser,
        provider="dev",
    )
    db.commit()
    return DevMessageResponse(reply=reply)


def _dev_endpoints_enabled() -> bool:
    return settings.environment in {"local", "test"} or settings.app_env in {"local", "test"}
