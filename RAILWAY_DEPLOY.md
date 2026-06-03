# Railway Deployment

Use Railway for the fastest first-user deployment. Railway will detect the root `Dockerfile` and build the app as a container.

## Prerequisites

- SmartLedger AI code pushed to GitHub.
- Railway account.
- Twilio WhatsApp sender configured.

## 1. Create The Railway Project

1. Open Railway.
2. Create a new project.
3. Add a new service from the GitHub repository.
4. Confirm Railway detects the root `Dockerfile`.

Railway uses a root file named `Dockerfile` by default.

## 2. Add PostgreSQL

1. In the Railway project, click `+ New`.
2. Add a PostgreSQL database.
3. Open the app service variables.
4. Set `DATABASE_URL` using the PostgreSQL service connection string, but ensure the scheme is:

```text
postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB_NAME
```

Do not leave it as plain `postgresql://...` unless the deployed image has a compatible default PostgreSQL driver.

## 3. Configure Service Variables

Set these variables on the app service:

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

Why `PORT=8000`: the current Docker `CMD` starts Uvicorn on port `8000`. Railway recommends apps listen on `0.0.0.0:$PORT`; until the Docker command is changed to consume `$PORT`, explicitly set Railway `PORT` to `8000`.

## 4. Configure Public Networking

1. Open the app service.
2. Go to `Settings`.
3. Find `Networking` > `Public Networking`.
4. Click `Generate Domain`.
5. Copy the generated `https://...up.railway.app` URL.
6. Set `PUBLIC_WEBHOOK_BASE_URL` to that exact origin.

Example:

```env
PUBLIC_WEBHOOK_BASE_URL=https://smartledger-ai-production.up.railway.app
```

## 5. Configure Health Check

Set the Railway health check path to:

```text
/health
```

Railway waits for HTTP 200 from the health check before activating a new deployment.

## 6. Deploy

Deploy from Railway dashboard or CLI:

```bash
railway up
```

Watch deploy logs. Expected startup sequence:

```text
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## 7. Verify The API

Check health:

```bash
curl https://your-app.up.railway.app/health
```

Expected:

```json
{"status":"ok","service":"smartledger-ai"}
```

Confirm `/dev/message` is unavailable:

```bash
curl -i -X POST https://your-app.up.railway.app/dev/message \
  -H "Content-Type: application/json" \
  -d '{"whatsapp_number":"+447123456789","body":"Tesco GBP 32"}'
```

Expected:

```text
HTTP/2 404
```

## 8. Configure Twilio

In Twilio WhatsApp sandbox or WhatsApp sender settings, set:

```text
When a message comes in:
POST https://your-app.up.railway.app/webhooks/twilio/whatsapp
```

Then send WhatsApp:

```text
start
```

Expected response starts:

```text
Hey, I'm SmartLedger.
```

## 9. Smoke Test Messages

Send from WhatsApp:

```text
Salary GBP 2400
Tesco GBP 32
How much have I spent this month?
Can I afford a GBP 700 holiday?
privacy
export my data
```

## Railway-Specific Risks

- Current Docker command does not consume Railway's dynamic `$PORT`; set `PORT=8000` until the Docker command is updated.
- Startup migrations are acceptable for one app replica. Do not scale horizontally until migrations move to a release/pre-deploy step.
- If `DATABASE_URL` is copied from Railway as `postgresql://...`, convert it to `postgresql+psycopg://...`.

## Railway Recommendation

Railway is recommended for the first 5 users because setup is faster, public domains are quick to generate, and Postgres can live in the same project.
