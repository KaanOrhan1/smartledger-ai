# Manual Test Plan

Run the app locally first:

```bash
cp .env.example .env
docker compose up --build
```

## Dev Endpoint Smoke Test

Start/help:

```bash
curl -X POST http://localhost:8000/dev/message \
  -H "Content-Type: application/json" \
  -d '{"whatsapp_number":"+447123456789","body":"start"}'
```

Log income:

```bash
curl -X POST http://localhost:8000/dev/message \
  -H "Content-Type: application/json" \
  -d '{"whatsapp_number":"+447123456789","body":"Salary GBP 2400"}'
```

Log expense:

```bash
curl -X POST http://localhost:8000/dev/message \
  -H "Content-Type: application/json" \
  -d '{"whatsapp_number":"+447123456789","body":"Tesco GBP 32"}'
```

Ask a spending query:

```bash
curl -X POST http://localhost:8000/dev/message \
  -H "Content-Type: application/json" \
  -d '{"whatsapp_number":"+447123456789","body":"How much have I spent this month?"}'
```

Ask an affordability question:

```bash
curl -X POST http://localhost:8000/dev/message \
  -H "Content-Type: application/json" \
  -d '{"whatsapp_number":"+447123456789","body":"Can I afford a GBP 700 holiday?"}'
```

Correct the latest transaction:

```bash
curl -X POST http://localhost:8000/dev/message \
  -H "Content-Type: application/json" \
  -d '{"whatsapp_number":"+447123456789","body":"actually GBP 23"}'
```

## Twilio Webhook Local Checks

These unsigned examples work only when `ENVIRONMENT=local` and `TWILIO_AUTH_TOKEN` is empty.

Duplicate webhook retry:

```bash
curl -X POST http://localhost:8000/webhooks/twilio/whatsapp \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "From=whatsapp:%2B447123456789" \
  -d "Body=Tesco%20GBP%2032" \
  -d "MessageSid=SM_MANUAL_DUPLICATE" \
  -d "NumMedia=0"

curl -X POST http://localhost:8000/webhooks/twilio/whatsapp \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "From=whatsapp:%2B447123456789" \
  -d "Body=Tesco%20GBP%2032" \
  -d "MessageSid=SM_MANUAL_DUPLICATE" \
  -d "NumMedia=0"
```

Media rejection:

```bash
curl -X POST http://localhost:8000/webhooks/twilio/whatsapp \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "From=whatsapp:%2B447123456789" \
  -d "Body=" \
  -d "MessageSid=SM_MANUAL_MEDIA" \
  -d "NumMedia=1" \
  -d "MediaUrl0=https://api.twilio.com/media/example" \
  -d "MediaContentType0=image/jpeg"
```
