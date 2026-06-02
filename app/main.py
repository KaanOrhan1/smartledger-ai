from fastapi import FastAPI

from app.api.dev import router as dev_router
from app.api.twilio import router as twilio_router
from app.core.config import settings


def create_app() -> FastAPI:
    app = FastAPI(title="SmartLedger AI", version="0.1.0")
    if settings.environment in {"local", "test"}:
        app.include_router(dev_router)
    app.include_router(twilio_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "smartledger-ai"}

    return app


app = create_app()
