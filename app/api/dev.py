from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.expense_parser import ExpenseParser, get_expense_parser
from app.services.message_handler import process_text_message

router = APIRouter(prefix="/dev", tags=["dev"])


class DevMessageRequest(BaseModel):
    whatsapp_number: str
    body: str = Field(..., max_length=2000)


class DevMessageResponse(BaseModel):
    reply: str


@router.post("/message", response_model=DevMessageResponse)
def dev_message(
    payload: DevMessageRequest,
    db: Session = Depends(get_db),
    parser: ExpenseParser = Depends(get_expense_parser),
) -> DevMessageResponse:
    reply = process_text_message(
        db,
        whatsapp_number=payload.whatsapp_number,
        body=payload.body,
        parser=parser,
        provider="dev",
    )
    db.commit()
    return DevMessageResponse(reply=reply)
