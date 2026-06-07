# SmartLedger AI

SmartLedger AI is a WhatsApp-based personal finance assistant that allows users to log expenses and income through natural language messages and receive instant spending insights.

Built as a production-ready backend MVP, the system integrates WhatsApp (Twilio), FastAPI, PostgreSQL, Docker, and Gemini AI to provide automated expense tracking, spending analytics, transaction corrections, and privacy controls.

### Key Features

* Log expenses and income through WhatsApp messages
* AI-powered expense extraction with Gemini and rule-based fallback
* Spending Copilot with SQL-based financial insights
* Transaction correction and undo functionality
* Privacy controls, data export, and account deletion
* Automated test suite with end-to-end validation
* Production deployment on Railway with PostgreSQL

### Tech Stack

FastAPI • PostgreSQL • SQLAlchemy • Docker • Twilio WhatsApp API • Gemini API • Alembic • Pytest • Railway

SmartLedger AI is a focused backend MVP for logging expenses from WhatsApp messages via Twilio. It receives WhatsApp webhook messages, extracts expense details through an LLM-ready parser interface, stores users/messages/transactions in PostgreSQL, and returns Twilio-compatible responses.

No mobile app, dashboard, frontend, voice, image, vector search, payments, budget, or email forwarding is included.

Health endpoint:

https://smartledger-ai-production-8737.up.railway.app/health

## 🚀 Live Deployment

SmartLedger AI is deployed on Railway and accessible through a Twilio WhatsApp Sandbox integration.

### Production Stack

* FastAPI backend
* PostgreSQL database
* Railway deployment
* Twilio WhatsApp Sandbox integration
* Alembic database migrations
* Gemini-powered expense extraction with rule-based fallback

### Verified Features

* WhatsApp expense logging
* Income tracking
* Spending Copilot queries
* Privacy controls
* Data export
* Data deletion
* Transaction corrections

### Live Demo

Example WhatsApp messages:

```text
Coffee GBP 4
Tesco GBP 32
Salary GBP 2400
How much did I spend this month?
What was my biggest category?
privacy
export my data
```

### Infrastructure Verification

The production deployment has been verified end-to-end:

* WhatsApp → Twilio Sandbox
* Twilio → Railway Webhook
* Railway → FastAPI
* FastAPI → PostgreSQL
* PostgreSQL → User Response
  
Current deployment uses Twilio WhatsApp Sandbox for testing and demonstration purposes.

Webhook requests successfully return HTTP 200 responses and persist user data in PostgreSQL.


## Stack

- Python
- FastAPI
- PostgreSQL
- SQLAlchemy
- Alembic
- Pydantic
- Docker Compose
- pytest

## Setup

```bash
cp .env.example .env
docker compose up --build
```

The API container runs `alembic upgrade head` on startup via `docker-entrypoint.sh`. You can also run migrations manually:

```bash
docker compose exec api alembic upgrade head
```

The API is available at:

```text
http://localhost:8000
```

## Health Check

```bash
curl http://localhost:8000/health
```

Response:

```json
{
  "status": "ok",
  "service": "smartledger-ai"
}
```

## Local Manual Testing

`POST /dev/message` lets you test the same core message handling logic without Twilio. It is enabled only when `ENVIRONMENT` is `local` or `test`.

Log an expense:

```bash
curl -X POST http://localhost:8000/dev/message \
  -H "Content-Type: application/json" \
  -d '{"whatsapp_number":"+447123456789","body":"Tesco GBP 32"}'
```

Example response:

```json
{
  "reply": "Logged £32.00 at Tesco under Groceries."
}
```

Ask a spending question:

```bash
curl -X POST http://localhost:8000/dev/message \
  -H "Content-Type: application/json" \
  -d '{"whatsapp_number":"+447123456789","body":"How much have I spent this month?"}'
```

Correct the latest transaction:

```bash
curl -X POST http://localhost:8000/dev/message \
  -H "Content-Type: application/json" \
  -d '{"whatsapp_number":"+447123456789","body":"actually GBP 23"}'
```

## Environment

```env
DATABASE_URL=postgresql+psycopg://smartledger:smartledger@postgres:5432/smartledger
ENVIRONMENT=local
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.0-flash
TWILIO_AUTH_TOKEN=
PUBLIC_WEBHOOK_BASE_URL=
MAX_REQUEST_BODY_BYTES=65536
```

Set `GEMINI_API_KEY` to enable Gemini extraction. If it is missing, empty, fails, or returns invalid JSON, SmartLedger AI falls back to the local rule-based parser.

Set `TWILIO_AUTH_TOKEN` in production. Incoming Twilio webhook requests are validated with Twilio's official request signature validator. In `ENVIRONMENT=local` or `ENVIRONMENT=test`, unsigned requests are allowed when the token is empty.

Set `PUBLIC_WEBHOOK_BASE_URL` in proxied production deployments when the public URL Twilio calls differs from the internal FastAPI URL, for example `https://hooks.example.com`.

Requests larger than `MAX_REQUEST_BODY_BYTES` are rejected before processing.

## Twilio WhatsApp Webhook

Configure Twilio to call:

```text
POST http://<your-public-url>/webhooks/twilio/whatsapp
```

For local Twilio testing, expose the API with a tunnel such as ngrok:

```bash
ngrok http 8000
```

The webhook reads:

- `From`
- `Body`
- `MessageSid`
- `NumMedia`
- `MediaUrl0`
- `MediaContentType0`

Only text expenses are processed in this MVP. Media messages receive a polite TwiML response and are not converted into transactions. `MessageSid` is required and used for idempotency so duplicate Twilio retries do not create duplicate transactions.

## Onboarding And Help

Users can send:

- `hi`
- `hello`
- `start`
- `help`
- `examples`

The bot returns short guidance on logging expenses, asking spending questions, correcting mistakes, and privacy controls. These commands create the user if needed, store inbound/outbound `chat_messages`, and never create transactions.

## Privacy And User Controls

Users can send:

- `privacy`
- `export my data`
- `delete my data`
- `stop`

`privacy` explains what SmartLedger stores, whether Gemini extraction is enabled, and how to delete data. `export my data` returns a concise structured summary of the user's profile, income records, expenses, and recent messages.

`delete my data` requires confirmation. The user must send `delete my data` twice; on confirmation, their profile, messages, income, and expenses are deleted.

`stop` disables future expense, income, and spending-question processing for that user while still allowing help, privacy, export, and deletion commands.

## Message Handling

Incoming text uses one shared backend flow for Twilio and `/dev/message`:

1. privacy/user-control commands
2. help/onboarding commands
3. stopped-user guard
4. transaction corrections
5. income logging
6. Spending Copilot questions
7. expense parsing and logging

Every normal inbound message and outbound reply is stored in `chat_messages`. Confirmed data deletion removes the user's stored messages along with the rest of their data.

## Expense Parsing

`app.services.expense_parser.ExpenseParser` is a protocol with a single `parse(text, reference_time)` method.

The default parser is `GeminiExpenseParser`, which requests strict JSON from Gemini and normalizes it into `ParsedExpense`. `RuleBasedExpenseParser` remains local and dependency-free for fallback behavior.

Categories are normalized to:

- Groceries
- Transport
- Eating Out
- Shopping
- Bills
- Entertainment
- Health
- Other

## Spending Copilot

Spending questions are answered with deterministic SQL against PostgreSQL. They do not use Gemini and do not use vector search.

Supported questions:

- total spend this month
- total spend this week
- spend by merchant
- spend by category
- biggest category this month
- top 5 merchants this month
- this month vs last month comparison
- where money went this month
- last 10 expenses
- affordability questions

Example responses:

```text
You spent £124.00 on Uber this month across 8 transactions.
Your biggest category this month is Eating Out (£218.00).
Based on your logged income (£2400.00/month) and average spending (£2100.00/month), a £700.00 holiday may be tight, but would reduce your monthly buffer significantly.
Last expenses:
21 Jun: Uber £20.00
20 Jun: Tesco £32.00
```

## Income Logging

Income is stored separately from expenses. Supported messages include:

- `Salary GBP 2400`
- `Income GBP 500`
- `Freelance GBP 300`
- `Bonus GBP 1000`

## Transaction Corrections

Users can correct their latest transaction from the last 10 minutes.

Supported correction messages include:

- `no it was GBP 23`
- `change it to GBP 23`
- `actually GBP 23`
- `wrong category, it was Eating Out`
- `merchant was Sainsbury's`
- `delete that`
- `undo last`

Example replies:

```text
Updated your last transaction to £23.00.
Changed the category to Eating Out.
Deleted your last transaction.
I couldn't find a recent transaction to correct.
```

Correction messages are detected before normal expense parsing, so they do not create new transactions.

## Database

The schema uses UUID primary keys and separates `occurred_at` from `created_at`.

Tables:

- `users`
- `transactions`
- `incomes`
- `chat_messages`

Money is stored as `NUMERIC(12, 2)`. Parser confidence is stored as `NUMERIC(4, 3)`.

## Tests

```bash
pip install -e ".[dev]"
pytest
```
## Status

✅ Production deployment verified  
✅ PostgreSQL connected  
✅ Railway deployment active  
✅ Twilio WhatsApp Sandbox connected  
✅ End-to-end message processing working

The tests cover rule-based parsing, Gemini fallback, Twilio webhooks, Spending Copilot, transaction corrections, onboarding/help commands, privacy/user-control commands, and local dev endpoints.
