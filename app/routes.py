import json
import logging
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import calls, inbound, optout, policy, security
from .config import settings
from .dispatcher import enqueue
from .models import (Campaign, Contact, InboundMessage, Member, Offer, Plan, SessionLocal, Suppression, locked,
                     new_id, utcnow)
from .offers import accept, mark_paid, offers_for


log = logging.getLogger("tools")


def get_db():
    with SessionLocal() as db:
        yield db


def find(db: Session, model, key):
    row = db.get(model, key)
    if not row:
        raise HTTPException(404, f"{model.__name__} not found")
    return row


# ---------------------------------------------------------------- owner's app
owner = APIRouter(dependencies=[Depends(security.admin)], tags=["owner"])
ChannelChoice = Literal["auto", "voice", "whatsapp"]


class NewMember(BaseModel):
    name: str
    phone: str = Field(pattern=r"^\+[1-9]\d{7,14}$", examples=["+919876543210"])
    plan_id: int
    expiry_date: date
    visits_last_30_days: int = 0
    language: str = "hinglish"
    consent_voice: bool = False
    consent_whatsapp: bool = False


class MemberChange(BaseModel):
    name: str | None = None
    plan_id: int | None = None
    expiry_date: date | None = None
    visits_last_30_days: int | None = Field(None, ge=0)
    language: str | None = None
    status: Literal["active", "left"] | None = None
    consent_voice: bool | None = None
    consent_whatsapp: bool | None = None


class NewPlan(BaseModel):
    name: str
    price: int = Field(ge=0)
    duration_days: int = Field(ge=1)
    off_peak: bool = False
    max_discount_pct: int = Field(0, ge=0, le=100)


class NewCampaign(BaseModel):
    name: str
    channel: ChannelChoice = "voice"
    segment: Literal["expiring", "expired", "both"] = "both"
    runs_for_days: int = Field(3, ge=1, le=14)
    preview: bool = True


class SingleContact(BaseModel):
    member_id: int
    channel: ChannelChoice = "voice"


def member_view(db: Session, m: Member) -> dict:
    return {"id": m.id, "name": m.name, "phone": m.phone, "plan": m.plan.name, "expiry_date": m.expiry_date,
            "status": m.status, "opted_out": policy.is_suppressed(db, m.phone), "on_hold": m.on_hold_reason,
            "settled": m.closed_reason if m.closed_for_expiry == m.expiry_date else None}


def contact_view(c: Contact) -> dict:
    return {k: getattr(c, k) for k in ("id", "member_id", "channel", "purpose", "status", "note", "sent_at",
                                       "not_before", "reason", "outcome", "transcript")}


def pick_channel(db: Session, m: Member, choice: str, now: datetime) -> tuple[str, policy.Decision]:
    options = policy.CHANNELS if choice == "auto" else (choice,)
    results = [(ch, policy.check(db, m, ch, "renewal", now)) for ch in options]
    return next((r for r in results if r[1].allowed or r[1].wait), results[0])


@owner.post("/members", status_code=201)
def add_member(body: NewMember, db: Session = Depends(get_db)):
    find(db, Plan, body.plan_id)
    if db.scalar(select(Member).where(Member.phone == body.phone)):
        raise HTTPException(409, "A member with this phone already exists")
    m = Member(**body.model_dump())
    db.add(m)
    for ch in policy.CHANNELS:
        if getattr(m, f"consent_{ch}"):
            optout.record(db, m.phone, "consent_given", ch, "owner")
    db.commit()
    return member_view(db, m)


@owner.get("/members")
def list_members(limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    q = select(Member).order_by(Member.expiry_date, Member.id).limit(limit).offset(offset)
    return [member_view(db, m) for m in db.scalars(q)]


@owner.patch("/members/{member_id}")
def change_member(member_id: int, body: MemberChange, db: Session = Depends(get_db)):
    """Use this when someone renews at the desk: a new expiry_date stops the reminders."""
    m, changes = find(db, Member, member_id), body.model_dump(exclude_none=True)
    if "plan_id" in changes:
        find(db, Plan, changes["plan_id"])
    for field, value in changes.items():
        if field.startswith("consent_"):
            optout.set_consent(db, m, field.removeprefix("consent_"), value, "owner")
        else:
            setattr(m, field, value)
    if m.status == "left":
        optout.cancel_queued(db, m.id, "member_left")
    db.commit()
    db.refresh(m)
    return member_view(db, m)


@owner.get("/plans")
def list_plans(db: Session = Depends(get_db)):
    return db.scalars(select(Plan).order_by(Plan.price)).all()


@owner.post("/plans", status_code=201)
def add_plan(body: NewPlan, db: Session = Depends(get_db)):
    p = Plan(**body.model_dump())
    db.add(p)
    db.commit()
    return p


@owner.post("/offers/{offer_id}/mark-paid")
def offer_paid(offer_id: str, db: Session = Depends(get_db)):
    """The plan only starts once the gym has the money."""
    offer = db.scalar(select(Offer).where(Offer.id == offer_id).with_for_update())
    if not offer:
        raise HTTPException(404, "Offer not found")
    if problem := mark_paid(db, offer, utcnow()):
        raise HTTPException(409, problem)
    m = db.get(Member, offer.member_id)
    db.commit()
    db.refresh(m)
    return member_view(db, m)


@owner.get("/members/{member_id}/can-contact")
def can_contact(member_id: int, db: Session = Depends(get_db)):
    m, now = find(db, Member, member_id), utcnow()
    return {ch: policy.check(db, m, ch, "renewal", now) for ch in policy.CHANNELS}


@owner.get("/members/{member_id}/history")
def history(member_id: int, db: Session = Depends(get_db)):
    return [contact_view(c) for c in db.scalars(
        select(Contact).where(Contact.member_id == member_id).order_by(Contact.created_at.desc()).limit(100))]


@owner.post("/members/{member_id}/opt-out")
def owner_opt_out(member_id: int, db: Session = Depends(get_db)):
    m = find(db, Member, member_id)
    optout.opt_out(db, m, "owner")
    db.commit()
    return member_view(db, m)


@owner.post("/members/{member_id}/left")
def member_left(member_id: int, db: Session = Depends(get_db)):
    m = find(db, Member, member_id)
    m.status = "left"
    optout.cancel_queued(db, m.id, "member_left")
    db.commit()
    return member_view(db, m)


@owner.post("/members/{member_id}/release-hold")
def release_hold(member_id: int, db: Session = Depends(get_db)):
    m = find(db, Member, member_id)
    m.on_hold_reason = None
    db.commit()
    return member_view(db, m)


@owner.post("/campaigns")
def create_campaign(body: NewCampaign, db: Session = Depends(get_db)):
    now = utcnow()
    today = policy.local(now).date()
    start = today if body.segment == "expiring" else today - timedelta(days=settings.days_after_expiry)
    end = today - timedelta(days=1) if body.segment == "expired" else today + timedelta(days=settings.days_before_expiry)
    members = db.scalars(select(Member).where(Member.expiry_date.between(start, end)).order_by(Member.expiry_date)).all()

    campaign = Campaign(id=new_id(), name=body.name, channel=body.channel, ends_at=now + timedelta(days=body.runs_for_days))
    if not body.preview:
        db.add(campaign)
        db.flush()
    contacting, blocked = [], []
    for m in members:
        ch, d = pick_channel(db, m, body.channel, now)
        if not (d.allowed or d.wait):
            blocked.append({"member_id": m.id, "name": m.name, "why": d.code})
            continue
        contacting.append({"member_id": m.id, "name": m.name, "channel": ch, "waiting_for": d.code if d.wait else None})
        if not body.preview:
            enqueue(db, m, ch, "renewal", campaign_id=campaign.id, not_after=campaign.ends_at)
    db.commit()
    return {"campaign_id": None if body.preview else campaign.id, "preview": body.preview,
            "contacting": contacting, "blocked": blocked}


@owner.get("/campaigns/{campaign_id}")
def campaign_status(campaign_id: str, db: Session = Depends(get_db)):
    c = find(db, Campaign, campaign_id)
    rows = db.scalars(select(Contact).where(Contact.campaign_id == c.id)).all()
    count = lambda field: {v: sum(getattr(r, field) == v for r in rows) for v in {getattr(r, field) for r in rows} if v}
    return {"name": c.name, "ends_at": c.ends_at, "status": count("status"), "outcomes": count("outcome"),
            "contacts": [contact_view(r) for r in rows]}


@owner.post("/campaigns/{campaign_id}/stop")
def stop_campaign(campaign_id: str, db: Session = Depends(get_db)):
    find(db, Campaign, campaign_id)
    n = db.execute(update(Contact).where(Contact.campaign_id == campaign_id, Contact.status == "queued")
                   .values(status="skipped", note="campaign_stopped")).rowcount
    db.commit()
    return {"cancelled": n}


@owner.post("/contacts", status_code=202)
def contact_one(body: SingleContact, db: Session = Depends(get_db)):
    """One member, same rules as a campaign. Use this for demos."""
    m, now = find(db, Member, body.member_id), utcnow()
    ch, d = pick_channel(db, m, body.channel, now)
    if not d.allowed:
        raise HTTPException(409, {"blocked": d.code})
    c = enqueue(db, m, ch, "renewal", not_after=now + timedelta(hours=1))
    db.commit()
    return contact_view(c)


@owner.get("/stats")
def stats(db: Session = Depends(get_db)):
    """Numbers for the dashboard's home screen."""
    rows = db.execute(select(Contact.channel, Contact.status, Contact.outcome)).all()
    reached = [r for r in rows if r.status not in policy.NOT_COUNTED]
    return {
        "members": db.scalar(select(func.count(Member.id))),
        "queued": sum(r.status == "queued" for r in rows),
        "calls_made": sum(r.channel == "voice" for r in reached),
        "calls_answered": sum(r.channel == "voice" and r.status == "completed" for r in rows),
        "messages_sent": sum(r.channel == "whatsapp" for r in reached),
        "said_yes": sum(r.outcome in ("accepted", "frozen", "trainer_session", "renewed") for r in rows),
        "renewed": sum(r.outcome == "renewed" for r in rows),
        "awaiting_payment": db.scalar(select(func.count(Offer.id)).where(
            Offer.kind == "plan", Offer.accepted_at.is_not(None), Offer.paid_at.is_(None))),
        "on_hold": db.scalar(select(func.count(Member.id)).where(Member.on_hold_reason.is_not(None))),
        "opted_out": db.scalar(select(func.count(Suppression.phone))),
    }


@owner.get("/campaigns")
def list_campaigns(db: Session = Depends(get_db)):
    out = []
    for c in db.scalars(select(Campaign).order_by(Campaign.created_at.desc()).limit(50)):
        rows = db.execute(select(Contact.status, Contact.outcome).where(Contact.campaign_id == c.id)).all()
        out.append({"id": c.id, "name": c.name, "channel": c.channel, "created_at": c.created_at,
                    "ends_at": c.ends_at, "total": len(rows),
                    "queued": sum(r.status == "queued" for r in rows),
                    "completed": sum(r.status == "completed" for r in rows),
                    "said_yes": sum(r.outcome in ("accepted", "frozen", "trainer_session", "renewed") for r in rows)})
    return out


@owner.get("/needs-attention")
def needs_attention(db: Session = Depends(get_db)):
    held = db.scalars(select(Member).where(Member.on_hold_reason.is_not(None))).all()
    recent = db.scalars(select(InboundMessage).order_by(InboundMessage.id.desc()).limit(50)).all()
    unpaid = db.scalars(select(Offer).where(Offer.kind == "plan", Offer.accepted_at.is_not(None), Offer.paid_at.is_(None))).all()
    return {"on_hold": [member_view(db, m) for m in held],
            "awaiting_payment": [{"offer_id": o.id, "member_id": o.member_id, "offer": o.description, "amount": o.final_price} for o in unpaid],
            "recent_messages": [{"channel": i.channel, "member_id": i.member_id, "text": i.text, "at": i.created_at} for i in recent]}


# ------------------------------------------------ functions Bolna calls mid-call
tools = APIRouter(prefix="/tools", dependencies=[Depends(security.tool)], tags=["agent tools"])


class OffersIn(BaseModel):
    contact_id: str
    reason: Literal["price", "no_time", "travelling", "no_results", "happy", "other"]


class AcceptIn(BaseModel):
    contact_id: str
    offer_id: str


class OutcomeIn(BaseModel):
    contact_id: str
    outcome: Literal["declined", "moved_away", "callback", "complaint", "wants_manager", "do_not_contact", "undecided"]
    reason: str | None = None
    callback_date: str | None = None


def current_call(db: Session, contact_id: str) -> Contact:
    c = db.scalar(locked(select(Contact).where(Contact.id == contact_id)))
    if not c:
        log.warning("tool call with unknown contact_id %r", contact_id)
        raise HTTPException(404, "Contact not found")
    if c.channel != "voice" or not c.sent_at or utcnow() - c.sent_at > timedelta(hours=1):
        raise HTTPException(409, "This call is no longer active")
    return c


@tools.post("/get-eligible-offers")
def get_eligible_offers(body: OffersIn, db: Session = Depends(get_db)):
    c = current_call(db, body.contact_id)
    if policy.is_suppressed(db, c.member.phone):
        return {"offers": [], "say": "They opted out. Do not offer anything. Say goodbye."}
    c.reason = body.reason
    offers = offers_for(db, c, body.reason, utcnow())
    db.commit()
    return {"offers": [{"offer_id": o.id, "description": o.description} for o in offers],
            "say": "Offer the first one. Mention the second only if they refuse the first."}


@tools.post("/accept-offer")
def accept_offer(body: AcceptIn, db: Session = Depends(get_db)):
    c, now = current_call(db, body.contact_id), utcnow()
    offer = db.scalar(select(Offer).where(Offer.id == body.offer_id, Offer.contact_id == c.id).with_for_update())
    if not offer or offer.expires_at < now:
        return {"ok": False, "say": "That offer isn't valid. Fetch the offers again."}
    if offer.accepted_at:
        return {"ok": True, "say": "This was already confirmed."}
    if db.scalar(select(func.count(Offer.id)).where(Offer.contact_id == c.id, Offer.accepted_at.is_not(None))):
        return {"ok": False, "say": "Another offer was already accepted on this call."}
    result = accept(db, offer, now)
    c.outcome = {"plan": "accepted", "freeze": "frozen", "trainer_session": "trainer_session"}[offer.kind]
    db.commit()
    return {"ok": True, "say": result}


@tools.post("/log-outcome")
def log_outcome(body: OutcomeIn, db: Session = Depends(get_db)):
    c = current_call(db, body.contact_id)
    m, say = c.member, "Saved. Thank them and end the call."
    if body.outcome == "do_not_contact":
        optout.opt_out(db, m, "voice")
        say = "Tell them they won't be contacted again, then end the call."
    elif body.outcome in ("declined", "moved_away"):
        optout.close_renewal(db, m, body.outcome)
        if body.outcome == "moved_away":
            m.status = "left"
    elif body.outcome == "complaint":
        optout.hold(db, m, f"Complaint on call: {body.reason or 'see transcript'}")
        say = "Apologise, say the manager will look at this personally, then end the call."
    elif body.outcome == "wants_manager":
        # A person should reply before the agent calls again; "Release hold" on the dashboard undoes this
        optout.hold(db, m, f"Wants the manager to call: {body.reason or 'see transcript'}")
        say = "Say the manager will call them back, thank them, then end the call."
    elif body.outcome == "callback":
        today = policy.local(utcnow()).date()
        try:
            day = date.fromisoformat(body.callback_date or "")
        except ValueError:
            return {"ok": False, "say": "Ask which day suits them, then send callback_date as YYYY-MM-DD."}
        if not today < day <= today + timedelta(days=30):
            return {"ok": False, "say": "Ask for a day from tomorrow up to 30 days ahead."}
        local_start = datetime(day.year, day.month, day.day, settings.call_start_hour, tzinfo=ZoneInfo(settings.timezone))
        when = local_start.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
        if inbound.request_callback(db, m, when) != "ok":
            return {"ok": False, "say": "We can't schedule another call. Tell them they can message or visit the gym."}
        say = f"Confirm we'll call on {day:%d %B}, then end the call."
    if c.outcome not in ("accepted", "frozen", "trainer_session"):
        c.outcome = body.outcome
    c.reason = body.reason or c.reason
    db.commit()
    return {"ok": True, "say": say}


# ------------------------------------------------------------------- webhooks
hooks = APIRouter(prefix="/webhooks", tags=["webhooks"])

@hooks.post("/bolna", dependencies=[Depends(security.bolna)])
def bolna_webhook(p: dict, db: Session = Depends(get_db)):
    known = calls.apply_update(db, p)
    db.commit()
    return {"ok": True} if known else {"ignored": True}


@hooks.get("/whatsapp", response_class=PlainTextResponse)
def whatsapp_verify(token: str = Query("", alias="hub.verify_token"), challenge: str = Query("", alias="hub.challenge")):
    security.matches(token, settings.whatsapp_verify_token)
    return challenge


@hooks.post("/whatsapp")
async def whatsapp_webhook(request: Request, x_hub_signature_256: str | None = Header(None)):
    body = await request.body()
    security.whatsapp_signature(body, x_hub_signature_256)

    def work():
        for entry in json.loads(body).get("entry", []):
            for change in entry.get("changes", []):
                for msg in change.get("value", {}).get("messages", []):
                    text = (msg.get("text") or {}).get("body") or (msg.get("button") or {}).get("text") \
                        or f"[{msg.get('type')}]"
                    phone = "+" + msg["from"]
                    with SessionLocal() as db:
                        m = db.scalar(select(Member).where(Member.phone == phone))
                        inbound.handle(db, "whatsapp", msg["id"], m, text, phone)

    await run_in_threadpool(work)
    return {"ok": True}
