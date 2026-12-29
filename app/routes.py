import json
import logging
import re
from collections import Counter
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, available_timezones

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from pydantic import AfterValidator, BaseModel, Field, field_validator
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from . import calls, errors, gyms, inbound, optout, policy, security
from .channels import sarvam
from .config import settings
from .dispatcher import LIVE, enqueue, live_calls
from .models import (Campaign, Contact, Gym, GymOwner, InboundMessage, Member, Offer, Plan, SessionLocal, Suppression,
                     locked, new_id, utcnow)
from .offers import accept, describe, explain, explain_offer, mark_paid, offer_for_plan, offers_for, other_plans

log = logging.getLogger("tools")
EMAIL = re.compile(r"[^@\s]+@([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]", re.I)  # "name@f" is not one
SAID_YES = ("accepted", "renewed", "joined")


def get_db():
    with SessionLocal() as db:
        yield db


# ---------------------------------------------------------------- owner's app
owner = APIRouter(prefix="/api", tags=["owner"])
ChannelChoice = Literal["auto", "voice", "whatsapp"]


def current_gym(user: security.User = Depends(security.owner), db: Session = Depends(get_db)) -> Gym:
    """The gym of whoever is signed in. Every owner endpoint filters by it."""
    link = db.get(GymOwner, user.id)
    if not link:
        raise HTTPException(403, "Set up your gym first.")  # signed up, but hasn't created it yet
    return db.get(Gym, link.gym_id)


def find(db: Session, model, key, gym: Gym):
    """Another gym's row looks exactly like a missing one."""
    row = db.get(model, key)
    if not row or row.gym_id != gym.id:
        raise HTTPException(404, f"We couldn't find that {model.__name__.lower()}.")
    return row


@lru_cache
def _timezones() -> frozenset[str]:
    return frozenset(available_timezones())


def _real_timezone(v: str) -> str:
    if v not in _timezones():
        raise ValueError("Choose a timezone from the list, such as Asia/Kolkata.")
    return v


def _phone(v: str) -> str:
    """Every number is kept as +919876543210. Ten digits, with or without 0 or 91 in front, are an Indian number."""
    # The \u codes are long dashes, and invisible characters that come along when a number is copied from WhatsApp
    v = re.sub(r"[\s().\-\u200b-\u2015\u202a-\u202e\u2066-\u2069]", "", v)
    v = re.sub("^00", "+", v)
    if indian := re.fullmatch(r"(?:\+?91|0)?([1-9][0-9]{9})", v):
        return f"+91{indian[1]}"
    if not re.fullmatch(r"\+(?!91)[1-9][0-9]{7,14}", v):
        raise ValueError("Enter a 10-digit mobile number, such as 98765 43210. For another country, start with + and "
                         "the country code.")
    return v


def _full_year(v: date) -> date:
    if not 2000 <= v.year < 2200:  # typing 26 into a browser's date box gives the year 0026
        raise ValueError("Check the end date, and write the year in full, such as 2027.")
    return v


Timezone = Annotated[str, AfterValidator(_real_timezone)]
Phone = Annotated[str, AfterValidator(_phone)]
Day = Annotated[date, AfterValidator(_full_year)]


class NewGym(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    timezone: Timezone = "Asia/Kolkata"


class GymChange(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=80)
    timezone: Timezone | None = None
    call_start_hour: int | None = Field(None, ge=0, le=23)
    call_end_hour: int | None = Field(None, ge=1, le=24)
    allowed_weekdays: list[int] | None = None
    days_before_expiry: int | None = Field(None, ge=0, le=60)
    days_after_expiry: int | None = Field(None, ge=0, le=60)
    min_gap_hours: int | None = Field(None, ge=0, le=720)
    max_attempts: int | None = Field(None, ge=1, le=10)
    max_callbacks: int | None = Field(None, ge=0, le=10)
    max_concurrent_calls: int | None = Field(None, ge=1)

    @field_validator("allowed_weekdays")
    @classmethod
    def weekdays(cls, v: list[int] | None) -> list[int] | None:
        if v is not None and not (v and all(0 <= d <= 6 for d in v)):
            raise ValueError("Pick at least one day.")  # 0 is Monday and 6 is Sunday
        return v


class NewMember(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: Phone = Field(examples=["+919876543210"])
    plan_id: int  # for someone new: the plan to offer them first
    status: Literal["active", "new"] = "active"  # new: they asked about joining
    expiry_date: Day | None = None  # for someone new: the day they asked, today if left out
    visits_last_30_days: int = Field(0, ge=0, le=60)
    language: str = "english"
    consent_voice: bool = False
    consent_whatsapp: bool = False


class MemberChange(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    plan_id: int | None = None
    expiry_date: Day | None = None
    visits_last_30_days: int | None = Field(None, ge=0, le=60)
    language: str | None = None
    status: Literal["active", "left"] | None = None
    consent_voice: bool | None = None
    consent_whatsapp: bool | None = None


class NewPlan(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    price: int = Field(ge=0, le=10_000_000)
    duration_days: int = Field(ge=1, le=36_500)  # a lifetime plan is 100 years
    off_peak: bool = False
    max_discount_pct: int = Field(0, ge=0, le=100)
    description: str = Field("", max_length=600)  # read out on calls, so it has to stay short


class PlanChange(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=80)
    price: int | None = Field(None, ge=0, le=10_000_000)
    duration_days: int | None = Field(None, ge=1, le=36_500)
    off_peak: bool | None = None
    max_discount_pct: int | None = Field(None, ge=0, le=100)
    description: str | None = Field(None, max_length=600)


class NewCampaign(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    channel: ChannelChoice = "voice"
    segment: Literal["expiring", "expired", "both", "new"] = "both"  # both: expiring and expired
    runs_for_days: int = Field(3, ge=1, le=14)
    preview: bool = True


class SingleContact(BaseModel):
    member_id: int
    channel: ChannelChoice = "voice"


def gym_view(g: Gym) -> dict:
    return {"id": g.id, "name": g.name, "timezone": g.timezone, "call_start_hour": g.call_start_hour,
            "call_end_hour": g.call_end_hour, "allowed_weekdays": sorted(g.weekdays),
            "days_before_expiry": g.days_before_expiry, "days_after_expiry": g.days_after_expiry,
            "min_gap_hours": g.min_gap_hours, "max_attempts": g.max_attempts, "max_callbacks": g.max_callbacks,
            "max_concurrent_calls": g.max_concurrent_calls, "platform_max_concurrent_calls": settings.max_concurrent_calls}


def member_view(db: Session, m: Member, opted_out: bool | None = None) -> dict:
    return {"id": m.id, "name": m.name, "phone": m.phone, "plan_id": m.plan_id, "plan": m.plan.name,
            "expiry_date": m.expiry_date, "visits_last_30_days": m.visits_last_30_days, "language": m.language,
            "status": m.status, "consent_voice": m.consent_voice, "consent_whatsapp": m.consent_whatsapp,
            "opted_out": policy.is_suppressed(db, m.gym_id, m.phone) if opted_out is None else opted_out, "on_hold": m.on_hold_reason,
            "settled": m.closed_reason if m.closed_for_expiry == m.expiry_date else None}


def contact_view(c: Contact) -> dict:
    return {k: getattr(c, k) for k in ("id", "member_id", "channel", "purpose", "status", "note", "created_at",
                                       "sent_at", "not_before", "reason", "outcome", "transcript")}


def plan_view(p: Plan) -> dict:
    return {k: getattr(p, k) for k in ("id", "name", "price", "duration_days", "off_peak", "max_discount_pct",
                                       "description")}


def unpaid_offers(gym: Gym):
    """Plans people said yes to that still wait for the money. Not if the plan was set at the desk since, or they
    have said no since."""
    return (select(Offer, Member.name).join(Member, Member.id == Offer.member_id)
            .join(Contact, Contact.id == Offer.contact_id)
            .where(Offer.gym_id == gym.id, Offer.accepted_at.is_not(None), Offer.paid_at.is_(None),
                   Member.expiry_date == Contact.for_expiry,
                   func.coalesce(Member.closed_reason, "").not_in(("declined", "moved_away"))))


def pick_channel(db: Session, m: Member, choice: str, now: datetime) -> tuple[str, policy.Decision]:
    options = policy.CHANNELS if choice == "auto" else (choice,)
    results = [(ch, policy.check(db, m, ch, policy.outreach_purpose(m), now)) for ch in options]
    return next((r for r in results if r[1].allowed or r[1].wait), results[0])


# --- signing in and setting up a gym
@owner.get("/config")
def public_config():
    """What the website needs before anyone signs in. Both values are public by design."""
    return {"supabase_url": settings.supabase_url, "supabase_anon_key": settings.supabase_anon_key}


@owner.get("/me")
def me(user: security.User = Depends(security.owner), db: Session = Depends(get_db)):
    link = db.get(GymOwner, user.id)
    return {"user": {"id": user.id, "email": user.email},
            "gym": gym_view(db.get(Gym, link.gym_id)) if link else None, "role": link.role if link else None,
            "dry_run": settings.dry_run}  # the website shows a "practice mode" banner


@owner.post("/gym", status_code=201)
def create_gym(body: NewGym, user: security.User = Depends(security.owner), db: Session = Depends(get_db)):
    """Right after sign-up: the new owner names their gym. It starts with a set of plans."""
    if db.get(GymOwner, user.id):
        raise HTTPException(409, "You already have a gym. Refresh the page to open it.")
    if not EMAIL.fullmatch(user.email):  # the website checks this too, but an account can be made without it
        raise HTTPException(403, "Your account's email address isn't complete. Sign out, then create an account with your "
                                 "real email.")
    gym = gyms.create_gym(db, user.id, user.email, body.name, timezone=body.timezone)
    db.commit()
    return gym_view(gym)


@owner.get("/gym")
def get_gym(gym: Gym = Depends(current_gym)):
    return gym_view(gym)


@owner.patch("/gym")
def change_gym(body: GymChange, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    changes = body.model_dump(exclude_none=True)
    if "allowed_weekdays" in changes:
        changes["allowed_weekdays"] = ",".join(str(d) for d in sorted(set(changes["allowed_weekdays"])))
    start, end = changes.get("call_start_hour", gym.call_start_hour), changes.get("call_end_hour", gym.call_end_hour)
    if start >= end:
        raise errors.on_field(422, "call_end_hour", "“Until” has to be later than “From”.")
    if changes.get("max_concurrent_calls", 0) > settings.max_concurrent_calls:
        raise errors.on_field(422, "max_concurrent_calls", "The number of calls at the same time can't be more than "
                                                           f"{settings.max_concurrent_calls}.")
    for field, value in changes.items():
        setattr(gym, field, value)
    db.commit()
    return gym_view(gym)


@owner.post("/gym/sample-members", status_code=201)
def sample_members(gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    """Fills an empty gym with made-up members, to try the dashboard out."""
    if db.scalar(select(Member.id).where(Member.gym_id == gym.id).limit(1)):
        raise HTTPException(409, "Sample members can only be added while your gym is empty.")
    added = gyms.add_sample_members(db, gym)
    db.commit()
    return {"added": added}


# --- members
@owner.post("/members", status_code=201)
def add_member(body: NewMember, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    find(db, Plan, body.plan_id, gym)
    if body.status == "active" and not body.expiry_date:
        raise errors.on_field(422, "expiry_date", "Choose the date their plan ends.")
    if taken := db.scalar(select(Member).where(Member.gym_id == gym.id, Member.phone == body.phone)):
        raise errors.on_field(409, "phone", f"{taken.name} is already on your list with this number.")
    today = policy.local(utcnow(), gym).date()
    m = Member(gym_id=gym.id, **{**body.model_dump(), "expiry_date": body.expiry_date or today})
    db.add(m)
    for ch in policy.CHANNELS:
        if getattr(m, f"consent_{ch}"):
            optout.record(db, gym.id, m.phone, "consent_given", ch, "owner")
    db.commit()
    return member_view(db, m)


@owner.get("/members")
def list_members(q: str = "", limit: int = Query(200, ge=1, le=500), offset: int = Query(0, ge=0),
                 gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    query = select(Member).where(Member.gym_id == gym.id)
    if q.strip():
        query = query.where(or_(Member.name.ilike(f"%{q.strip()}%"), Member.phone.contains(q.strip())))
    rows = db.scalars(query.order_by(Member.expiry_date, Member.id).limit(limit).offset(offset))
    done = policy.taken_care_of(db, gym, utcnow())
    out = set(db.scalars(select(Suppression.phone).where(or_(Suppression.gym_id == gym.id, Suppression.gym_id.is_(None)))))
    return [{**member_view(db, m, m.phone in out), "taken_care_of": m.id in done} for m in rows]


@owner.get("/members/{member_id}")
def get_member(member_id: int, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    return member_view(db, find(db, Member, member_id, gym))


@owner.patch("/members/{member_id}")
def change_member(member_id: int, body: MemberChange, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    """Use this when someone renews at the desk: a new expiry_date stops the reminders. When someone new joins
    there, send status "active" with their plan and its expiry_date. When they ask again, send today's date."""
    m, changes = find(db, Member, member_id, gym), body.model_dump(exclude_none=True)
    if m.status == "new" and changes.get("status") == "active" and "expiry_date" not in changes:
        raise errors.on_field(422, "expiry_date", "Choose the date their first plan ends.")
    if m.status == "new" and "expiry_date" in changes:
        m.closed_for_expiry = m.closed_reason = None  # an earlier no doesn't count any more, even one from today
    if "plan_id" in changes:
        find(db, Plan, changes["plan_id"], gym)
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


@owner.get("/members/{member_id}/can-contact")
def can_contact(member_id: int, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    m, now = find(db, Member, member_id, gym), utcnow()
    return {ch: policy.check(db, m, ch, policy.outreach_purpose(m), now) for ch in policy.CHANNELS}


@owner.get("/members/{member_id}/history")
def history(member_id: int, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    find(db, Member, member_id, gym)
    return [contact_view(c) for c in db.scalars(
        select(Contact).where(Contact.member_id == member_id).order_by(Contact.created_at.desc()).limit(100))]


@owner.post("/members/{member_id}/opt-out")
def owner_opt_out(member_id: int, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    m = find(db, Member, member_id, gym)
    optout.opt_out(db, m, "owner")
    db.commit()
    return member_view(db, m)


@owner.post("/members/{member_id}/left")
def member_left(member_id: int, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    """Someone new decided not to join: they stay on the list, and can ask again later. A member who left is removed
    with their calls, offers and messages, so the number is free for someone else. The do-not-contact list and the
    record of permissions are kept by phone number, so removing someone never undoes a "don't call me"."""
    m = find(db, Member, member_id, gym)
    if m.status == "new":
        optout.close_renewal(db, m, "declined")
        db.commit()
        return member_view(db, m)
    db.scalar(locked(select(Member).where(Member.id == m.id)))  # so no call can start while we look
    if live_calls(db, utcnow(), member_id=m.id):
        raise HTTPException(409, f"{m.name} is on a call right now. Try again when it's over.")
    for table in (Offer, Contact, InboundMessage):  # offers first, because they point to a call
        db.execute(delete(table).where(table.member_id == m.id))
    db.delete(m)
    db.commit()


@owner.post("/members/{member_id}/release-hold")
def release_hold(member_id: int, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    m = find(db, Member, member_id, gym)
    m.on_hold_reason = None
    db.commit()
    return member_view(db, m)


# --- plans and payments
@owner.get("/plans")
def list_plans(gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    return [plan_view(p) for p in db.scalars(select(Plan).where(Plan.gym_id == gym.id).order_by(Plan.price))]


@owner.post("/plans", status_code=201)
def add_plan(body: NewPlan, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    p = Plan(gym_id=gym.id, **body.model_dump())
    db.add(p)
    db.commit()
    return plan_view(p)


@owner.patch("/plans/{plan_id}")
def change_plan(plan_id: int, body: PlanChange, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    """New prices apply to offers made from now on; offers already made keep their price."""
    p = find(db, Plan, plan_id, gym)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(p, field, value)
    db.commit()
    return plan_view(p)


@owner.post("/offers/{offer_id}/mark-paid")
def offer_paid(offer_id: str, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    """The plan only starts once the gym has the money."""
    offer = db.scalar(select(Offer).where(Offer.id == offer_id, Offer.gym_id == gym.id).with_for_update())
    if not offer:
        raise HTTPException(404, "We couldn't find that offer.")
    if problem := mark_paid(db, offer, utcnow()):
        raise HTTPException(409, problem)
    m = db.get(Member, offer.member_id)
    db.commit()
    db.refresh(m)
    return member_view(db, m)


# --- campaigns and calls
@owner.post("/campaigns")
def create_campaign(body: NewCampaign, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    now = utcnow()
    today = policy.local(now, gym).date()
    start = today if body.segment == "expiring" else today - timedelta(days=gym.days_after_expiry)
    end = today - timedelta(days=1) if body.segment == "expired" else today + timedelta(days=gym.days_before_expiry)
    who = Member.status == "new" if body.segment == "new" else Member.status != "new"
    members = db.scalars(select(Member).where(Member.gym_id == gym.id, who, Member.expiry_date.between(start, end))
                         .order_by(Member.expiry_date)).all()

    ends_at = now
    for _ in range(body.runs_for_days):  # days the gym is closed don't count
        ends_at = policy.next_calling_day(gym, ends_at)
    campaign = Campaign(id=new_id(), gym_id=gym.id, name=body.name, channel=body.channel, ends_at=ends_at)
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
            enqueue(db, m, ch, policy.outreach_purpose(m), campaign_id=campaign.id, not_after=campaign.ends_at)
    db.commit()
    return {"campaign_id": None if body.preview else campaign.id, "preview": body.preview,
            "contacting": contacting, "blocked": blocked}


def by_person(rows) -> list:
    """Someone who missed a call has a row for every try. Their latest one says where they stand."""
    return list({r.member_id: r for r in rows}.values())


@owner.get("/campaigns")
def list_campaigns(gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    out = []
    for c in db.scalars(select(Campaign).where(Campaign.gym_id == gym.id).order_by(Campaign.created_at.desc()).limit(50)):
        rows = by_person(db.execute(select(Contact.member_id, Contact.channel, Contact.status, Contact.outcome)
                                    .where(Contact.campaign_id == c.id).order_by(Contact.created_at)))
        out.append({"id": c.id, "name": c.name, "channel": c.channel, "created_at": c.created_at,
                    "ends_at": c.ends_at, "total": len(rows),
                    "queued": sum(r.status == "queued" for r in rows),
                    "live": sum(r.channel == "voice" and r.status in LIVE for r in rows),
                    "completed": sum(r.status == "completed" for r in rows),
                    "said_yes": sum(r.outcome in SAID_YES for r in rows)})
    return out


@owner.get("/campaigns/{campaign_id}")
def campaign_status(campaign_id: str, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    c = find(db, Campaign, campaign_id, gym)
    pairs = db.execute(select(Contact, Member.name).join(Member, Member.id == Contact.member_id)
                       .where(Contact.campaign_id == c.id).order_by(Contact.created_at)).all()
    names = {r.member_id: name for r, name in pairs}
    tries = Counter(r.member_id for r, _ in pairs if r.status not in policy.NOT_COUNTED)
    rows = by_person(r for r, _ in pairs)
    count = lambda field: {v: sum(getattr(r, field) == v for r in rows) for v in {getattr(r, field) for r in rows} if v}
    return {"name": c.name, "channel": c.channel, "created_at": c.created_at, "ends_at": c.ends_at,
            "status": count("status"), "outcomes": count("outcome"),
            "contacts": [{**contact_view(r), "member_name": names[r.member_id], "tries": tries[r.member_id]} for r in rows]}


@owner.post("/campaigns/{campaign_id}/stop")
def stop_campaign(campaign_id: str, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    c, now = find(db, Campaign, campaign_id, gym), utcnow()
    db.refresh(c, with_for_update=True)
    c.ends_at = min(c.ends_at, now)  # so a call that is ringing right now isn't made again tomorrow
    n = db.execute(update(Contact).where(Contact.campaign_id == campaign_id, Contact.status == "queued")
                   .values(status="skipped", note="campaign_stopped")).rowcount
    db.commit()
    return {"cancelled": n}


@owner.post("/contacts", status_code=202)
def contact_one(body: SingleContact, gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    """One member, same rules as a campaign. Use this for demos."""
    m, now = find(db, Member, body.member_id, gym), utcnow()
    ch, d = pick_channel(db, m, body.channel, now)
    if not d.allowed:
        raise HTTPException(409, {"blocked": d.code})
    c = enqueue(db, m, ch, policy.outreach_purpose(m), not_after=now + timedelta(hours=1))
    db.commit()
    return contact_view(c)


@owner.get("/calls")
def recent_calls(limit: int = Query(50, ge=1, le=200), gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    """Latest calls and messages across the gym, newest first."""
    rows = db.execute(select(Contact, Member.name).join(Member, Member.id == Contact.member_id)
                      .where(Contact.gym_id == gym.id).order_by(Contact.created_at.desc()).limit(limit)).all()
    return [{**contact_view(c), "member_name": name} for c, name in rows]


# --- the home screen
@owner.get("/stats")
def stats(gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    rows = db.execute(select(Contact.channel, Contact.status, Contact.outcome).where(Contact.gym_id == gym.id)).all()
    reached = [r for r in rows if r.status not in policy.NOT_COUNTED]
    people = lambda *which: db.scalar(select(func.count(Member.id)).where(Member.gym_id == gym.id, *which))
    return {
        "members": people(Member.status != "new"),
        "new_people": people(Member.status == "new"),
        "queued": sum(r.status == "queued" for r in rows),
        "calls_made": sum(r.channel == "voice" for r in reached),
        "calls_answered": sum(r.channel == "voice" and r.status == "completed" for r in rows),
        "messages_sent": sum(r.channel == "whatsapp" for r in reached),
        "said_yes": sum(r.outcome in SAID_YES for r in rows),
        "renewed": sum(r.outcome == "renewed" for r in rows),
        "joined": sum(r.outcome == "joined" for r in rows),
        "awaiting_payment": db.scalar(select(func.count()).select_from(unpaid_offers(gym).subquery())),
        "on_hold": people(Member.on_hold_reason.is_not(None)),
        "opted_out": db.scalar(select(func.count(Suppression.id)).where(Suppression.gym_id == gym.id)),
    }


@owner.get("/needs-attention")
def needs_attention(gym: Gym = Depends(current_gym), db: Session = Depends(get_db)):
    held = db.scalars(select(Member).where(Member.gym_id == gym.id, Member.on_hold_reason.is_not(None))).all()
    recent = db.scalars(select(InboundMessage).where(InboundMessage.gym_id == gym.id)
                        .order_by(InboundMessage.id.desc()).limit(50)).all()
    unpaid = db.execute(unpaid_offers(gym)).all()
    return {"on_hold": [member_view(db, m) for m in held],
            "awaiting_payment": [{"offer_id": o.id, "member_id": o.member_id, "member_name": name,
                                  "offer": o.description, "amount": o.final_price, "accepted_at": o.accepted_at}
                                 for o, name in unpaid],
            "recent_messages": [{"channel": i.channel, "member_id": i.member_id, "text": i.text, "at": i.created_at}
                                for i in recent]}


# --------------------------------------------- functions the agent calls mid-call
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
    if c.status == "sent":  # Sarvam only reports a call when it is over, but the agent asking means they are talking
        c.status = "in_progress"
    return c


@tools.post("/get-eligible-offers")
def get_eligible_offers(body: OffersIn, db: Session = Depends(get_db)):
    c = current_call(db, body.contact_id)
    if policy.is_suppressed(db, c.gym_id, c.member.phone):
        return {"offers": [], "other_plans": [], "say": "They opted out. Do not offer anything. Say goodbye."}
    c.reason = body.reason
    offers = offers_for(db, c, body.reason, utcnow())
    others = other_plans(db, c.member, offers)
    db.commit()
    return {"offers": [{"offer_id": o.id, "description": o.description, "details": explain_offer(o)} for o in offers],
            "other_plans": [{"offer_id": f"plan-{p.id}", "description": describe(p), "details": explain(p)}
                            for p in others],
            "say": "Offer the first one. Mention the second only if they refuse the first. Use other_plans only if they "
                   "ask about another plan or what else there is. A plan is at full price unless it says how much is off. "
                   "If a plan says off-peak hours only, tell them before they agree. Use details only "
                   "when they ask you to explain a plan or what it includes, and add nothing to them. "
                   + ("There is no bigger discount than this." if body.reason == "price" else
                      "If they ask for a lower price, call this again with reason price.")}


@tools.post("/accept-offer")
def accept_offer(body: AcceptIn, db: Session = Depends(get_db)):
    c, now = current_call(db, body.contact_id), utcnow()
    offer = db.scalar(select(Offer).where(Offer.id == body.offer_id, Offer.contact_id == c.id).with_for_update()) \
        or offer_for_plan(db, c, body.offer_id, now)
    if not offer or offer.expires_at < now:
        return {"ok": False, "say": "That offer isn't valid. Fetch the offers again."}
    if offer.accepted_at:
        return {"ok": True, "say": "This was already confirmed."}
    if db.scalar(select(func.count(Offer.id)).where(Offer.contact_id == c.id, Offer.accepted_at.is_not(None))):
        return {"ok": False, "say": "Another offer was already accepted on this call."}
    result = accept(db, offer, now)
    c.outcome = "accepted"
    db.commit()
    return {"ok": True, "say": result}


@tools.post("/log-outcome")
def log_outcome(body: OutcomeIn, db: Session = Depends(get_db)):
    c = current_call(db, body.contact_id)
    m, say = c.member, "Saved. Thank them and end the call."
    if c.outcome == "accepted" and body.outcome in ("declined", "moved_away", "undecided"):
        return {"ok": True, "say": say}  # the agent logging a finished call; their yes stands
    if body.outcome == "do_not_contact":
        optout.opt_out(db, m, "voice")
        say = "Tell them they won't be contacted again, then end the call."
    elif body.outcome in ("declined", "moved_away"):
        optout.close_renewal(db, m, body.outcome)
        if body.outcome == "moved_away" and m.status != "new":
            m.status = "left"
    elif body.outcome == "complaint":
        optout.hold(db, m, f"Complaint on call: {body.reason or 'see transcript'}")
        say = "Apologise, say the manager will look at this personally, then end the call."
    elif body.outcome == "wants_manager":
        # A person should reply before the agent calls again; "Release hold" on the dashboard undoes this
        optout.hold(db, m, f"Wants the manager to call: {body.reason or 'see transcript'}")
        say = "Say the manager will call them back, thank them, then end the call."
    elif body.outcome == "callback":
        gym = m.gym
        today = policy.local(utcnow(), gym).date()
        try:
            day = date.fromisoformat(body.callback_date or "")
        except ValueError:
            return {"ok": False, "say": "Ask which day suits them, then send callback_date as YYYY-MM-DD."}
        if not today < day <= today + timedelta(days=30):
            return {"ok": False, "say": "Ask for a day from tomorrow up to 30 days ahead."}
        local_start = datetime(day.year, day.month, day.day, gym.call_start_hour, tzinfo=ZoneInfo(gym.timezone))
        when = local_start.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
        if inbound.request_callback(db, m, when) != "ok":
            return {"ok": False, "say": "We can't schedule another call. Tell them they can message or visit the gym."}
        say = f"Confirm we'll call on {day:%d %B}, then end the call."
    if c.outcome != "accepted":
        c.outcome = body.outcome
    c.reason = body.reason or c.reason
    db.commit()
    return {"ok": True, "say": say}


# ------------------------------------------------------------------- webhooks
hooks = APIRouter(prefix="/webhooks", tags=["webhooks"])


@hooks.post("/sarvam")
def sarvam_webhook(p: dict, db: Session = Depends(get_db)):
    known = calls.apply_result(db, security.sarvam(p), **sarvam.from_webhook(p))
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
                        inbound.handle(db, "whatsapp", msg["id"], inbound.find_member(db, phone, "whatsapp"), text, phone)

    await run_in_threadpool(work)
    return {"ok": True}
