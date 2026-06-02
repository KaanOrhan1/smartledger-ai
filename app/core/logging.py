import logging


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def mask_phone(phone_number: str) -> str:
    value = phone_number.removeprefix("whatsapp:").strip()
    if len(value) <= 4:
        return "****"
    return f"***{value[-4:]}"
