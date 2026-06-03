# Launch Checklist

Use this checklist for the final production launch of SmartLedger AI on Railway.

## Launch Decision

Status: ready for a first 5-user WhatsApp pilot if the operational checks below are completed.

Do not scale beyond one web replica for launch. The app currently runs Alembic migrations at container startup, which is acceptable for one instance but should move to a release/pre-deploy step before horizontal scaling.

## 1. Railway Deployment Readiness

- [ ] Repository is pushed to GitHub.
- [ ] Railway project is created.
- [ ] Railway app service is created from the GitHub repository.
- [ ] Railway detects and builds the root `Dockerfile`.
- [ ] Railway PostgreSQL service is provisioned.
- [ ] App service has public networking enabled.
- [ ] Railway public URL is available.
- [ ] App service variable `PORT=8000` is set, because the current Docker command binds Uvicorn to port `8000`.
- [ ] App service health check path is `/health`.
- [ ] Only one app replica is running.

## 2. Environment Variables

Set these production variables on the Railway app service:

```env
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB_NAME
ENVIRONMENT=production
TWILIO_AUTH_TOKEN=your_twilio_auth_token
PUBLIC_WEBHOOK_BASE_URL=https://your-app.up.railway.app
MAX_REQUEST_BODY_BYTES=65536
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.0-flash
PORT=8000
```

Checks:

- [ ] `DATABASE_URL` uses `postgresql+psycopg://`.
- [ ] `ENVIRONMENT` is exactly `production`.
- [ ] `TWILIO_AUTH_TOKEN` matches the Twilio account.
- [ ] `PUBLIC_WEBHOOK_BASE_URL` is the exact public origin, with no trailing slash.
- [ ] `GEMINI_API_KEY` is empty unless LLM extraction has been explicitly approved for the pilot.
- [ ] No `.env` file or secret file is committed.

## 3. Database Migrations

Expected migration chain:

- `20260601_0001_initial_schema.py`
- `20260601_0002_unique_chat_message_sid.py`
- `20260602_0003_create_incomes.py`
- `20260602_0004_add_user_processing_disabled.py`

Launch checks:

- [ ] Deploy logs show `alembic upgrade head`.
- [ ] Deploy does not continue if migrations fail.
- [ ] Production database contains `alembic_version`.
- [ ] Production database contains `users`, `transactions`, `incomes`, and `chat_messages`.
- [ ] Managed database backups are enabled.

Failure recovery:

- If migration fails, fix the migration or `DATABASE_URL`, redeploy, and do not point Twilio to the service until `/health` passes.
- If a bad migration reaches production, pause Twilio webhook traffic, restore from backup if needed, and redeploy a fixed revision.

## 4. Health Checks

- [ ] Railway health check path is `/health`.
- [ ] Manual health check succeeds:

```bash
curl https://your-app.up.railway.app/health
```

Expected:

```json
{"status":"ok","service":"smartledger-ai"}
```

Failure recovery:

- If health check fails, inspect Railway logs for migration, database, or port binding errors.
- Confirm `PORT=8000`.
- Confirm Uvicorn log shows `0.0.0.0:8000`.

## 5. Twilio Webhook Readiness

Twilio incoming message webhook:

```text
POST https://your-app.up.railway.app/webhooks/twilio/whatsapp
```

Checks:

- [ ] Twilio WhatsApp sandbox or sender is active.
- [ ] Webhook method is `POST`.
- [ ] Twilio webhook URL matches the deployed Railway public URL.
- [ ] `PUBLIC_WEBHOOK_BASE_URL` matches the same origin.
- [ ] `TWILIO_AUTH_TOKEN` is set.
- [ ] Message signature validation is active in production.
- [ ] `MessageSid` is required.
- [ ] Duplicate `MessageSid` does not create a duplicate transaction.
- [ ] Media messages return: `I can only process text expenses right now. Voice notes and screenshots are coming soon.`

Smoke test messages:

```text
start
Salary GBP 2400
Tesco GBP 32
How much have I spent this month?
Can I afford a GBP 700 holiday?
actually GBP 23
privacy
export my data
```

Failure recovery:

- If Twilio gets HTTP 403, check `TWILIO_AUTH_TOKEN` and `PUBLIC_WEBHOOK_BASE_URL`.
- If Twilio times out, check Railway health and logs.
- If duplicate retries happen, verify logs show duplicate detection and only one transaction is stored.
- If message parsing is wrong, use correction commands and inspect parser fallback/needs-review logs.

## 6. Security Assumptions

Implemented:

- Twilio request signature validation.
- Production blocks unsigned webhook requests when `TWILIO_AUTH_TOKEN` is missing.
- `/dev/message` is not registered outside `local` or `test`.
- Request body size limit.
- TwiML response escaping.
- Duplicate Twilio message protection.
- Masked phone numbers in app logs.
- No full financial message bodies in app log events.

Accepted launch risks:

- No application-level rate limiting yet.
- Docker image installs dev dependencies.
- Docker container runs as root.
- Migrations run at app startup.
- App logs are event-style text, not strict JSON.
- Database content is not encrypted at application level; rely on managed Postgres platform controls.

Do not enable Gemini until users have agreed to LLM extraction of financial messages.

## 7. Privacy Commands

Verify these commands in production:

- [ ] `privacy` explains stored data, Gemini status, and deletion.
- [ ] `export my data` returns profile, income records, expenses, and recent messages.
- [ ] `delete my data` asks for confirmation.
- [ ] Sending `delete my data` a second time removes the user's profile, messages, income, and expenses.
- [ ] `stop` disables future expense, income, and question processing.
- [ ] `help` includes privacy controls.

Failure recovery:

- If a user asks for deletion and the command fails, pause their testing, manually verify records in PostgreSQL, and delete by `user_id` only after confirming the phone number.
- If `stop` fails, manually set `users.processing_disabled=true` for that user.

## 8. Logging And Monitoring

During first launch, watch Railway logs live.

Expected log events:

- `twilio_webhook_received`
- `user_created`
- `user_found`
- `transaction_created`
- `parser_fallback`
- `parser_needs_review`
- `twilio_duplicate_message_detected`

Checks:

- [ ] Logs are visible in Railway.
- [ ] Logs do not show full phone numbers.
- [ ] Logs do not show full financial message bodies.
- [ ] A human watches logs during the first user session.

## 9. First User Launch Sequence

1. Deploy app on Railway.
2. Confirm `/health`.
3. Confirm `/dev/message` returns 404.
4. Confirm database migrations completed.
5. Configure Twilio webhook.
6. Send `start` from the test WhatsApp number.
7. Send one income message.
8. Send one expense message.
9. Ask one spending question.
10. Ask one affordability question.
11. Test correction.
12. Test `privacy`.
13. Test `export my data`.
14. Invite the first pilot user.

## 10. Go/No-Go

Go if:

- [ ] Health check passes.
- [ ] Twilio `start` receives a WhatsApp reply.
- [ ] Expense logging creates one transaction.
- [ ] Duplicate retry does not create a duplicate transaction.
- [ ] Privacy/export/delete/stop commands work.
- [ ] Logs are visible and safe.

No-go if:

- [ ] Migrations fail.
- [ ] Twilio signature validation fails for valid Twilio requests.
- [ ] `/dev/message` is reachable in production.
- [ ] `delete my data` does not remove user records.
- [ ] Health check is unstable.
