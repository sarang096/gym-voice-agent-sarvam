# Gym retention agent: backend

One backend, two channels: phone calls (Bolna) and WhatsApp. Every outbound
contact goes through `app/policy.py`, and there is no way to force one past it.

## Run it on your laptop

    pip install -r requirements-dev.txt
    cp .env.example .env          # then fill ADMIN_KEY, TOOL_SECRET, BOLNA_WEBHOOK_SECRET
    alembic upgrade head          # creates or updates the tables
    python -m app.seed            # sample data, with made-up phone numbers
    uvicorn app.main:app --port 8000

Open http://localhost:8000/dashboard and sign in with `ADMIN_KEY` from `.env`. The API is at
http://localhost:8000/docs. `DRY_RUN=true` logs instead of sending. Before turning it off, start with an
empty database and add only people who agreed to be contacted.

Or run the production setup locally with Docker: `docker compose up --build`

Tests: `python -m pytest -q`

## The rules

| Rule | Default | Setting |
|---|---|---|
| Hours (India time) | 10:00 to 19:00 | `CALL_START_HOUR`, `CALL_END_HOUR` |
| Days | Monday to Saturday | `ALLOWED_WEEKDAYS` |
| Only near the renewal date | 7 days before to 7 days after | `DAYS_BEFORE_EXPIRY`, `DAYS_AFTER_EXPIRY` |
| Gap between contacts, all channels together | 48 hours | `MIN_GAP_HOURS` |
| Contacts per renewal, all channels together | 3 | `MAX_ATTEMPTS` |
| Calls the member asked for | 2 per renewal | `MAX_CALLBACKS` |
| Calls at once | 3 | `MAX_CONCURRENT_CALLS` |
| Consent | needed per channel | on each member |
| Transcripts and messages wiped after | 90 days | `RETENTION_DAYS` |
| Stop everything | | `OUTBOUND_ENABLED=false`, then restart |

A call the member asked for skips the renewal window, the 48-hour gap and the consent flag.
It still respects opt-outs, holds and hours.

Opting out blocks all channels, is stored by phone number, and is undone only when the member sends START.
It triggers from a STOP or "don't call me" message, from the agent during a call, or from the call transcript.
Something like "don't call me now, call tomorrow" in a message pauses the member until you release the hold.

## Connect Bolna

1. Create an agent and paste in `agent/prompt.md`. The agent speaks English, so set Transcription to Deepgram
   (Bolna's default English speech-to-text) and keep Bolna's default voice. Leave the optional Hand-in section empty.
2. Add the three functions in `agent/functions.json`, with your backend's URL and `TOOL_SECRET`.
3. Set the webhook to `https://YOUR-BACKEND/webhooks/bolna` with a custom header
   `X-Webhook-Secret: <BOLNA_WEBHOOK_SECRET>`.
4. Fill the `BOLNA_` values in `.env`. Leave Bolna's own auto-retry off, because it would skip these rules.

Your backend needs a public HTTPS URL. While developing, use a tunnel such as ngrok.

## Connect WhatsApp (Meta Cloud API)

1. Create a Meta app with WhatsApp and fill the `WHATSAPP_` values. Copy the API version from Meta's dashboard.
2. Set the webhook to `https://YOUR-BACKEND/webhooks/whatsapp` and subscribe to `messages`.
3. Get a template named `renewal_reminder` approved, with three body variables: name, plan, renewal date. Example:
   "Hi {{1}}, your {{2}} plan has its renewal date on {{3}}. Reply OFFERS for options, CALL ME for a call, or STOP to opt out."

## Deploy

Three things run from the same image:

| What | Command |
|---|---|
| Migrations, once per deploy | `alembic upgrade head` |
| API | `uvicorn app.main:app --host 0.0.0.0 --port 8000` |
| Worker, always on | `python -m app.worker` |

Set `ENVIRONMENT=production` and `RUN_WORKER_IN_API=false`. The app refuses to start while secrets are weak or
missing. `/docs` is switched off in production.

**Supabase:** use the Session pooler connection string as `DATABASE_URL=postgresql+psycopg://...`. The migration
turns on Row Level Security, so member data is not readable through Supabase's public API.

**Monitoring:** point an uptime monitor at `/health/ready`. It fails if the database or the worker is down.

**Keys:** `ADMIN_KEY` gives full access. Keep it on a server and never put it in browser code.

## Before calling real members

- [ ] Live test calls to your own phone, including saying "call mat karo" halfway
- [ ] Automated-call declaration to your telecom provider, and the right number series, confirmed in writing
- [ ] Proof of each member's consent
- [ ] Backups on, and one restore tested
- [ ] Alerts on `/health/ready`
- [ ] A first campaign of about 10 people, with every transcript read

## How it recovers

- **Webhook lost:** after 15 minutes the worker asks Bolna for the result itself.
- **Rate limit, bad key or empty balance:** sending on that channel stops and is retried after 10 minutes. No attempt is used up.
- **Timeout while sending:** it may have gone out, so it counts and is not retried.
- **Worker restarts:** the queue is in the database, so it continues where it stopped.

## Payments

A "yes" on a call does not extend the plan. It appears under `awaiting_payment` in `GET /needs-attention`.
Once the gym has the money, call `POST /offers/{offer_id}/mark-paid`. For renewals made at the desk without a
call, `PATCH /members/{id}` with the new `expiry_date`, or the member will keep getting reminders.

## Add another channel

Write a class with `send_outreach` and `reply`, add it to `app/channels/registry.py`, add its name to
`policy.CHANNELS`, and add a `consent_<name>` column with a new migration. The rules then apply to it automatically.
