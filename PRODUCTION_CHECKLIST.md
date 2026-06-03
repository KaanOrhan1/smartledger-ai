# Production Checklist

Use this checklist before onboarding real users.

## Code And Tests

- [ ] Full pytest suite passes locally.
- [ ] Working tree contains only intended changes.
- [ ] `.env` is not committed.
- [ ] `.env.example` is tracked and up to date.
- [ ] Latest Alembic migration is present in `alembic/versions`.

## Environment Variables

- [ ] `DATABASE_URL` is set.
- [ ] `DATABASE_URL` uses `postgresql+psycopg://`.
- [ ] `ENVIRONMENT=production`.
- [ ] `TWILIO_AUTH_TOKEN` is set.
- [ ] `PUBLIC_WEBHOOK_BASE_URL` is set to the exact public origin.
- [ ] `MAX_REQUEST_BODY_BYTES=65536` or another intentional limit.
- [ ] `GEMINI_API_KEY` is intentionally set or intentionally empty.
- [ ] `GEMINI_MODEL=gemini-2.0-flash`.

## Docker And Runtime

- [ ] Docker image builds successfully.
- [ ] Container starts successfully.
- [ ] Container logs show `alembic upgrade head`.
- [ ] Uvicorn binds to `0.0.0.0`.
- [ ] Platform routes public traffic to port `8000`, or the start command has been adjusted.
- [ ] Only one web replica is running during MVP launch.

## Database

- [ ] Managed PostgreSQL is provisioned.
- [ ] Production database credentials are not shared in chat or docs.
- [ ] `alembic upgrade head` succeeds.
- [ ] Tables exist: `users`, `transactions`, `incomes`, `chat_messages`, `alembic_version`.
- [ ] Backups are enabled on the managed database.
- [ ] Manual restore process is understood before inviting more than pilot users.

## Health Checks

- [ ] Platform health check path is `/health`.
- [ ] `GET /health` returns HTTP 200.
- [ ] Health check response is:

```json
{"status":"ok","service":"smartledger-ai"}
```

## Twilio

- [ ] Twilio WhatsApp sender or sandbox is active.
- [ ] Incoming message webhook is:

```text
POST https://your-public-url/webhooks/twilio/whatsapp
```

- [ ] `TWILIO_AUTH_TOKEN` matches the Twilio account.
- [ ] `PUBLIC_WEBHOOK_BASE_URL` matches the webhook origin.
- [ ] Test message `start` returns onboarding.
- [ ] Test expense `Tesco GBP 32` creates one transaction.
- [ ] Duplicate Twilio retry does not create a duplicate transaction.
- [ ] Media message returns polite rejection.
- [ ] Invalid signature returns HTTP 403.

## Privacy And User Controls

- [ ] `privacy` explains stored data and Gemini status.
- [ ] `export my data` returns profile, income, expenses, and recent messages.
- [ ] `delete my data` requires confirmation.
- [ ] Confirmed deletion removes profile, messages, income, and expenses.
- [ ] `stop` disables future expense/income/question processing.
- [ ] `help` lists privacy controls.

## Logging And Monitoring

- [ ] Platform logs are visible.
- [ ] Logs show webhook received events.
- [ ] Logs show parser fallback/needs-review events.
- [ ] Logs show duplicate message detection.
- [ ] Logs mask phone numbers.
- [ ] Logs do not include full financial message bodies from app logger.
- [ ] A human checks logs during the first live user session.

## Security

- [ ] `/dev/message` returns 404 in production.
- [ ] Twilio signature validation is active.
- [ ] Request body size protection is active.
- [ ] Database is not publicly exposed unless required.
- [ ] Database external access is restricted where the platform supports it.
- [ ] Gemini is disabled unless users have consented to LLM extraction.
- [ ] Production secrets are stored only in platform secret/environment management.

## Launch Smoke Test

After deployment, send these WhatsApp messages:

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

Expected outcome:

- Onboarding works.
- Income is stored separately from expenses.
- Expense is logged.
- Spending query returns deterministic SQL answer.
- Affordability answer uses logged income and spending history.
- Correction updates latest transaction.
- Privacy/export commands work.

## Current Non-Blocking Risks

- Docker image installs dev dependencies.
- Docker container runs as root.
- Uvicorn port is fixed at `8000`.
- Migrations run at app startup.
- No application rate limiting.
- No JSON log formatter.
- No automated backup restore test.

These do not block the first 5-user pilot, but they should be addressed before broader rollout.
