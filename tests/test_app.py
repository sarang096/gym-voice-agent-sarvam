import contextlib
import hashlib
import hmac
import json
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

os.environ.update(DATABASE_URL=os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tempfile.mkdtemp()}/t.db", DRY_RUN="true", OUTBOUND_ENABLED="true",
                  ADMIN_KEY="a", TOOL_SECRET="t", BOLNA_WEBHOOK_SECRET="b", WHATSAPP_APP_SECRET="w",
                  WHATSAPP_VERIFY_TOKEN="v")

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import dispatcher, inbound, models, optout, policy, routes
from app.channels import registry
from app.channels.base import Rejected, RetryLater
from app.config import settings
from app.main import app
from app.models import Base, Contact, Member, Offer, Plan, SessionLocal, Suppression, engine

NOON = datetime(2026, 12, 23, 6, 30)  # Wednesday 12:00 in India
ADMIN, TOOL, BOLNA = {"X-Admin-Key": "a"}, {"X-Api-Secret": "t"}, {"X-Webhook-Secret": "b"}
client = TestClient(app)  # not used as a context manager, so the worker thread stays off


class Clock:
    now = NOON


class FakeChannel:
    def __init__(self):
        self.sent, self.replies, self.error = [], [], None

    def send_outreach(self, member, contact):
        self.sent.append(member.id)
        if self.error:
            raise self.error
        return f"p-{contact.id}"

    def reply(self, member, text):
        self.replies.append(text)


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    Clock.now = NOON
    for mod in (dispatcher, inbound, routes):
        monkeypatch.setattr(mod, "utcnow", lambda: Clock.now)
    with SessionLocal() as db:
        db.add_all([Plan(id=1, name="Monthly", price=1800, duration_days=30, max_discount_pct=10),
                    Plan(id=2, name="Off-peak", price=999, duration_days=30, off_peak=True),
                    Plan(id=3, name="Annual", price=14000, duration_days=365, max_discount_pct=15)])
        db.commit()
    yield
    engine.dispose()


@pytest.fixture
def ch(monkeypatch):
    fake = FakeChannel()
    monkeypatch.setattr(dispatcher, "get_channel", lambda _: fake)
    monkeypatch.setattr(inbound, "get_channel", lambda _: fake)
    return fake


def add(days=3, n=1, **kw):
    with SessionLocal() as db:
        m = Member(id=n, name=f"M{n}", phone=f"+9100000000{n:02d}", plan_id=1, expiry_date=NOON.date() + timedelta(days=days),
                   **{"consent_voice": True, "consent_whatsapp": True, **kw})
        db.add(m)
        db.commit()


def campaign(**kw):
    r = client.post("/campaigns", headers=ADMIN, json={"name": "c", "preview": False, "runs_for_days": 14, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def expiry(n=1):
    with SessionLocal() as db:
        return db.get(Member, n).expiry_date


def why(n=1, channel="voice", purpose="renewal"):
    with SessionLocal() as db:
        return policy.check(db, db.get(Member, n), channel, purpose, Clock.now).code


def contacts():
    with SessionLocal() as db:
        return db.scalars(select(Contact).order_by(Contact.created_at)).all()


def tool(name, **body):
    return client.post(f"/tools/{name}", headers=TOOL, json=body)


def start_call(n=1):
    campaign()
    dispatcher.tick(Clock.now)
    return next(c.id for c in contacts() if c.member_id == n and c.status == "sent")


def whatsapp(text, n=1, mid="m1", secret=b"w"):
    body = json.dumps({"entry": [{"changes": [{"value": {"messages": [
        {"id": mid, "from": f"9100000000{n:02d}", "type": "text", "text": {"body": text}}]}}]}]}).encode()
    return client.post("/webhooks/whatsapp", content=body,
                       headers={"X-Hub-Signature-256": "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()})


# --- who may be contacted ---
@pytest.mark.parametrize("days,code", [(8, "not_due_yet"), (7, "ok"), (0, "ok"), (-7, "ok"), (-8, "service_over")])
def test_only_around_expiry(days, code):
    add(days)
    assert why() == code


@pytest.mark.parametrize("kw,code", [({"consent_voice": False}, "no_voice_consent"), ({"status": "left"}, "member_left"),
                                     ({"on_hold_reason": "x"}, "on_hold")])
def test_member_state_blocks(kw, code):
    add(**kw)
    assert why() == code


@pytest.mark.parametrize("hour_ist,ok", [(9.98, False), (10, True), (18.9, True), (19, False)])
def test_hours(hour_ist, ok):
    add()
    Clock.now = datetime(2026, 12, 23) + timedelta(hours=hour_ist - 5.5)
    assert (why() == "ok") is ok


def test_sunday_blocked():
    add()
    Clock.now = NOON + timedelta(days=4)
    assert Clock.now.weekday() == 6 and why() == "outside_contact_hours"


def test_kill_switch(monkeypatch, ch):
    add()
    monkeypatch.setattr(settings, "outbound_enabled", False)
    campaign()
    dispatcher.tick(Clock.now)
    assert ch.sent == [] and contacts()[0].status == "queued"


# --- frequency ---
def test_gap_and_attempt_limit_across_channels(ch):
    add(7)
    for channel, day in (("voice", 0), ("whatsapp", 2), ("voice", 5)):
        Clock.now = NOON + timedelta(days=day)
        campaign(channel=channel)
        dispatcher.tick(Clock.now)
        with SessionLocal() as db:
            for c in db.scalars(select(Contact)):
                c.status = "completed" if c.status == "sent" else c.status
            db.commit()
    assert len(ch.sent) == 3
    Clock.now = NOON + timedelta(days=6)
    assert why() == "max_attempts_reached"


def test_second_campaign_does_not_double_contact(ch):
    add()
    campaign(), campaign(channel="whatsapp")
    dispatcher.tick(Clock.now)
    assert ch.sent == [1]
    assert {c.note for c in contacts() if c.status == "skipped"} == {"contacted_recently"}


def test_concurrent_call_limit(ch):
    for n in range(1, 6):
        add(n=n)
    campaign()
    dispatcher.tick(Clock.now)
    assert len(ch.sent) == settings.max_concurrent_calls


def test_line_frees_at_hang_up_not_after_processing(ch):
    for n in range(1, settings.max_concurrent_calls + 2):
        add(n=n)
    campaign()
    dispatcher.tick(Clock.now)
    assert len(ch.sent) == settings.max_concurrent_calls
    first = contacts()[0].id
    hook = lambda **p: client.post("/webhooks/bolna", headers=BOLNA, json={"id": f"p-{first}", **p})
    hook(status="call-disconnected")  # hung up; Bolna is still processing the call
    dispatcher.tick(Clock.now)
    assert len(ch.sent) == settings.max_concurrent_calls + 1  # the next member is called straight away
    hook(status="in-progress")  # a late event must not put the call back on the line
    assert contacts()[0].status == "ended"
    hook(status="completed", transcript="assistant: hi\nuser: not interested")
    c = contacts()[0]
    assert c.status == "completed" and "not interested" in c.transcript


def test_catch_up_settles_a_hung_up_call_with_no_result(ch):
    add()
    cid = start_call()
    client.post("/webhooks/bolna", headers=BOLNA, json={"id": f"p-{cid}", "status": "call-disconnected"})
    dispatcher.catch_up(Clock.now + timedelta(days=2))  # dry run: no request to Bolna
    c = contacts()[0]
    assert c.status == "completed" and c.note == "no result received"


def test_campaign_end_date(ch):
    add(7)
    campaign(runs_for_days=1)
    Clock.now = NOON + timedelta(days=2)
    dispatcher.tick(Clock.now)
    assert ch.sent == [] and contacts()[0].note == "campaign_ended"


def test_queued_overnight_goes_out_in_the_morning(ch):
    add()
    Clock.now = NOON + timedelta(hours=9)  # 21:00
    campaign()
    dispatcher.tick(Clock.now)
    assert ch.sent == []
    Clock.now = NOON + timedelta(hours=22, minutes=5)  # 10:05 next day
    dispatcher.tick(Clock.now)
    assert ch.sent == [1]


def test_preview_queues_nothing():
    add(), add(n=2, consent_voice=False)
    r = campaign(preview=True)
    assert [m["member_id"] for m in r["contacting"]] == [1] and r["blocked"][0]["why"] == "no_voice_consent"
    assert contacts() == []


# --- failures ---
def test_rejected_send_does_not_use_an_attempt(ch):
    add()
    ch.error = Rejected("bad number")
    campaign()
    dispatcher.tick(Clock.now)
    assert contacts()[0].status == "not_sent" and why() == "ok"


def test_timeout_counts_and_is_not_retried(ch):
    add()
    ch.error = httpx.ReadTimeout("x")
    campaign()
    dispatcher.tick(Clock.now)
    dispatcher.tick(Clock.now)
    assert ch.sent == [1] and why() == "contacted_recently"


# --- opting out ---
@pytest.mark.parametrize("text", ["STOP", "/stop", "Stop!", "don't call me", "Don’t call me again", "please do not contact me",
                                  "mujhe call mat karo", "call mat karna", "remove my number", "मुझे कॉल मत करो", "stop calling me"])
def test_opt_out_phrases(text):
    assert optout.classify(text.lstrip("/")) == "opt_out"


@pytest.mark.parametrize("text", ["don't call me now, call tomorrow", "abhi call mat karo"])
def test_timing_requests_are_unclear(text):
    assert optout.classify(text) == "unclear"


@pytest.mark.parametrize("text", ["call me", "I want to stop my plan", "price kya hai", "bus stop ke paas", "haan call karo"])
def test_not_opt_out(text):
    assert optout.classify(text) is None


def test_agents_own_words_do_not_count():
    assert optout.classify_transcript("assistant: we will not call you, don't call me\nuser: thanks") is None
    assert optout.classify_transcript("assistant: hi\nuser: mujhe call mat karo") == "opt_out"


def test_opt_out_mid_campaign_blocks_every_channel(ch):
    add()
    campaign()
    assert whatsapp("don't call me").status_code == 200
    dispatcher.tick(Clock.now)
    assert ch.sent == [] and contacts()[0].note == "opted_out"
    assert {why(channel=c) for c in policy.CHANNELS} == {"opted_out"}
    assert why(purpose="requested_callback") == "opted_out"
    whatsapp("hello?", mid="m2")
    assert len(ch.replies) == 1  # stays silent afterwards


def test_opt_out_survives_delete_and_reimport():
    add()
    whatsapp("STOP")
    with SessionLocal() as db:
        db.query(models.InboundMessage).delete()
        db.delete(db.get(Member, 1))
        db.commit()
    add()
    assert why() == "opted_out"


def test_only_start_opts_back_in(ch):
    add()
    whatsapp("STOP")
    whatsapp("CALL ME", mid="m2")
    assert why() == "opted_out" and contacts() == []
    whatsapp("START", mid="m3")
    assert why() == "ok"


def test_unclear_message_pauses(ch):
    add()
    campaign()
    whatsapp("don't call me now, call tomorrow")
    assert why() == "on_hold"
    client.post("/members/1/release-hold", headers=ADMIN)
    assert why() == "ok"


def test_voice_opt_out_by_tool(ch):
    add()
    tool("log-outcome", contact_id=start_call(), outcome="do_not_contact")
    assert why() == "opted_out"


def test_voice_opt_out_from_transcript_when_agent_forgets(ch):
    add()
    cid = start_call()
    r = client.post("/webhooks/bolna", headers=BOLNA, json={"id": f"p-{cid}", "status": "completed",
                    "transcript": "assistant: hi\nuser: please don't call me again"})
    assert r.json() == {"ok": True} and why() == "opted_out" and contacts()[0].status == "completed"


def test_wants_manager_pauses_until_released(ch):
    add()
    r = tool("log-outcome", contact_id=start_call(), outcome="wants_manager", reason="wants a cheaper plan")
    assert r.json()["ok"] and why() == "on_hold" and contacts()[0].outcome == "wants_manager"
    held = client.get("/needs-attention", headers=ADMIN).json()["on_hold"]
    assert "wants a cheaper plan" in held[0]["on_hold"]
    client.post("/members/1/release-hold", headers=ADMIN)
    assert why() != "on_hold"  # only the usual gap between calls is left


# --- settled renewals and callbacks ---
def test_declined_closes_this_renewal_only(ch):
    add()
    tool("log-outcome", contact_id=start_call(), outcome="declined")
    Clock.now = NOON + timedelta(days=5)
    assert why() == "renewal_already_settled"
    with SessionLocal() as db:
        db.get(Member, 1).expiry_date += timedelta(days=5)
        db.commit()
    assert why() == "ok"


def test_callback_happens_once_on_the_day(ch):
    add()
    cid = start_call()
    assert tool("log-outcome", contact_id=cid, outcome="callback", callback_date="soon").json()["ok"] is False
    assert tool("log-outcome", contact_id=cid, outcome="callback", callback_date="2026-12-24").json()["ok"]
    client.post("/webhooks/bolna", headers=BOLNA, json={"id": f"p-{cid}", "status": "completed",
                "transcript": "user: don't call me now, call tomorrow"})
    dispatcher.tick(Clock.now)
    assert len(ch.sent) == 1
    Clock.now = datetime(2026, 12, 24, 4, 31)  # 10:01 IST, inside the 48h gap but they asked
    dispatcher.tick(Clock.now), dispatcher.tick(Clock.now)
    assert len(ch.sent) == 2


def test_call_me_by_text(ch):
    add(40, consent_voice=False)
    whatsapp("CALL ME")
    whatsapp("CALL ME")  # provider retry
    whatsapp("call me", mid="m2")
    dispatcher.tick(Clock.now)
    assert ch.sent == [1] and why() != "ok"


# --- offers ---
def test_offer_rules_and_acceptance(ch):
    add()
    cid = start_call()
    offers = tool("get-eligible-offers", contact_id=cid, reason="price").json()["offers"]
    assert "999" in offers[0]["description"] and "1620" in offers[1]["description"]
    assert tool("accept-offer", contact_id=cid, offer_id="made-up").json()["ok"] is False
    assert tool("accept-offer", contact_id=cid, offer_id=offers[0]["offer_id"]).json()["ok"]
    assert tool("accept-offer", contact_id=cid, offer_id=offers[0]["offer_id"]).json()["say"].startswith("This was already")
    assert tool("accept-offer", contact_id=cid, offer_id=offers[1]["offer_id"]).json()["ok"] is False
    # Nothing is given away before payment, but the reminders stop
    assert expiry() == NOON.date() + timedelta(days=3) and why() == "renewal_already_settled"
    assert len(client.get("/needs-attention", headers=ADMIN).json()["awaiting_payment"]) == 1
    paid = lambda: client.post(f"/offers/{offers[0]['offer_id']}/mark-paid", headers=ADMIN).status_code
    assert paid() == 200 and paid() == 409
    assert expiry() == NOON.date() + timedelta(days=33) and why() == "not_due_yet"


def test_offer_from_another_call_is_refused(ch):
    add(), add(n=2)
    a = start_call(1)
    b = next(c.id for c in contacts() if c.member_id == 2)
    o = tool("get-eligible-offers", contact_id=a, reason="price").json()["offers"][0]
    assert tool("accept-offer", contact_id=b, offer_id=o["offer_id"]).json()["ok"] is False


# --- webhooks and security ---
def test_secrets_required():
    assert client.get("/members").status_code == 401
    assert tool("log-outcome", contact_id="x", outcome="declined").status_code == 404
    assert client.post("/tools/log-outcome", json={}).status_code == 401
    assert client.post("/webhooks/bolna", json={}).status_code == 401
    assert whatsapp("STOP", secret=b"wrong").status_code == 401


def test_whatsapp_verify():
    r = client.get("/webhooks/whatsapp?hub.verify_token=v&hub.challenge=123")
    assert r.text == "123"


def test_voicemail_and_late_events(ch):
    add()
    cid = start_call()
    hook = lambda **p: client.post("/webhooks/bolna", headers=BOLNA, json={"id": f"p-{cid}", **p})
    hook(status="completed", answered_by_voice_mail=True)
    hook(status="in-progress")
    assert contacts()[0].status == "no_answer"
    assert hook(status="ringing").json() == {"ignored": True}


# --- real channel requests, without the network ---
def test_real_payloads(monkeypatch):
    add()
    seen = {}

    def post(url, json=None, headers=None, timeout=None):
        seen[url] = json
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "execution_id": "e", "messages": [{"id": "w"}]})
    monkeypatch.setattr(httpx, "post", post)
    for k in ("bolna_api_key", "bolna_agent_id", "whatsapp_token", "whatsapp_phone_number_id"):
        monkeypatch.setattr(settings, k, "k")
    with SessionLocal() as db:
        m = db.get(Member, 1)
        m.plan
        c = Contact(id="c1", purpose="renewal")
        assert [registry._real[n].send_outreach(m, c) for n in policy.CHANNELS] == ["e", "w"]
    call, wa = seen.values()
    assert call["user_data"]["contact_id"] == "c1" and call["retry_config"] == {"enabled": False}
    assert wa["type"] == "template"


# --- production behaviour ---
def test_unpaid_offer_cannot_be_marked_paid(ch):
    add()
    o = tool("get-eligible-offers", contact_id=start_call(), reason="price").json()["offers"][0]
    assert client.post(f"/offers/{o['offer_id']}/mark-paid", headers=ADMIN).status_code == 409


def test_desk_renewal_stops_queued_reminders(ch):
    add()
    campaign()
    r = client.patch("/members/1", headers=ADMIN, json={"expiry_date": "2027-02-01"})
    assert r.status_code == 200
    dispatcher.tick(Clock.now)
    assert ch.sent == [] and contacts()[0].note == "not_due_yet"


def test_rate_limit_requeues_and_stops_the_run(ch):
    add(), add(n=2)
    ch.error = RetryLater("429")
    campaign()
    dispatcher.tick(Clock.now)
    assert len(ch.sent) == 1 and {c.status for c in contacts()} == {"queued"} and why() == "ok"
    ch.error = None
    Clock.now = NOON + timedelta(minutes=11)
    dispatcher.tick(Clock.now)
    assert sorted(ch.sent[1:]) == [1, 2]


def test_lost_webhook_is_recovered(ch, monkeypatch):
    add()
    cid = start_call()
    monkeypatch.setattr(settings, "dry_run", False)
    monkeypatch.setattr(httpx, "get", lambda url, **k: httpx.Response(200, request=httpx.Request("GET", url), json={
        "id": f"p-{cid}", "status": "completed", "transcript": "user: call mat karo"}))
    dispatcher.catch_up(NOON + timedelta(minutes=5))
    assert contacts()[0].status == "sent"
    dispatcher.catch_up(NOON + timedelta(minutes=20))
    assert contacts()[0].status == "completed" and why() == "opted_out"


def test_consent_history_is_kept():
    add()
    whatsapp("STOP"), whatsapp("START", mid="m2")
    with SessionLocal() as db:
        assert [e.event for e in db.scalars(select(models.ConsentEvent).order_by(models.ConsentEvent.id))] == ["opted_out", "opted_in"]


def test_old_conversations_are_wiped_but_opt_out_stays():
    add()
    whatsapp("STOP")
    dispatcher.purge(datetime.now() + timedelta(days=settings.retention_days + 2))
    with SessionLocal() as db:
        assert db.scalar(select(models.InboundMessage)).text == "[deleted]"
    assert why() == "opted_out"


def test_production_refuses_unsafe_settings():
    bad = settings.model_copy(update={"dry_run": False}).problems()
    assert any("ADMIN_KEY" in p for p in bad) and any("BOLNA_API_KEY" in p for p in bad)
    good = settings.model_copy(update=dict(admin_key="a" * 24, tool_secret="b" * 24, bolna_webhook_secret="c" * 24,
        database_url="postgresql+psycopg://x", run_worker_in_api=False, whatsapp_app_secret="", whatsapp_verify_token=""))
    assert good.problems() == []


def test_ready_needs_a_worker(monkeypatch):
    assert client.get("/health/ready").status_code == 503
    dispatcher.beat()
    monkeypatch.setattr("app.main.utcnow", lambda: Clock.now)
    assert client.get("/health/ready").status_code == 200


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="needs Postgres")
def test_many_workers_never_exceed_the_limits(ch, monkeypatch):
    """The in-process lock is removed, so only the database protects the limits."""
    monkeypatch.setattr(dispatcher, "_lock", contextlib.nullcontext())
    real_check = policy.check

    def slow_check(*args):  # widens the gap between counting live calls and claiming one
        time.sleep(0.03)
        return real_check(*args)
    for n in range(1, 9):
        add(n=n)
    campaign()
    monkeypatch.setattr(policy, "check", slow_check)

    def claim(contact_id):  # each worker goes for a different member at the same moment
        with SessionLocal() as db:
            dispatcher.process(db, contact_id, Clock.now)

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(claim, [c.id for c in contacts()]))
    assert len(ch.sent) == settings.max_concurrent_calls


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="needs Postgres")
def test_two_campaigns_racing_contact_a_member_once(ch, monkeypatch):
    monkeypatch.setattr(dispatcher, "_lock", contextlib.nullcontext())
    for n in range(1, 21):
        add(n=n)
    campaign(channel="whatsapp"), campaign(channel="whatsapp")
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: dispatcher.tick(Clock.now), range(16)))
    assert sorted(ch.sent) == list(range(1, 21))


# --- dashboard ---
def test_dashboard_numbers_follow_a_call(ch):
    add(), add(n=2)
    cid = start_call()
    assert [c["total"] for c in client.get("/campaigns", headers=ADMIN).json()] == [2]
    offer = tool("get-eligible-offers", contact_id=cid, reason="price").json()["offers"][0]
    tool("accept-offer", contact_id=cid, offer_id=offer["offer_id"])
    s = client.get("/stats", headers=ADMIN).json()
    assert (s["members"], s["calls_made"], s["said_yes"], s["awaiting_payment"], s["renewed"]) == (2, 2, 1, 1, 0)
    client.post(f"/offers/{offer['offer_id']}/mark-paid", headers=ADMIN)
    s = client.get("/stats", headers=ADMIN).json()
    assert (s["said_yes"], s["awaiting_payment"], s["renewed"]) == (1, 0, 1)


def test_dashboard_page_needs_the_key_for_data():
    assert client.get("/stats").status_code == 401 and client.get("/campaigns").status_code == 401
    page = client.get("/dashboard")
    assert page.status_code == 200 and "X-Admin-Key" in page.text
    assert client.get("/", follow_redirects=False).headers["location"] == "/dashboard"
