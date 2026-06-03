from dataclasses import dataclass
from html import escape
from logging import LoggerAdapter
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy import select
from sqlalchemy.orm import Session
from twilio.request_validator import RequestValidator

from app.core.config import settings
from app.core.logging import get_logger, mask_phone
from app.db.session import get_db
from app.models import ChatMessage
from app.services.expense_parser import ExpenseParser, get_expense_parser
from app.services.message_handler import get_or_create_user, handle_text_message, normalize_whatsapp_number, store_inbound_message, store_outbound_message

router = APIRouter(prefix="/webhooks/twilio", tags=["twilio"])

MEDIA_UNSUPPORTED_REPLY = "I can only process text expenses right now. Voice notes and screenshots are coming soon."
DUPLICATE_REPLY = "I already processed this WhatsApp message."
logger = get_logger(__name__)


@dataclass(frozen=True)
class TwilioWhatsAppMessage:
    from_number: str
    body: str
    message_sid: str
    num_media: int
    media_url_0: str
    media_content_type_0: str


@router.post("/whatsapp")
async def receive_whatsapp_message(
    request: Request,
    db: Session = Depends(get_db),
    parser: ExpenseParser = Depends(get_expense_parser),
) -> Response:
    _validate_request_size(request)
    raw_body = (await request.body()).decode("utf-8")
    _validate_raw_body_size(raw_body)
    form = _parse_form(raw_body)
    _validate_twilio_signature(request, form)

    message = _twilio_message_from_form(form)
    _validate_required_twilio_fields(message)
    log = LoggerAdapter(logger, {"provider": "twilio", "message_sid": message.message_sid, "phone": mask_phone(message.from_number)})
    log.info("twilio_webhook_received", extra={"num_media": message.num_media})
    user = get_or_create_user(db, normalize_whatsapp_number(message.from_number))

    if _is_duplicate_message(db, message.message_sid):
        log.info("twilio_duplicate_message_detected")
        return _twiml(DUPLICATE_REPLY)

    try:
        store_inbound_message(db, user, message.body, provider="twilio", provider_message_sid=message.message_sid or None)
        db.flush()
    except IntegrityError:
        db.rollback()
        log.info("twilio_duplicate_message_integrity_error")
        return _twiml(DUPLICATE_REPLY)

    if message.num_media > 0:
        reply = MEDIA_UNSUPPORTED_REPLY
        user_deleted = False
    else:
        result = handle_text_message(db, user, message.body, parser)
        reply = result.reply
        user_deleted = result.user_deleted

    if not user_deleted:
        store_outbound_message(db, user, reply, provider="twilio")
    db.commit()

    return _twiml(reply)


def _validate_twilio_signature(request: Request, form: dict[str, str]) -> None:
    auth_token = settings.twilio_auth_token.strip()
    if not auth_token:
        if settings.environment in {"local", "test"}:
            return
        raise HTTPException(status_code=403, detail="Twilio signature validation is not configured.")

    signature = request.headers.get("X-Twilio-Signature", "")
    validator = RequestValidator(auth_token)
    if not validator.validate(_signed_webhook_url(request), form, signature):
        raise HTTPException(status_code=403, detail="Invalid Twilio signature.")


def _signed_webhook_url(request: Request) -> str:
    if not settings.public_webhook_base_url.strip():
        return str(request.url)
    base_url = settings.public_webhook_base_url.rstrip("/")
    url = f"{base_url}{request.url.path}"
    if request.url.query:
        url = f"{url}?{request.url.query}"
    return url


def _validate_request_size(request: Request) -> None:
    content_length = request.headers.get("content-length")
    if not content_length:
        return
    try:
        request_size = int(content_length)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Content-Length header.")
    if request_size > settings.max_request_body_bytes:
        raise HTTPException(status_code=413, detail="Request body too large.")


def _validate_raw_body_size(raw_body: str) -> None:
    if len(raw_body.encode("utf-8")) > settings.max_request_body_bytes:
        raise HTTPException(status_code=413, detail="Request body too large.")


def _parse_form(raw_body: str) -> dict[str, str]:
    parsed = parse_qs(raw_body, keep_blank_values=True)
    return {key: values[0].strip() if values else "" for key, values in parsed.items()}


def _twilio_message_from_form(form: dict[str, str]) -> TwilioWhatsAppMessage:
    return TwilioWhatsAppMessage(
        from_number=form.get("From", ""),
        body=form.get("Body", ""),
        message_sid=form.get("MessageSid", ""),
        num_media=_parse_int(form.get("NumMedia", "0")),
        media_url_0=form.get("MediaUrl0", ""),
        media_content_type_0=form.get("MediaContentType0", ""),
    )


def _validate_required_twilio_fields(message: TwilioWhatsAppMessage) -> None:
    if not message.from_number.strip():
        raise HTTPException(status_code=400, detail="Missing required Twilio field: From")
    if not message.message_sid.strip():
        raise HTTPException(status_code=400, detail="Missing required Twilio field: MessageSid")
    if message.num_media == 0 and not message.body.strip():
        raise HTTPException(status_code=400, detail="Missing required Twilio field: Body")


def _parse_int(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        return 0


def _is_duplicate_message(db: Session, message_sid: str) -> bool:
    if not message_sid:
        return False
    existing = db.scalar(
        select(ChatMessage).where(
            ChatMessage.provider == "twilio",
            ChatMessage.direction == "inbound",
            ChatMessage.provider_message_sid == message_sid,
        )
    )
    return existing is not None


def _twiml(message: str) -> Response:
    xml = f'<?xml version="1.0" encoding="UTF-8"?><Response><Message>{escape(message)}</Message></Response>'
    return Response(content=xml, media_type="application/xml")
