# Render Deployment

Use Render if you prefer a traditional web service plus managed Postgres setup. The project can deploy from the existing Dockerfile.

## Prerequisites

- SmartLedger AI code pushed to GitHub.
- Render account.
- Twilio WhatsApp sender configured.

## 1. Create Render Postgres

1. In Render, click `New`.
2. Select `Postgres`.
3. Choose region, plan, and database name.
4. Create the database.
5. Copy the internal database URL if the web service is in the same region.

Render exposes URLs in this shape:

```text
postgresql://USER:PASSWORD@HOST:PORT/DB_NAME
```

Set the app's `DATABASE_URL` with the `psycopg` SQLAlchemy driver:

```text
postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB_NAME
```

## 2. Create The Web Service

1. In Render, click `New`.
2. Select `Web Service`.
3. Connect the GitHub repository.
4. Set language/runtime to `Docker`.
5. Confirm Dockerfile path:

```text
Dockerfile
```

6. Choose an instance type.

## 3. Configure Environment Variables

Set:

```env
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB_NAME
ENVIRONMENT=production
TWILIO_AUTH_TOKEN=your_twilio_auth_token
PUBLIC_WEBHOOK_BASE_URL=https://your-service.onrender.com
MAX_REQUEST_BODY_BYTES=65536
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.0-flash
PORT=8000
```

Why `PORT=8000`: Render's default web service port is `10000`, but the current Docker command starts Uvicorn on port `8000`. Render can often detect a bound port, but setting `PORT=8000` makes health checks and service routing explicit.

## 4. Configure Health Check

Set Render health check path:

```text
/health
```

Expected response:

```json
{"status":"ok","service":"smartledger-ai"}
```

## 5. Deploy

Click `Create Web Service`.

Expected startup sequence in logs:

```text
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## 6. Verify The API

Check health:

```bash
curl https://your-service.onrender.com/health
```

Confirm `/dev/message` is unavailable:

```bash
curl -i -X POST https://your-service.onrender.com/dev/message \
  -H "Content-Type: application/json" \
  -d '{"whatsapp_number":"+447123456789","body":"Tesco GBP 32"}'
```

Expected:

```text
HTTP/2 404
```

## 7. Configure Twilio

In Twilio WhatsApp sandbox or WhatsApp sender settings, set:

```text
When a message comes in:
POST https://your-service.onrender.com/webhooks/twilio/whatsapp
```

Make sure `PUBLIC_WEBHOOK_BASE_URL` exactly matches:

```text
https://your-service.onrender.com
```

## 8. Smoke Test Messages

Send from WhatsApp:

```text
start
Salary GBP 2400
Tesco GBP 32
How much have I spent this month?
Can I afford a GBP 700 holiday?
privacy
export my data
```

## Render-Specific Risks

- Current Docker command binds port `8000`, while Render's default expected port is `10000`; set `PORT=8000` or update the Docker command in a later hardening pass.
- Free instances can sleep, which is a poor fit for WhatsApp webhook responsiveness.
- Startup migrations are acceptable for one app replica. Do not scale horizontally until migrations move to a pre-deploy command.
- Prefer Render's internal Postgres URL for app-to-database traffic when both services are in the same region.

## Render Recommendation

Render is a solid choice once you want more conventional production controls. For the first 5 users, Railway is slightly faster to stand up.
