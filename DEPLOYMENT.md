# SmartLedger AI Deployment Guide

This guide covers production deployment readiness for SmartLedger AI on Railway or Render.

## Current Readiness Summary

SmartLedger AI is deployable as a Docker-based FastAPI service with managed PostgreSQL. The application has:

- `GET /health` for platform health checks.
- Docker startup through `docker-entrypoint.sh`.
- Alembic migrations run at container startup.
- Twilio WhatsApp webhook at `POST /webhooks/twilio/whatsapp`.
- Twilio signature validation with `TWILIO_AUTH_TOKEN`.
- Proxy-safe webhook signature support with `PUBLIC_WEBHOOK_BASE_URL`.
- Production-safe `/dev/message` behavior: the dev route is not registered outside `ENVIRONMENT=local` or `ENVIRONMENT=test`.

## Required Environment Variables

Set these on the production web service:

```env
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB_NAME
ENVIRONMENT=production
TWILIO_AUTH_TOKEN=your_twilio_auth_token
PUBLIC_WEBHOOK_BASE_URL=https://your-public-service-url
MAX_REQUEST_BODY_BYTES=65536
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.0-flash
```

Notes:

- `DATABASE_URL` must use `postgresql+psycopg://`, not plain `postgresql://`, because the project installs `psycopg`, not `psycopg2`.
- `GEMINI_API_KEY` is optional. Leave it empty to use the local rule-based parser only.
- `PUBLIC_WEBHOOK_BASE_URL` must exactly match the public origin Twilio calls, without a trailing slash.

## Docker Deployment

The current Docker image:

- Uses `python:3.12-slim`.
- Installs the project from `pyproject.toml`.
- Runs `alembic upgrade head` before starting Uvicorn.
- Starts Uvicorn on `0.0.0.0:8000`.

Build locally:

```bash
docker build -t smartledger-ai .
```

Run locally with an env file:

```bash
docker run --env-file .env -p 8000:8000 smartledger-ai
```

Check health:

```bash
curl http://localhost:8000/health
```

Expected response:

```json
{"status":"ok","service":"smartledger-ai"}
```

## Alembic Migration Flow

Startup flow:

1. Container starts.
2. `docker-entrypoint.sh` runs `alembic upgrade head`.
3. If migrations succeed, Uvicorn starts.

This is acceptable for a single web instance MVP. Before horizontal scaling, move migrations into a platform release/pre-deploy step so multiple containers do not run migrations at the same time.

Current migrations:

- `20260601_0001_initial_schema.py`
- `20260601_0002_unique_chat_message_sid.py`
- `20260602_0003_create_incomes.py`
- `20260602_0004_add_user_processing_disabled.py`

## Twilio Webhook

Production webhook URL:

```text
POST https://your-public-service-url/webhooks/twilio/whatsapp
```

Twilio must send these form fields:

- `From`
- `Body`
- `MessageSid`
- `NumMedia`
- `MediaUrl0`
- `MediaContentType0`

`MessageSid` is required and used for idempotency.

Media messages are rejected politely because this MVP only processes text.

## Health Checks

Use:

```text
/health
```

The endpoint returns HTTP 200 with:

```json
{
  "status": "ok",
  "service": "smartledger-ai"
}
```

## Logging

The app emits structured event-style log messages for:

- Webhook received.
- Duplicate Twilio message detected.
- User created/found.
- Transaction created.
- Parser fallback.
- Parser needs review.

Phone numbers are masked in logs. Full financial message bodies are not logged by the application logger.

## Security Review

Production protections currently present:

- Twilio request signature validation.
- Missing `TWILIO_AUTH_TOKEN` blocks production webhook requests.
- `MessageSid` required.
- Duplicate `MessageSid` handled idempotently.
- Request body size limit through `MAX_REQUEST_BODY_BYTES`.
- XML output escaped for TwiML.
- `/dev/message` route not registered in production.
- Privacy/export/delete/stop user controls.

Remaining hardening work:

- Add application rate limiting.
- Run the Docker container as a non-root user.
- Stop installing dev dependencies in the production image.
- Move migrations out of container startup before scaling beyond one instance.
- Add structured JSON logging if the platform log pipeline expects JSON.
- Add backup/restore drills for the production database.

## Deployment Blockers

No code-level blocker prevents a single-instance MVP deployment.

Operational blockers to avoid:

- Do not paste a raw platform `postgresql://...` database URL unless it works with the installed driver. Prefer `postgresql+psycopg://...`.
- Do not set `ENVIRONMENT=local` in production.
- Do not leave `TWILIO_AUTH_TOKEN` empty in production.
- Ensure the platform routes traffic to port `8000`, or override the start command to bind to the platform `PORT`.

## References

- Railway Dockerfile deployment: https://docs.railway.com/deploy/dockerfiles
- Railway public networking and `PORT`: https://docs.railway.com/public-networking
- Railway health checks: https://docs.railway.com/reference/healthchecks
- Railway PostgreSQL: https://docs.railway.com/databases/postgresql/
- Render Docker deployment: https://render.com/docs/docker
- Render web services and port binding: https://render.com/docs/web-services/
- Render Postgres connections: https://render.com/docs/databases
- Render health checks: https://render.com/docs/health-checks
