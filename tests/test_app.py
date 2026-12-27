import contextlib
import hashlib
import hmac
import json
import os
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

JWT_SECRET = "test-only-signing-secret-0123456789abcdef"
# Every setting the tests depend on, so a developer's own .env can't change the results
os.environ.update(
    ENVIRONMENT="development", DRY_RUN="true", OUTBOUND_ENABLED="true", MAX_CONCURRENT_CALLS="10", RETENTION_DAYS="90",
    DATABASE_URL=os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tempfile.mkdtemp()}/t.db",
    SUPABASE_URL="https://test.supabase.co", SUPABASE_ANON_KEY="anon-key", SUPABASE_JWT_SECRET=JWT_SECRET,
    TOOL_SECRET="t", BOLNA_WEBHOOK_SECRET="b", BOLNA_API_KEY="", BOLNA_AGENT_ID="", BOLNA_FROM_NUMBER="",
    WHATSAPP_TOKEN="", WHATSAPP_PHONE_NUMBER_ID="", WHATSAPP_APP_SECRET="w", WHATSAPP_VERIFY_TOKEN="v")

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from starlette.websockets import WebSocketDisconnect

from app import calls, dispatcher, followup, gyms, inbound, main, models, optout, policy, routes, updates
from app.channels import registry
from app.channels.base import Rejected, RetryLater
from app.config import settings
from app.main import app
from app.models import Base, Contact, Gym, GymUser, Member, Plan, SessionLocal, engine

NOON = datetime(2026, 12, 23, 6, 30)  # Wednesday 12:00 in India
TOOL, BOLNA = {"X-Api-Secret": "t"}, {"X-Webhook-Secret": "b"}
client = TestClient(app)  # not used as a context manager, so the worker thread stays off


def signed_in(user="u1", key=JWT_SECRET, **claims):
    """The header the website sends: a Supabase access token. None drops a claim."""
    body = {"sub": user, "email": f"{user}@gym.test", "aud": "authenticated", "exp": int(time.time()) + 900, **claims}
    return {"Authorization": "Bearer " + jwt.encode({k: v for k, v in body.items() if v is not None}, key, "HS256")}


OWNER, OTHER = signed_in("u1"), signed_in("u2")  # owners of gym 1 (Iron Temple) and of second_gym()


class Clock:
    now = NOON


class FakeChannel:
    def __init__(self):
        self.sent, self.replies, self.error = [], [], None
        self.follow_ups = []  # what each message after a call said

    def send_outreach(self, member, contact):
        self.sent.append(member.id)
        if contact.purpose == "follow_up":
            self.follow_ups.append(contact.transcript)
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
    for mod in (calls, dispatcher, gyms, inbound, routes):
        monkeypatch.setattr(mod, "utcnow", lambda: Clock.now)
    with SessionLocal() as db:
        gym = Gym(name="Iron Temple")  # the defaults: 10:00-19:00 India time, Monday to Saturday, 3 calls at once
        db.add(gym)
        db.flush()
        db.add(GymUser(user_id="u1", gym_id=gym.id, email="u1@gym.test"))
        db.add_all([Plan(gym_id=gym.id, name="Monthly", price=1800, duration_days=30, max_discount_pct=10),
                    Plan(gym_id=gym.id, name="Off-peak", price=999, duration_days=30, off_peak=True),
                    Plan(gym_id=gym.id, name="Annual", price=14000, duration_days=365, max_discount_pct=15)])
        db.commit()
    yield
    engine.dispose()


@pytest.fixture
def ch(monkeypatch):
    fake = FakeChannel()
    monkeypatch.setattr(dispatcher, "get_channel", lambda _: fake)
    monkeypatch.setattr(inbound, "get_channel", lambda _: fake)
    return fake


def second_gym(user="u2", name="Pulse Fitness") -> int:
    with SessionLocal() as db:
        g = gyms.create_gym(db, user, f"{user}@gym.test", name)
        db.commit()
        return g.id


def add(days=3, n=1, gym=1, **kw):
    with SessionLocal() as db:
        plan = db.scalar(select(Plan.id).where(Plan.gym_id == gym).order_by(Plan.id))
        db.add(Member(**{"id": n, "gym_id": gym, "name": f"M{n}", "phone": f"+9100000000{n:02d}", "plan_id": plan,
                         "expiry_date": NOON.date() + timedelta(days=days), "consent_voice": True,
                         "consent_whatsapp": True, **kw}))
        db.commit()
        if engine.dialect.name == "postgresql":  # a hand-picked id leaves Postgres's counter behind
            db.execute(text("SELECT setval(pg_get_serial_sequence('members', 'id'), (SELECT max(id) FROM members))"))
            db.commit()


def campaign(who=OWNER, **kw):
    r = client.post("/api/campaigns", headers=who, json={"name": "c", "preview": False, "runs_for_days": 14, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def expiry(n=1):
    with SessionLocal() as db:
        return db.get(Member, n).expiry_date


def why(n=1, channel="voice", purpose="renewal"):
    with SessionLocal() as db:
        return policy.check(db, db.get(Member, n), channel, purpose, Clock.now).code


def gym_limit(gym=1):
    with SessionLocal() as db:
        return db.get(Gym, gym).max_concurrent_calls


def contacts():
    with SessionLocal() as db:
        return db.scalars(select(Contact).order_by(Contact.created_at)).all()


def tool(name, **body):
    return client.post(f"/tools/{name}", headers=TOOL, json=body)


def start_call(n=1):
    campaign()
    dispatcher.tick(Clock.now)
    return next(c.id for c in contacts() if c.member_id == n and c.status == "sent")


def whatsapp(text, n=1, mid="m1", secret=b"w", phone=None):
    sender = (phone or f"+9100000000{n:02d}").lstrip("+")
    body = json.dumps({"entry": [{"changes": [{"value": {"messages": [
        {"id": mid, "from": sender, "type": "text", "text": {"body": text}}]}}]}]}).encode()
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
    assert len(ch.sent) == gym_limit() == 3


def test_line_frees_at_hang_up_not_after_processing(ch):
    for n in range(1, gym_limit() + 2):
        add(n=n)
    campaign()
    dispatcher.tick(Clock.now)
    assert len(ch.sent) == gym_limit()
    first = contacts()[0].id
    hook = lambda **p: client.post("/webhooks/bolna", headers=BOLNA, json={"id": f"p-{first}", **p})
    hook(status="call-disconnected")  # hung up; Bolna is still processing the call
    dispatcher.tick(Clock.now)
    assert len(ch.sent) == gym_limit() + 1  # the next member is called straight away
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


# --- calling again when nobody picks up ---
def nobody_picks_up(hours=8 * 24):
    """Runs the worker every hour while every call goes unanswered. Returns when M1 was called, in India time."""
    for _ in range(hours):
        dispatcher.tick(Clock.now)
        for c in contacts():
            if c.status == "sent":
                client.post("/webhooks/bolna", headers=BOLNA, json={"id": f"p-{c.id}", "status": "no-answer"})
        Clock.now += timedelta(hours=1)
    times = sorted(c.sent_at for c in contacts() if c.member_id == 1 and c.sent_at)
    return [f"{t + timedelta(hours=5.5):%a %H:%M}" for t in times]


def waiting():
    return [c for c in contacts() if c.status == "queued" and c.purpose != "follow_up"]


@pytest.mark.parametrize("start,days,calls", [
    (NOON, 1, ["Wed 12:00"]),
    (NOON, 2, ["Wed 12:00", "Thu 12:00"]),
    (NOON, 3, ["Wed 12:00", "Thu 12:00", "Fri 12:00"]),
    (NOON, 7, ["Wed 12:00", "Thu 12:00", "Fri 12:00"]),  # three tries is this gym's limit
    (NOON + timedelta(days=3), 3, ["Sat 12:00", "Mon 12:00", "Tue 12:00"]),  # closed on Sunday
    (NOON + timedelta(hours=8), 3, ["Thu 10:00", "Fri 10:00", "Sat 10:00"])])  # started at 20:00
def test_a_campaign_calls_again_the_next_day(ch, start, days, calls):
    add(7)
    Clock.now = start
    campaign(runs_for_days=days)
    assert nobody_picks_up() == calls and waiting() == []


@pytest.mark.parametrize("update", [
    {"status": "no-answer"}, {"status": "busy"}, {"status": "completed", "answered_by_voice_mail": True},
    {"status": "failed", "error_message": "Number is switched off"}])
def test_every_way_of_missing_a_call(ch, update):
    add()
    finish(start_call(), **update)  # reported twice, but queued once
    missed, again = contacts()
    assert (missed.status, again.status, again.not_before) == ("no_answer", "queued", NOON + timedelta(days=1))
    Clock.now = again.not_before - timedelta(minutes=1)
    dispatcher.tick(Clock.now)
    assert ch.sent == [1]
    Clock.now = again.not_before
    dispatcher.tick(Clock.now)
    assert ch.sent == [1, 1]


@pytest.mark.parametrize("updates", [
    [{"status": "completed"}], [{"status": "in-progress"}, {"status": "failed"}],  # they picked up, then it broke off
    [{"status": "failed", "transcript": "user: hello"}], [{"status": "error"}], [{"status": "stopped"}], [{"status": "canceled"}]])
def test_other_calls_are_not_made_again(ch, updates):
    add()
    cid = start_call()
    for u in updates:
        finish(cid, **u)
    assert waiting() == [] and contacts()[0].status != "no_answer"


def test_a_lost_missed_call_is_made_again_too(ch, monkeypatch):
    add()
    cid = start_call()
    monkeypatch.setattr(settings, "dry_run", False)
    monkeypatch.setattr(httpx, "get", lambda url, **k: httpx.Response(200, request=httpx.Request("GET", url), json={
        "id": f"p-{cid}", "status": "no-answer"}))
    dispatcher.catch_up(NOON + timedelta(minutes=20))
    assert [c.not_before for c in waiting()] == [NOON + timedelta(days=1)]


def test_call_now_is_a_single_call(ch):
    add()
    call_now = lambda: client.post("/api/contacts", headers=OWNER, json={"member_id": 1})
    assert call_now().status_code == 202
    nobody_picks_up(hours=1)
    assert waiting() == [] and call_now().json()["detail"] == {"blocked": "called_today"}
    Clock.now = NOON + timedelta(hours=22)  # 10:00 the next day
    assert call_now().status_code == 202


def test_a_missed_call_waits_a_day_and_an_answered_one_the_full_gap(ch):
    add(), add(n=2)
    missed = start_call()
    answered = next(c.id for c in contacts() if c.member_id == 2)
    finish(missed, status="no-answer"), finish(answered)
    codes = lambda days: (setattr(Clock, "now", NOON + timedelta(days=days)), (why(1), why(2)))[1]
    assert [codes(d) for d in (0, 1, 2)] == [("called_today", "contacted_recently"), ("ok", "contacted_recently"), ("ok", "ok")]
    client.patch("/api/gym", headers=OWNER, json={"min_gap_hours": 0})
    assert codes(0) == ("ok", "ok")  # an owner who wants no gap gets none


def test_two_campaigns_and_call_now_still_make_one_call_a_day(ch):
    add(7)
    campaign(runs_for_days=5), campaign(runs_for_days=5)
    assert nobody_picks_up(hours=22) == ["Wed 12:00"]  # until 10:00 on Thursday
    assert client.post("/api/contacts", headers=OWNER, json={"member_id": 1}).status_code == 202
    assert nobody_picks_up() == ["Wed 12:00", "Thu 10:00", "Fri 10:00"] and waiting() == []


@pytest.mark.parametrize("change,note", [
    (lambda: whatsapp("STOP"), "opted_out"),
    (lambda: client.patch("/api/members/1", headers=OWNER, json={"expiry_date": "2027-02-01"}), "not_due_yet"),
    (lambda: client.post(f"/api/campaigns/{contacts()[0].campaign_id}/stop", headers=OWNER), "campaign_stopped")])
def test_the_next_call_is_dropped_when_it_is_no_longer_wanted(ch, change, note):
    add()
    finish(start_call(), status="no-answer")
    change()
    Clock.now = NOON + timedelta(days=1)
    dispatcher.tick(Clock.now)
    assert ch.sent == [1] and contacts()[1].note == note


def test_stopping_a_campaign_covers_calls_that_are_ringing(ch):
    add()
    cid = start_call()
    assert client.post(f"/api/campaigns/{contacts()[0].campaign_id}/stop", headers=OWNER).json() == {"cancelled": 0}
    finish(cid, status="no-answer")
    assert contacts()[0].status == "no_answer" and waiting() == []


def test_a_campaign_counts_people_not_calls(ch):
    add(), add(n=2)
    finish(start_call(), status="no-answer")
    c = client.get("/api/campaigns", headers=OWNER).json()[0]
    assert (c["total"], c["queued"], c["live"]) == (2, 1, 1)
    d = client.get(f"/api/campaigns/{c['id']}", headers=OWNER).json()
    assert [(p["member_id"], p["status"], p["tries"]) for p in d["contacts"]] == [(1, "queued", 1), (2, "sent", 1)]
    assert d["status"] == {"queued": 1, "sent": 1}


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
    client.post("/api/members/1/release-hold", headers=OWNER)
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
    held = client.get("/api/needs-attention", headers=OWNER).json()["on_hold"]
    assert "wants a cheaper plan" in held[0]["on_hold"]
    client.post("/api/members/1/release-hold", headers=OWNER)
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
    calls_sent = lambda: sum(c.channel == "voice" and c.sent_at is not None for c in contacts())
    assert calls_sent() == 1 and ch.follow_ups == ["We'll call you again on the day you asked for"]
    Clock.now = datetime(2026, 12, 24, 4, 31)  # 10:01 IST, inside the 48h gap but they asked
    dispatcher.tick(Clock.now), dispatcher.tick(Clock.now)
    assert calls_sent() == 2 and len(ch.follow_ups) == 1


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
    assert len(client.get("/api/needs-attention", headers=OWNER).json()["awaiting_payment"]) == 1
    paid = lambda: client.post(f"/api/offers/{offers[0]['offer_id']}/mark-paid", headers=OWNER).status_code
    assert paid() == 200 and paid() == 409
    assert expiry() == NOON.date() + timedelta(days=33) and why() == "not_due_yet"


def test_off_peak_limit_is_always_stated(ch):
    add()
    cid = start_call()
    offers = tool("get-eligible-offers", contact_id=cid, reason="price").json()["offers"]
    assert offers[0]["description"] == "Off-peak for 30 days at ₹999, off-peak hours only"
    assert "off-peak" not in offers[1]["description"].lower()  # Monthly has no such limit
    assert "off-peak hours only" in tool("accept-offer", contact_id=cid, offer_id=offers[0]["offer_id"]).json()["say"]
    whatsapp("OFFERS")
    assert "- Off-peak for 30 days at ₹999, off-peak hours only\n- Monthly for 30 days at ₹1800\n" in ch.replies[-1]


def test_member_can_ask_for_any_other_plan(ch):
    add()
    other_gym = second_gym()
    cid = start_call()
    got = tool("get-eligible-offers", contact_id=cid, reason="price").json()
    assert [o["description"] for o in got["other_plans"]] == ["Annual for 365 days at ₹14000"]
    with SessionLocal() as db:
        foreign = db.scalar(select(Plan.id).where(Plan.gym_id == other_gym))
    for bad in (f"plan-{foreign}", "plan-", "plan-x", "plan-99999", "15_percent_two_months"):
        assert tool("accept-offer", contact_id=cid, offer_id=bad).json()["ok"] is False
    yearly = got["other_plans"][0]["offer_id"]
    assert "₹14000" in tool("accept-offer", contact_id=cid, offer_id=yearly).json()["say"]
    assert tool("accept-offer", contact_id=cid, offer_id=yearly).json()["say"].startswith("This was already")
    assert tool("accept-offer", contact_id=cid, offer_id=got["offers"][0]["offer_id"]).json()["ok"] is False
    waiting = client.get("/api/needs-attention", headers=OWNER).json()["awaiting_payment"]
    assert len(waiting) == 1


def test_agent_explains_a_plan_from_the_owners_description(ch):
    add()
    change = lambda plan, text: client.patch(f"/api/plans/{plan}", headers=OWNER, json={"description": text})
    assert change(1, "Weights, cardio and a trainer.").json()["description"] == "Weights, cardio and a trainer."
    assert change(3, "Everything, all year. ").status_code == 200
    assert change(3, "x" * 601).status_code == 422
    cid = start_call()
    got = tool("get-eligible-offers", contact_id=cid, reason="price").json()
    # The owner wrote nothing about Off-peak, but its limit is stated anyway
    assert [o["details"] for o in got["offers"]] == [
        "The front desk can explain what it includes.\nIt is valid in off-peak hours only.", "Weights, cardio and a trainer."]
    assert got["other_plans"][0]["details"] == "Everything, all year.\nIt works out to about ₹1151 a month."
    assert change(1, "").json()["description"] == ""  # and the owner can take it out again


def test_every_offer_can_be_explained(ch):
    add(visits_last_30_days=20)
    cid = start_call()
    first = lambda reason: tool("get-eligible-offers", contact_id=cid, reason=reason).json()["offers"][0]
    assert "₹12600 (10% off)" in first("happy")["description"]
    assert first("happy")["details"].endswith("It works out to about ₹1036 a month.")  # from the reduced price
    assert "30 days later" in first("travelling")["details"]
    assert "It is free" in first("no_results")["details"]


def test_asking_for_a_discount_later_in_the_call(ch):
    """A member who first only wanted to hear about plans still gets the discount the gym allows."""
    add()
    cid = start_call()
    first = tool("get-eligible-offers", contact_id=cid, reason="other").json()
    assert first["offers"][0]["description"] == "Monthly for 30 days at ₹1800"
    assert "call this again with reason price" in first["say"]
    second = tool("get-eligible-offers", contact_id=cid, reason="price").json()
    assert second["offers"][1]["description"] == "Monthly for 30 days at ₹1620 (10% off)"
    assert "no bigger discount" in second["say"] and "again" not in second["say"]
    with SessionLocal() as db:  # the message after the call doesn't list Monthly at both prices
        assert followup.summary(db, db.get(Contact, cid)) == (
            "Here is what we can offer you: Monthly for 30 days at ₹1620 (10% off); "
            "Off-peak for 30 days at ₹999, off-peak hours only")
    assert tool("accept-offer", contact_id=cid, offer_id=second["offers"][1]["offer_id"]).json()["ok"]


def test_offer_from_another_call_is_refused(ch):
    add(), add(n=2)
    a = start_call(1)
    b = next(c.id for c in contacts() if c.member_id == 2)
    o = tool("get-eligible-offers", contact_id=a, reason="price").json()["offers"][0]
    assert tool("accept-offer", contact_id=b, offer_id=o["offer_id"]).json()["ok"] is False


def test_offers_come_from_the_members_own_gym(ch):
    add(n=1, gym=second_gym())  # on Pulse Fitness's cheapest plan, Off-peak Monthly at ₹1200
    campaign(who=OTHER)
    dispatcher.tick(Clock.now)
    offers = tool("get-eligible-offers", contact_id=contacts()[0].id, reason="price").json()["offers"]
    assert [o["description"] for o in offers] == ["Off-peak Monthly for 30 days at ₹1080 (10% off), off-peak hours only"]


# --- people who want to join ---
def add_new(days_ago=0, n=1, **kw):
    """Someone who asked about joining. The plan to offer them first is a plan for new members."""
    with SessionLocal() as db:
        plan = db.scalar(select(Plan).where(Plan.new_members_only))
        if not plan:
            plan = Plan(gym_id=1, name="First Month", price=1500, duration_days=30, new_members_only=True)
            db.add(plan)
            db.commit()
    add(-days_ago, n, **{"status": "new", "plan_id": plan.id, **kw})


def call_new(ch):
    campaign(segment="new")
    dispatcher.tick(Clock.now)
    assert ch.sent == [1]
    return contacts()[0].id


def test_someone_new_becomes_a_member_once_they_pay(ch):
    add_new()
    cid = call_new(ch)
    assert contacts()[0].purpose == "joining"
    got = tool("get-eligible-offers", contact_id=cid, reason="happy").json()
    assert [o["description"] for o in got["offers"]] == ["First Month for 30 days at ₹1500, first plan only"]
    assert "only for someone's first plan" in got["offers"][0]["details"]
    assert [p["description"].split(" for ")[0] for p in got["other_plans"]] == ["Off-peak", "Monthly", "Annual"]
    yes = got["offers"][0]["offer_id"]
    assert "once they pay ₹1500" in tool("accept-offer", contact_id=cid, offer_id=yes).json()["say"]
    numbers = lambda: [client.get("/api/stats", headers=OWNER).json()[k] for k in
                       ("members", "new_people", "said_yes", "awaiting_payment", "joined", "renewed")]
    assert numbers() == [0, 1, 1, 1, 0, 0] and why(purpose="joining") == "already_answered"
    m = client.post(f"/api/offers/{yes}/mark-paid", headers=OWNER).json()
    assert (m["status"], m["plan"], m["settled"]) == ("active", "First Month", None)
    assert expiry() == NOON.date() + timedelta(days=30) and why() == "not_due_yet"  # the next call is about renewing
    assert numbers() == [1, 0, 1, 0, 1, 0]


@pytest.mark.parametrize("reason,plans", [
    ("other", ["First Month"]), ("price", ["Off-peak", "First Month"]), ("no_results", [None, "First Month"]),
    ("no_time", ["First Month"]), ("travelling", ["First Month"])])  # there is no membership to freeze yet
def test_what_someone_new_is_offered(ch, reason, plans):
    add_new()
    cid = call_new(ch)
    tool("get-eligible-offers", contact_id=cid, reason=reason)
    with SessionLocal() as db:
        offers = db.scalars(select(models.Offer)).all()
        assert sorted(o.plan.name if o.plan else o.kind for o in offers) == sorted(p or "trainer_session" for p in plans)


def test_too_expensive_brings_up_the_plan_for_new_members(ch):
    add_new(n=2)
    add_new(plan_id=3, consent_voice=True)  # the owner picked Annual to offer first
    campaign(segment="new")
    dispatcher.tick(Clock.now)
    cid = next(c.id for c in contacts() if c.member_id == 1)
    offers = tool("get-eligible-offers", contact_id=cid, reason="price").json()["offers"]
    assert [o["description"] for o in offers] == ["First Month for 30 days at ₹1500, first plan only",
                                                  "Annual for 365 days at ₹12600 (10% off)"]


def test_members_are_never_offered_a_plan_for_new_members(ch):
    add_new(n=2), add()
    cid = start_call()
    for reason in ("price", "no_time", "travelling", "no_results", "happy", "other"):
        assert "First Month" not in tool("get-eligible-offers", contact_id=cid, reason=reason).text
    assert tool("accept-offer", contact_id=cid, offer_id="plan-4").json()["ok"] is False
    whatsapp("OFFERS"), whatsapp("OFFERS", n=2, mid="m2")
    assert "First Month" not in ch.replies[0] and "First Month for 30 days at ₹1500, first plan only" in ch.replies[1]


def test_after_their_first_plan_they_go_on_with_a_regular_one(ch):
    add_new(n=2), add(plan_id=4)
    got = tool("get-eligible-offers", contact_id=start_call(), reason="happy").json()
    assert [o["description"] for o in got["offers"]] == ["Monthly for 30 days at ₹1800"]
    assert got["say"].startswith("Their current plan was for new members only")


@pytest.mark.parametrize("kw,code", [
    ({}, "ok"), ({"days_ago": 7}, "ok"), ({"days_ago": 8}, "asked_too_long_ago"), ({"on_hold_reason": "x"}, "on_hold"),
    ({"consent_voice": False}, "no_voice_consent"), ({"status": "active"}, "already_joined")])
def test_rules_for_someone_new(kw, code):
    add_new(**kw)
    assert why(purpose="joining") == code


def test_someone_new_is_only_phoned_and_never_about_a_renewal():
    add_new(), add(n=2), add_new(9, n=3)
    names = lambda r, key: [x["name"] for x in r[key]]
    assert names(campaign(preview=True), "contacting") == ["M2"]  # "both" means both kinds of renewal
    assert names(campaign(segment="new", preview=True), "contacting") == ["M1"]
    assert campaign(segment="new", channel="whatsapp")["blocked"] == [{"member_id": 1, "name": "M1", "why": "calls_only"}]
    assert campaign(segment="new", channel="auto")["contacting"][0]["channel"] == "voice"
    assert why() == "not_a_member_yet"
    assert client.get("/api/members/1/can-contact", headers=OWNER).json()["voice"]["code"] == "ok"


def test_three_tries_for_someone_new(ch):
    add_new()
    for day in (0, 2, 4, 6):
        Clock.now = NOON + timedelta(days=day, minutes=day)
        client.post("/api/contacts", headers=OWNER, json={"member_id": 1})
        dispatcher.tick(Clock.now)
        for c in contacts():
            client.post("/webhooks/bolna", headers=BOLNA, json={"id": f"p-{c.id}", "status": "no-answer"})
    assert len(ch.sent) == 3 and why(purpose="joining") == "max_attempts_reached"


def test_joining_at_the_desk_stops_the_waiting_call(ch):
    add_new()
    campaign(segment="new")
    join = lambda **body: client.patch("/api/members/1", headers=OWNER, json={"status": "active", **body})
    assert join().status_code == 422  # without an end date they would look like a member whose plan is over
    assert join(plan_id=1, expiry_date="2027-01-22").json()["status"] == "active"
    dispatcher.tick(Clock.now)
    assert ch.sent == [] and contacts()[0].note == "already_joined"


def test_a_yes_settled_at_the_desk_is_not_waiting_for_payment(ch):
    add_new()
    cid = call_new(ch)
    offer = tool("get-eligible-offers", contact_id=cid, reason="happy").json()["offers"][0]["offer_id"]
    tool("accept-offer", contact_id=cid, offer_id=offer)
    waiting = lambda: len(client.get("/api/needs-attention", headers=OWNER).json()["awaiting_payment"])
    assert waiting() == client.get("/api/stats", headers=OWNER).json()["awaiting_payment"] == 1
    client.patch("/api/members/1", headers=OWNER, json={"status": "active", "expiry_date": "2027-01-22"})
    assert waiting() == client.get("/api/stats", headers=OWNER).json()["awaiting_payment"] == 0


def test_a_yes_that_became_a_no_is_not_waiting_for_payment(ch):
    add_new()
    cid = call_new(ch)
    offer = tool("get-eligible-offers", contact_id=cid, reason="happy").json()["offers"][0]["offer_id"]
    tool("accept-offer", contact_id=cid, offer_id=offer)
    client.post("/api/members/1/left", headers=OWNER)  # they never came
    assert client.get("/api/needs-attention", headers=OWNER).json()["awaiting_payment"] == []


def test_someone_new_can_say_no_and_ask_again_later(ch):
    add_new()
    m = client.post("/api/members/1/left", headers=OWNER).json()
    assert (m["status"], m["settled"]) == ("new", "declined") and why(purpose="joining") == "already_answered"
    client.patch("/api/members/1", headers=OWNER, json={"expiry_date": NOON.date().isoformat()})  # the same day
    cid = call_new(ch)
    tool("log-outcome", contact_id=cid, outcome="moved_away")
    m = client.get("/api/members/1", headers=OWNER).json()
    assert (m["status"], m["settled"]) == ("new", "moved_away")  # they were never a member, so they didn't leave


def test_someone_new_can_ask_for_a_later_call(ch):
    add_new()
    cid = call_new(ch)
    assert tool("log-outcome", contact_id=cid, outcome="callback", callback_date="2026-12-24").json()["ok"]
    finish(cid)
    Clock.now = datetime(2026, 12, 24, 4, 31)  # 10:01 the next morning
    dispatcher.tick(Clock.now)
    assert [c.purpose for c in contacts() if c.channel == "voice" and c.sent_at] == ["joining", "requested_callback"]


def test_message_after_a_call_with_someone_new(ch):
    add_new()
    finish(call_new(ch))
    assert ch.follow_ups == ["You asked about joining, and the front desk can answer anything else"]


def test_owner_adds_someone_who_wants_to_join():
    body = {"name": "Ananya Das", "phone": "+919812345678", "plan_id": 1, "consent_voice": True}
    add_person = lambda **kw: client.post("/api/members", headers=OWNER, json={**body, **kw})
    assert add_person().status_code == 422  # a member needs an end date
    m = add_person(status="new").json()
    assert (m["status"], m["expiry_date"]) == ("new", "2026-12-23")  # the day they asked
    assert add_person(status="new").status_code == 409
    assert add_person(status="new", phone="+919812345679", expiry_date="2026-12-20").json()["expiry_date"] == "2026-12-20"
    change = lambda **kw: client.patch("/api/plans/1", headers=OWNER, json=kw).json()["new_members_only"]
    assert change(new_members_only=True) is True and change(price=1700) is True and change(new_members_only=False) is False


# --- the WhatsApp message after a call ---
def finish(cid, **p):
    """Bolna reports the call finished, twice (it retries), and then the worker runs."""
    for _ in range(2):
        body = {"id": f"p-{cid}", "status": "completed", **p}
        assert client.post("/webhooks/bolna", headers=BOLNA, json=body).status_code == 200
    dispatcher.tick(Clock.now)
    dispatcher.tick(Clock.now)


def test_follow_up_lists_the_offers_after_the_call(ch):
    add()
    cid = start_call()
    tool("get-eligible-offers", contact_id=cid, reason="price")
    dispatcher.tick(Clock.now)
    assert ch.follow_ups == []  # not while they are still talking
    finish(cid)
    assert len(ch.follow_ups) == 1 and "999" in ch.follow_ups[0] and "1620" in ch.follow_ups[0]
    Clock.now += timedelta(hours=49)
    assert why() == "ok"  # it didn't use up one of the three attempts


def test_follow_up_confirms_what_they_accepted(ch):
    add()
    cid = start_call()
    offers = tool("get-eligible-offers", contact_id=cid, reason="price").json()["offers"]
    tool("accept-offer", contact_id=cid, offer_id=offers[1]["offer_id"])
    finish(cid)
    assert len(ch.follow_ups) == 1 and "1620" in ch.follow_ups[0] and "999" not in ch.follow_ups[0]


def test_a_late_declined_does_not_undo_a_yes(ch):
    add()
    cid = start_call()
    offer = tool("get-eligible-offers", contact_id=cid, reason="price").json()["offers"][0]
    tool("accept-offer", contact_id=cid, offer_id=offer["offer_id"])
    assert tool("log-outcome", contact_id=cid, outcome="declined").json()["ok"]
    with SessionLocal() as db:
        assert db.get(Member, 1).closed_reason == "awaiting_payment" and db.get(Contact, cid).outcome == "accepted"
    tool("log-outcome", contact_id=cid, outcome="do_not_contact")  # this one always counts
    assert why() == "opted_out"


@pytest.mark.parametrize("outcome", ["declined", "moved_away", "do_not_contact", "complaint", "wants_manager"])
def test_no_follow_up_after_a_no_or_a_problem(ch, outcome):
    add()
    cid = start_call()
    tool("log-outcome", contact_id=cid, outcome=outcome)
    finish(cid)
    assert ch.follow_ups == []


@pytest.mark.parametrize("member,update", [
    ({"consent_whatsapp": False}, {}),
    ({}, {"answered_by_voice_mail": True}),
    ({}, {"status": "no-answer"}),
    ({}, {"transcript": "user: don't call me again"})])
def test_no_follow_up_without_consent_or_an_answer(ch, member, update):
    add(**member)
    finish(start_call(), **update)
    assert ch.follow_ups == []


def test_late_follow_up_waits_for_the_morning(ch):
    add()
    cid = start_call()
    Clock.now = NOON + timedelta(hours=8)  # 20:00
    finish(cid)
    assert ch.follow_ups == []
    Clock.now = NOON + timedelta(hours=22, minutes=30)  # 10:30 the next day
    dispatcher.tick(Clock.now)
    assert len(ch.follow_ups) == 1


# --- signing in, and many gyms ---
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nonsense"}, {"Authorization": "Basic dTE6cGFzcw=="},
                                     signed_in(exp=int(time.time()) - 60), signed_in(key="someone-elses-secret-0123456789ab"),
                                     signed_in(aud="anon"), signed_in(sub=None)])
def test_sign_in_required(headers):
    assert client.get("/api/members", headers=headers).status_code == 401


def test_sign_in_survives_a_slightly_slow_server_clock():
    now = int(time.time())
    assert client.get("/api/me", headers=signed_in(iat=now + 5)).status_code == 200
    assert client.get("/api/me", headers=signed_in(iat=now + 300)).status_code == 401


def test_new_owner_sets_up_their_gym():
    new = signed_in("u3")
    assert client.get("/api/me", headers=new).json() == {
        "user": {"id": "u3", "email": "u3@gym.test"}, "gym": None, "role": None, "dry_run": True}
    assert client.get("/api/members", headers=new).json()["detail"] == "no_gym"
    assert client.post("/api/gym", headers=new, json={"name": "Pulse", "timezone": "Mars/Base"}).status_code == 422
    r = client.post("/api/gym", headers=new, json={"name": "Pulse Fitness"})
    assert r.status_code == 201 and r.json()["call_start_hour"] == 10
    assert client.post("/api/gym", headers=new, json={"name": "A second gym"}).status_code == 409
    plans = client.get("/api/plans", headers=new).json()
    assert [p["name"] for p in plans] == ["Off-peak Monthly", "New Member Monthly", "Monthly", "Quarterly", "Half-yearly",
                                          "Yearly"]
    assert [p["name"] for p in plans if p["new_members_only"]] == ["New Member Monthly"]
    for p in plans:  # each starts with an example description, short enough to save again and without a price
        assert "trainer" in p["description"] and "₹" not in p["description"]
        assert client.patch(f"/api/plans/{p['id']}", headers=new, json=p).json() == p
    assert client.post("/api/gym/sample-members", headers=new).json() == {"added": 9}
    assert client.post("/api/gym/sample-members", headers=new).status_code == 409
    people = client.get("/api/members", headers=new).json()
    assert [p["plan"] for p in people if p["status"] == "new"] == ["New Member Monthly"] * 2 and len(people) == 9
    assert client.get("/api/members", headers=OWNER).json() == []  # Iron Temple sees none of them


def test_gyms_never_see_each_others_data(ch):
    add(n=1)
    add(n=2, gym=second_gym())
    cid = start_call(1)
    offer = tool("get-eligible-offers", contact_id=cid, reason="price").json()["offers"][0]
    tool("accept-offer", contact_id=cid, offer_id=offer["offer_id"])
    camp = client.get("/api/campaigns", headers=OWNER).json()[0]["id"]

    assert [m["id"] for m in client.get("/api/members", headers=OTHER).json()] == [2]
    for method, url in [("GET", "/api/members/1"), ("PATCH", "/api/members/1"), ("GET", "/api/members/1/history"),
                        ("GET", "/api/members/1/can-contact"), ("POST", "/api/members/1/opt-out"),
                        ("POST", "/api/members/1/left"), ("POST", "/api/members/1/release-hold"),
                        ("GET", f"/api/campaigns/{camp}"), ("POST", f"/api/campaigns/{camp}/stop"),
                        ("POST", f"/api/offers/{offer['offer_id']}/mark-paid"), ("PATCH", "/api/plans/1")]:
        assert client.request(method, url, headers=OTHER, json={}).status_code == 404, url
    new = {"name": "x", "phone": "+919999999999", "plan_id": 1, "expiry_date": "2027-01-01"}  # gym 1's plan
    assert client.post("/api/members", headers=OTHER, json=new).status_code == 404
    assert client.post("/api/contacts", headers=OTHER, json={"member_id": 1}).status_code == 404
    assert client.get("/api/campaigns", headers=OTHER).json() == client.get("/api/calls", headers=OTHER).json() == []
    s = client.get("/api/stats", headers=OTHER).json()
    assert (s["members"], s["calls_made"], s["said_yes"], s["awaiting_payment"]) == (1, 0, 0, 0)
    assert client.get("/api/needs-attention", headers=OTHER).json()["awaiting_payment"] == []
    assert len(client.get("/api/needs-attention", headers=OWNER).json()["awaiting_payment"]) == 1
    assert why(1) == "renewal_already_settled"  # nothing OTHER tried changed gym 1's member


def test_opt_out_is_per_gym_unless_not_a_member_anywhere():
    gym2 = second_gym()
    add(n=1), add(n=2, gym=gym2, phone="+910000000001")  # the same person, a member of both gyms
    client.post("/api/members/1/opt-out", headers=OWNER)
    assert why(1) == "opted_out" and why(2) == "ok"
    whatsapp("STOP", phone="+919999900000")  # this number isn't a member anywhere
    add(n=3, phone="+919999900000"), add(n=4, gym=gym2, phone="+919999900000")
    assert why(3) == why(4) == "opted_out"
    assert client.get("/api/stats", headers=OWNER).json()["opted_out"] == 1


def test_reply_goes_to_the_gym_that_messaged_them(ch):
    gym2 = second_gym()
    add(n=1), add(n=2, gym=gym2, phone="+910000000001")
    campaign(who=OTHER, channel="whatsapp")
    dispatcher.tick(Clock.now)
    assert ch.sent == [2]
    whatsapp("STOP", phone="+910000000001")
    assert why(2) == "opted_out" and why(1) == "ok"


@pytest.mark.parametrize("platform_cap,expected", [(10, (3, 3)), (4, (3, 1))])
def test_call_limits_per_gym_and_for_the_whole_platform(ch, monkeypatch, platform_cap, expected):
    monkeypatch.setattr(settings, "max_concurrent_calls", platform_cap)  # all gyms share one Bolna account
    gym2 = second_gym()
    for n in range(1, 5):
        add(n=n), add(n=n + 10, gym=gym2)
    campaign(), campaign(who=OTHER)
    dispatcher.tick(Clock.now)
    on_the_line = lambda g: sum(c.gym_id == g and c.status == "sent" for c in contacts())
    assert (on_the_line(1), on_the_line(gym2)) == expected


def test_closed_or_busy_gyms_are_skipped_without_locking_anything(ch, monkeypatch):
    claimed, real_claim = [], dispatcher._claim
    monkeypatch.setattr(dispatcher, "_claim", lambda db, cid, now: claimed.append(cid) or real_claim(db, cid, now))
    for n in range(1, 6):
        add(n=n)
    Clock.now = NOON + timedelta(hours=9)  # 21:00 in India: the gym is closed for calls
    campaign()
    dispatcher.tick(Clock.now)
    assert claimed == []
    Clock.now = NOON + timedelta(days=1)  # Thursday noon
    dispatcher.tick(Clock.now)
    assert len(ch.sent) == len(claimed) == gym_limit()  # the rest wait for a free line


def test_each_gym_sets_its_own_rules():
    add()
    change = lambda **body: client.patch("/api/gym", headers=OWNER, json=body)
    assert change(call_start_hour=14).status_code == 200
    assert why() == "outside_contact_hours"  # noon is now too early for this gym
    for bad in ({"call_start_hour": 20}, {"max_concurrent_calls": 50}, {"timezone": "America"},
                {"allowed_weekdays": []}, {"allowed_weekdays": [7]}):
        assert change(**bad).status_code == 422, bad
    r = change(timezone="Europe/London", call_start_hour=9, call_end_hour=17, allowed_weekdays=[4, 0, 1, 2, 3])
    assert r.json()["allowed_weekdays"] == [0, 1, 2, 3, 4] and why() == "outside_contact_hours"  # 06:30 in London
    Clock.now = NOON + timedelta(hours=3)  # 09:30 in London
    assert why() == "ok"


def test_owner_adds_and_finds_members():
    body = {"name": "Asha Rao", "phone": "+919812345678", "plan_id": 1, "expiry_date": "2026-12-26", "consent_voice": True}
    r = client.post("/api/members", headers=OWNER, json=body)
    assert r.status_code == 201 and r.json()["plan"] == "Monthly" and r.json()["consent_voice"] is True
    assert client.post("/api/members", headers=OWNER, json=body).status_code == 409
    assert client.post("/api/members", headers=OWNER, json={**body, "phone": "98123"}).status_code == 422
    assert [m["name"] for m in client.get("/api/members?q=asha", headers=OWNER).json()] == ["Asha Rao"]
    assert client.get("/api/members?q=nobody", headers=OWNER).json() == []
    mid = r.json()["id"]
    assert client.get(f"/api/members/{mid}/can-contact", headers=OWNER).json()["voice"]["code"] == "ok"
    with SessionLocal() as db:
        event = db.scalar(select(models.ConsentEvent))
        assert (event.gym_id, event.event, event.channel) == (1, "consent_given", "voice")


def test_call_now_follows_the_same_rules(ch):
    add(), add(n=2, consent_voice=False)
    assert client.post("/api/contacts", headers=OWNER, json={"member_id": 1}).status_code == 202
    r = client.post("/api/contacts", headers=OWNER, json={"member_id": 2})
    assert r.status_code == 409 and r.json()["detail"] == {"blocked": "no_voice_consent"}
    dispatcher.tick(Clock.now)
    assert ch.sent == [1]
    recent = client.get("/api/calls", headers=OWNER).json()
    assert (recent[0]["member_name"], recent[0]["status"]) == ("M1", "sent")


# --- webhooks and security ---
def test_secrets_required():
    assert client.get("/api/members").status_code == 401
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
        c = Contact(id="c1", purpose="renewal")
        assert [registry._real[n].send_outreach(m, c) for n in policy.CHANNELS] == ["e", "w"]
    call, wa = seen.values()
    assert call["user_data"]["contact_id"] == "c1" and call["retry_config"] == {"enabled": False}
    assert call["user_data"]["gym_name"] == "Iron Temple"
    assert wa["type"] == "template" and wa["template"]["name"] == "renewal_reminder"
    # A variable the app doesn't send would be read out loud
    assert set(re.findall(r"{{(\w+)}}", (Path(__file__).parent.parent / "agent/prompt.md").read_text(encoding="utf-8"))) <= call["user_data"].keys()

    with SessionLocal() as db:
        m = db.get(Member, 1)
        c = Contact(id="c2", purpose="follow_up", transcript="You chose Monthly")
        send = registry._real["whatsapp"].send_outreach
        send(m, c)
        wa = list(seen.values())[1]["template"]
        assert wa["name"] == "call_followup"
        assert [p["text"] for p in wa["components"][0]["parameters"]] == ["M1", "Iron Temple", "You chose Monthly"]
        m.last_whatsapp_inbound_at = models.utcnow()  # they wrote to us today, so no template is needed
        send(m, c)
        assert "You chose Monthly. " in list(seen.values())[1]["text"]["body"].replace("\n", " ")
        m.status = "new"  # the agent must not talk about a plan they don't have
        registry._real["voice"].send_outreach(m, Contact(id="c3", purpose="joining"))
    about = list(seen.values())[0]["user_data"]
    assert (about["plan_name"], about["expiry_date"], about["call_purpose"]) == ("none", "none", "joining")


# --- production behaviour ---
def test_unpaid_offer_cannot_be_marked_paid(ch):
    add()
    o = tool("get-eligible-offers", contact_id=start_call(), reason="price").json()["offers"][0]
    assert client.post(f"/api/offers/{o['offer_id']}/mark-paid", headers=OWNER).status_code == 409


def test_desk_renewal_stops_queued_reminders(ch):
    add()
    campaign()
    r = client.patch("/api/members/1", headers=OWNER, json={"expiry_date": "2027-02-01"})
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
        events = db.scalars(select(models.ConsentEvent).order_by(models.ConsentEvent.id)).all()
        assert [(e.event, e.gym_id) for e in events] == [("opted_out", 1), ("opted_in", 1)]


def test_old_conversations_are_wiped_but_opt_out_stays():
    add()
    whatsapp("STOP")
    dispatcher.purge(datetime.now() + timedelta(days=settings.retention_days + 2))
    with SessionLocal() as db:
        assert db.scalar(select(models.InboundMessage)).text == "[deleted]"
    assert why() == "opted_out"


def test_production_refuses_unsafe_settings():
    bad = settings.model_copy(update={"dry_run": False, "supabase_url": ""}).problems()
    assert any("SUPABASE_URL" in p for p in bad) and any("BOLNA_API_KEY" in p for p in bad)
    good = settings.model_copy(update=dict(tool_secret="b" * 24, bolna_webhook_secret="c" * 24,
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
    assert len(ch.sent) == gym_limit()


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="needs Postgres")
def test_two_campaigns_racing_contact_a_member_once(ch, monkeypatch):
    monkeypatch.setattr(dispatcher, "_lock", contextlib.nullcontext())
    for n in range(1, 21):
        add(n=n)
    campaign(channel="whatsapp"), campaign(channel="whatsapp")
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: dispatcher.tick(Clock.now), range(16)))
    assert sorted(ch.sent) == list(range(1, 21))


# --- dashboard and website ---
def test_dashboard_numbers_follow_a_call(ch):
    add(), add(n=2)
    cid = start_call()
    assert [c["total"] for c in client.get("/api/campaigns", headers=OWNER).json()] == [2]
    offer = tool("get-eligible-offers", contact_id=cid, reason="price").json()["offers"][0]
    tool("accept-offer", contact_id=cid, offer_id=offer["offer_id"])
    s = client.get("/api/stats", headers=OWNER).json()
    assert (s["members"], s["calls_made"], s["said_yes"], s["awaiting_payment"], s["renewed"]) == (2, 2, 1, 1, 0)
    client.post(f"/api/offers/{offer['offer_id']}/mark-paid", headers=OWNER)
    s = client.get("/api/stats", headers=OWNER).json()
    assert (s["said_yes"], s["awaiting_payment"], s["renewed"]) == (1, 0, 1)


def test_website_is_served_without_hiding_the_api(tmp_path, monkeypatch):
    web = tmp_path / "dist"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<div id=root></div>")
    (web / "assets" / "app-1a2b.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("not for the web")
    monkeypatch.setattr(main, "WEB", web.resolve())
    for page in ("/", "/login", "/app/members/3", "/%2e%2e/secret.txt"):
        r = client.get(page)
        assert r.status_code == 200 and "root" in r.text, page
    r = client.get("/assets/app-1a2b.js")
    assert "console" in r.text and "immutable" in r.headers["cache-control"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/not-a-thing").status_code == 404
    assert client.get("/api/stats").status_code == 401
    assert client.get("/api/config").json() == {"supabase_url": "https://test.supabase.co", "supabase_anon_key": "anon-key"}
    monkeypatch.setattr(main, "WEB", tmp_path / "missing")
    assert client.get("/").status_code == 503


# ------------------------------------------------------------ live updates (WebSocket)
@contextlib.contextmanager
def dashboard(who=OWNER):
    with client.websocket_connect("/api/live") as ws:
        ws.send_text(who["Authorization"].removeprefix("Bearer "))
        assert ws.receive_text() == "ready"
        yield ws


def test_open_page_hears_about_a_call_the_moment_it_changes(ch):
    add()
    cid = start_call()
    with dashboard() as ws:
        r = client.post("/webhooks/bolna", headers=BOLNA, json={"id": f"p-{cid}", "status": "in-progress"})
        assert r.status_code == 200 and contacts()[0].status == "in_progress"
        assert ws.receive_text() == "changed"


def test_open_page_hears_the_worker_thread(ch):
    add()
    campaign()
    with dashboard() as ws, ThreadPoolExecutor(1) as other_thread:
        other_thread.submit(dispatcher.tick, Clock.now).result()
        assert ws.receive_text() == "changed" and contacts()[0].status == "sent"


def test_open_page_hears_nothing_about_another_gym(monkeypatch):
    second_gym()
    told = []
    real = updates.tell
    monkeypatch.setattr(updates, "tell", lambda gym_id: (told.append(gym_id), real(gym_id)))
    with dashboard(OTHER) as theirs:
        add()  # a member of gym 1
        add(n=2, gym=2)
        assert theirs.receive_text() == "changed" and told == [1, 2]
        assert [gym for gym, _ in updates._pages.values()] == [2]
        updates.tell(1)
        time.sleep(updates.BUNDLE_SECONDS + 0.2)
        assert not any(wake.is_set() for wake in updates._pages)  # gym 1's news never reached this page
    assert not updates._pages  # a closed page is forgotten


def test_many_changes_are_told_once():
    with dashboard() as ws:
        for _ in range(20):
            updates.tell(1)
        assert ws.receive_text() == "changed"
        time.sleep(updates.BUNDLE_SECONDS + 0.2)
        assert not any(wake.is_set() for wake in updates._pages)


@pytest.mark.parametrize("token", ["", "nonsense", signed_in("u1", exp=1)["Authorization"][7:],
                                   signed_in("nobody")["Authorization"][7:]])
def test_live_updates_need_a_signed_in_owner_with_a_gym(token):
    with client.websocket_connect("/api/live") as ws:
        ws.send_text(token)
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
    assert e.value.code == 4401 and not updates._pages


def test_nothing_is_told_when_a_save_is_undone(monkeypatch):
    told = []
    monkeypatch.setattr(updates, "tell", told.append)
    with SessionLocal() as db:
        db.add(Plan(gym_id=1, name="x", price=1, duration_days=1))
        db.flush()
        db.rollback()
        db.commit()
    assert told == []


def test_a_save_in_two_steps_is_told_only_at_the_end(monkeypatch):
    told = []
    monkeypatch.setattr(updates, "tell", told.append)
    for undo_step in (False, True):
        with SessionLocal() as db:
            db.add(Plan(gym_id=1, name="x", price=1, duration_days=1))
            db.flush()
            with contextlib.suppress(ValueError), db.begin_nested():
                db.add(Plan(gym_id=1, name="y", price=1, duration_days=1))
                db.flush()
                if undo_step:
                    raise ValueError
            assert told == []
            db.commit()
        assert told == [1]
        told.clear()
