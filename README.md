# Comeback: renewal and joining calls for gyms

Many gyms on one platform. Each gym owner signs in with email and password (Supabase Auth), and sees only
their own gym. The agent calls members whose plan is ending, and people who asked about joining. It has two
channels: phone calls (Sarvam) and WhatsApp. Every outbound contact goes through `app/policy.py`, and there is
no way to force one past it.

## Run it on your laptop

    pip install -r requirements-dev.txt
    cp .env.example .env          # then fill SUPABASE_URL, SUPABASE_ANON_KEY, TOOL_SECRET, SARVAM_WEBHOOK_SECRET
    alembic upgrade head          # creates the tables
    cd web && npm install && npm run build && cd ..   # builds the website into web/dist
    uvicorn app.main:app --port 8000

Open http://localhost:8000 for the website and http://localhost:8000/docs for the API. `DRY_RUN=true` logs
instead of sending. Before turning it off, add only people who agreed to be contacted.

To work on the website with instant reload, keep the API running and also run `npm run dev` in `web/`, then
open http://localhost:5173. It passes `/api` calls to port 8000.

A new owner signs up, then `POST /api/gym` creates their gym with five starter plans. `POST /api/gym/sample-members` fills an empty gym with made-up people to try things out.

Or run the production setup locally with Docker: `docker compose up --build`

Tests: `python -m pytest -q`

## Set up Supabase

1. Create a project at supabase.com. Pick the Mumbai region (closest to India).
2. **Database:** Connect > Session pooler. Copy the string into `DATABASE_URL`, written as
   `postgresql+psycopg://...` (add `+psycopg`), with your database password filled in. Then run `alembic upgrade head`.
3. **Sign-in:** copy the Project URL into `SUPABASE_URL`, and the anon or publishable key into `SUPABASE_ANON_KEY`.
   Both are public by design: the website needs them to show the login form.
4. Authentication > URL Configuration: set the Site URL to where the website runs, and add it to the Redirect URLs
   (for example `http://localhost:8000/**`). Google and the confirm-your-email link send people back there.
5. Only if your project still signs with the legacy JWT secret: copy it into `SUPABASE_JWT_SECRET`.
   New projects sign with asymmetric keys, which the backend fetches by itself.

The backend never sees passwords. Supabase checks them and signs a short-lived token. The website sends the
token with each request, and `app/security.py` checks its signature, audience and expiry.

A "Continue with Google" button appears by itself once Google is switched on under Authentication > Providers.

## The website

React, Vite and Tailwind, in `web/`. FastAPI serves the built files, so there is one address and no CORS.

| Page | What it's for |
|---|---|
| `/` | The landing page, with a sample call and a dashboard preview (both labelled as samples) |
| `/signup`, `/login` | Sign-in through Supabase |
| `/onboarding` | Name the gym, then start with sample members or an empty gym |
| `/app` | Today at a glance: what needs the owner, how far calls get, who is due, the latest calls |
| `/app/members` | Members, and people who want to join; open one to call now, record what happened at the desk, or change consent |
| `/app/campaigns` | Preview who will and won't be contacted (and why), start, watch it run, stop it |
| `/app/calls` | Every call and message with its transcript, updating the moment something changes |
| `/app/attention` | Payments to confirm, members on hold, and what members wrote |
| `/app/plans`, `/app/settings` | The prices the agent may offer, and the gym's calling hours and limits |

**Live updates:** the open dashboard keeps one WebSocket to `/api/live`. After every save, the backend sends "changed" to
that gym's open pages, and they load their data again through the normal API (`app/updates.py`, `web/src/lib/live.ts`).
If the connection drops, the pages ask every few seconds until it is back. A worker running as its own process can't
reach the pages, so the statuses it sets show up within 30 seconds; results from Sarvam's webhook are still instant.

**Error messages:** the backend answers in whole sentences, and the website shows them as they are. A problem with a form
comes back sorted by field, `{"detail": {"fields": {"phone": "Enter a 10-digit mobile number, ..."}}}`, and appears right
under that box. Anything else is one sentence in `detail`. The wording is in `app/errors.py`, next to the rules in
`app/routes.py`, and for signing in, in `web/src/lib/supabase.ts`. When the server, Sarvam or WhatsApp fails, the details
go to the log and the owner reads only what it means for them (`errorText` in `web/src/lib/api.ts`, `why` in `format.ts`).

The photos are from Unsplash: see `web/src/assets/photos/CREDITS.md`.

## Many gyms

Every row a gym owns carries `gym_id`, and every `/api` request is filtered by the signed-in owner's gym.
Another gym's member, campaign or offer answers 404, exactly like one that doesn't exist.

- A member's phone is unique within a gym. The same person can belong to two gyms.
- Opting out of one gym doesn't opt you out of the others. A STOP from a number that is no member anywhere
  blocks it for every gym.
- All gyms share one WhatsApp number, so a reply goes to the gym that contacted that number last.
- All gyms share one Sarvam account: `MAX_CONCURRENT_CALLS` caps calls at once across the whole platform,
  under each gym's own limit.
- Gyms take turns for those lines (round robin): one call from each gym, its oldest first, then the next from each.
  So a gym with 500 people queued doesn't hold up a gym with 5.
- The migration turns on Row Level Security for every table, so nothing is readable through Supabase's
  public API with the anon key. Only this backend, which owns the tables, can read them.

## People who want to join

Someone who asked about joining goes on the same list as the members, with the status `new`: "Wants to join" on the
Members page, or `POST /api/members` with `"status": "new"`. Their `plan_id` is the plan to offer first, and their
`expiry_date` is the day they asked. So the rules below work for them too: calls stop 7 days after they asked or
after three tries, and a no settles it until they ask again.

- They are offered the same plans as members.
- They become a member when their plan is marked as paid, or when the owner records that they joined at the desk
  (`PATCH /api/members/{id}` with `"status": "active"`, the plan and its end date).
- A campaign for them is `"segment": "new"`. Their calls have the purpose `joining`, and the agent gets `none` as
  their current plan, which the prompt explains.
- They are only phoned, because the approved WhatsApp template is about a renewal date. The message after a call does go out.

## The rules

Each gym sets its own on its Settings page (`PATCH /api/gym`). A new gym starts with these:

| Rule | Default | Field |
|---|---|---|
| Hours, in the gym's timezone | 10:00 to 19:00, Asia/Kolkata | `call_start_hour`, `call_end_hour`, `timezone` |
| Days | Monday to Saturday | `allowed_weekdays` (0 is Monday) |
| Only near the renewal date (for someone new: the day they asked) | 7 days before to 7 days after | `days_before_expiry`, `days_after_expiry` |
| Gap after a call they answered or a message, all channels together | 48 hours | `min_gap_hours` |
| Gap after a call they missed | until the next day | |
| Contacts per renewal, all channels together | 3 | `max_attempts` |
| Calls the member asked for | 2 per renewal | `max_callbacks` |
| Calls at once | 3, at most `MAX_CONCURRENT_CALLS` | `max_concurrent_calls` |
| Consent | needed per channel | on each member |

Platform-wide, in `.env`: transcripts are wiped after `RETENTION_DAYS` (90), and
`OUTBOUND_ENABLED=false` stops everything for every gym after a restart.

A campaign runs for a number of the gym's calling days (`runs_for_days`). Someone who doesn't pick up is called again
at the same time on the next of those days, until they answer, the days are over or they have had `max_attempts` tries.
Busy, voicemail and a phone that is switched off count as not picking up. "Call now" (`POST /api/contacts`) is a single
call. Stopping a campaign cancels the calls for the next days too.

A call the member asked for skips the renewal window, the 48-hour gap and the consent flag.
It still respects opt-outs, holds and hours.

When a member answers a call, a WhatsApp follow-up goes out once the call is finished, with what was offered or
agreed. It needs WhatsApp consent and respects opt-outs, holds and hours, but isn't counted as another attempt. Nobody
gets one after saying no, complaining or asking for the manager.

Opting out blocks all channels, is stored by phone number, and is undone only when the member sends START.
It triggers from a STOP or "don't call me" message, from the agent during a call, or from the call transcript.
Something like "don't call me now, call tomorrow" in a message pauses the member until you release the hold.

## Connect Sarvam

The voice agent lives on Sarvam's website: what it says, its voice, functions and settings, the version in use and the phone
number. This app only decides who is called and when, starts the call, and stores how it went. It never changes anything
on Sarvam.

1. Sign up at https://indus.sarvam.ai/samvaad and add credits.
2. **Agent:** create it with `agent/sarvam.md` and test it in the browser. This works before you have a phone number.
3. **Phone number:** Deploy > Phone Numbers > Add Connection. Rent a number from Sarvam (needs KYC), or connect an account
   you already have, such as Plivo, Twilio, Exotel or Vobiz.
4. **Deployment:** Deploy > Inbounds > Create Inbound, with the agent, its version and your number. Then pause it, so the
   agent doesn't answer people who call the number. The app can still read it and call with it.
5. **`.env`:** fill in `PUBLIC_URL`, `SARVAM_API_KEY` (Settings > API Key), `SARVAM_ORG_ID` and `SARVAM_WORKSPACE_ID` (in the
   dashboard's address, or under Settings) and `SARVAM_DEPLOYMENT_ID` (on the deployment's page). Restart the app once.
6. Set `MAX_CONCURRENT_CALLS` to what your plan allows. Pay as you go allows 4 calls at once, and Sarvam refuses more.

From then on, everything about the agent happens on Sarvam's website:

| To do this | Go here on Sarvam |
|---|---|
| Change what it says, its voice or a setting | Edit the agent, test it, **Commit agent**, then pick the new version in the deployment |
| Go back to an older version | Pick the older version in the deployment |
| Call from another number | Change the number in the deployment |
| Listen to a call or see what went wrong | Monitor > Agent Analytics > Call Logs |

Before every call the app looks up the deployment, so a change counts from the next call, with no restart.

Calls to members start from this app, not from a campaign on Sarvam's website. Only the app knows who agreed to calls, who
opted out and when each gym may call, and the agent's functions only work for a call the app started.

There is no webhook to set up on Sarvam: the app sends its address along with every call. Sarvam doesn't sign the results
of single calls, so each call also carries its own proof, made with `SARVAM_WEBHOOK_SECRET`. A result without it is refused.

Sarvam reports a call only once, when it is over. Until the agent first uses one of its functions, the dashboard shows
"On call". The transcript is in English, translated if someone spoke another language.

The agent is told to offer the plans your rules pick, and to read out the other plans at full price only when asked.
A plan marked off-peak is always described as "off-peak hours only". Put the hours in the plan's name, for example
"Off-peak Monthly (11 AM to 4 PM)", or in its description, so the agent can say them.

Each plan has a description on the Plans page (`description` in `/api/plans`, up to 600 characters). When a member asks
the agent to explain a plan, `get_eligible_offers` gives it that text as `details`, with the off-peak limit and the
price per month added, and the agent is told to add nothing. A new gym starts with example descriptions
(`app/gyms.py`). Check them against the real gym, because the agent tells members what they say.

Your backend needs a public HTTPS URL. While developing, use a tunnel such as ngrok.

## Connect WhatsApp (Meta Cloud API)

1. Create a Meta app with WhatsApp and fill the `WHATSAPP_` values. Copy the API version from Meta's dashboard.
2. Set the webhook to `https://YOUR-BACKEND/webhooks/whatsapp` and subscribe to `messages`.
3. For the message after a call, get a template named `call_followup` approved, with three body variables: name, gym,
   what was offered. Example: "Hi {{1}}, thanks for speaking with {{2}}. {{3}}. Reply OFFERS to see all plans, CALL ME
   for another call, or STOP to opt out." Quick-reply buttons named Offers, Call me and Stop work too.
4. Only for WhatsApp campaigns: get a template named `renewal_reminder` approved, with three body variables: name, plan, renewal date. Example:
   "Hi {{1}}, your {{2}} plan has its renewal date on {{3}}. Reply OFFERS for options, CALL ME for a call, or STOP to opt out."

## Deploy

The Docker image builds the website first, so the API serves it with no extra step. Three things run from
the same image:

| What | Command |
|---|---|
| Migrations, once per deploy | `alembic upgrade head` |
| API | `uvicorn app.main:app --host 0.0.0.0 --port 8000` |
| Worker, always on | `python -m app.worker` |

Set `ENVIRONMENT=production` and `RUN_WORKER_IN_API=false`. The app refuses to start while secrets are weak or
missing, Supabase isn't set, or the database isn't Postgres. `/docs` is switched off in production.

**Monitoring:** point an uptime monitor at `/health/ready`. It fails if the database or the worker is down.

**Keys:** `TOOL_SECRET` is shared only with Sarvam, and `SARVAM_WEBHOOK_SECRET` with nobody. Owners never see them.

## Before calling real members

- [ ] Live test calls to your own phone, including saying "call mat karo" halfway
- [ ] Automated-call declaration to your telecom provider, and the right number series, confirmed in writing
- [ ] Proof of each member's consent
- [ ] Backups on, and one restore tested
- [ ] Alerts on `/health/ready`
- [ ] A first campaign of about 10 people, with every transcript read

## How it recovers

- **Webhook lost:** after 15 minutes the worker asks Sarvam for the result itself.
- **Rate limit, bad key or empty balance:** sending on that channel stops and is retried after 10 minutes. No attempt is used up.
- **Timeout while sending:** it may have gone out, so it counts and is not retried.
- **Worker restarts:** the queue is in the database, so it continues where it stopped.

## Payments

A "yes" on a call does not extend the plan. It appears under `awaiting_payment` in `GET /api/needs-attention`.
Once the gym has the money, call `POST /api/offers/{offer_id}/mark-paid`. That also turns someone new into a member.
For renewals made at the desk without a
call, `PATCH /api/members/{id}` with the new `expiry_date`, or the member will keep getting reminders.

## Add another channel

Write a class with `send_outreach` and `reply`, add it to `app/channels/registry.py`, add its name to
`policy.CHANNELS`, and add a `consent_<name>` column with a new migration. The rules then apply to it automatically.
