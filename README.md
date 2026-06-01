# SmartLedger AI

SmartLedger AI is a focused backend MVP for logging expenses from WhatsApp messages via Twilio. It receives WhatsApp webhook messages, extracts expense details through an LLM-ready parser interface, stores users/messages/transactions in PostgreSQL, and returns Twilio-compatible responses.

No mobile app, dashboard, frontend, voice, image, vector search, payments, income, budget, or email forwarding is included.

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
```

Set `GEMINI_API_KEY` to enable Gemini extraction. If it is missing, empty, fails, or returns invalid JSON, SmartLedger AI falls back to the local rule-based parser.

Set `TWILIO_AUTH_TOKEN` in production. Incoming Twilio webhook requests are validated with Twilio's official request signature validator. In `ENVIRONMENT=local` or `ENVIRONMENT=test`, unsigned requests are allowed when the token is empty.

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

Only text expenses are processed in this MVP. Media messages receive a polite TwiML response and are not converted into transactions. `MessageSid` is used for idempotency so duplicate Twilio retries do not create duplicate transactions.

## Onboarding And Help

Users can send:

- `hi`
- `hello`
- `start`
- `help`
- `examples`

The bot returns short guidance on logging expenses, asking spending questions, and correcting mistakes. These commands create the user if needed, store inbound/outbound `chat_messages`, and never create transactions.

## Message Handling

Incoming text uses one shared backend flow for Twilio and `/dev/message`:

1. help/onboarding commands
2. transaction corrections
3. Spending Copilot questions
4. expense parsing and logging

Every normal inbound message and outbound reply is stored in `chat_messages`.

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
- last 10 expenses

Example responses:

```text
You spent £124.00 on Uber this month across 8 transactions.
Your biggest category this month is Eating Out (£218.00).
Last expenses:
21 Jun: Uber £20.00
20 Jun: Tesco £32.00
```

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
- `chat_messages`

Money is stored as `NUMERIC(12, 2)`. Parser confidence is stored as `NUMERIC(4, 3)`.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

The tests cover rule-based parsing, Gemini fallback, Twilio webhooks, Spending Copilot, transaction corrections, onboarding/help commands, and local dev endpoints.
