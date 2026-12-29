"""The one place that decides whether we may contact someone.

Every outbound call or message goes through check(). There is deliberately no
"force" option.
"""
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .config import settings
from .models import Contact, Gym, Member, Suppression

# These never reached the member, so they don't use up an attempt.
NOT_COUNTED = ("queued", "skipped", "not_sent")
CHANNELS = ("voice", "whatsapp")
PURPOSES = ("renewal", "joining", "requested_callback", "follow_up")


@dataclass
class Decision:
    allowed: bool
    code: str = "ok"
    wait: bool = False  # True: fine later, so keep it queued
    until: datetime | None = None  # with wait: when to look at it again, if that is known


def local(now: datetime, gym: Gym) -> datetime:
    return now.replace(tzinfo=UTC).astimezone(ZoneInfo(gym.timezone))


def in_contact_hours(gym: Gym, now: datetime) -> bool:
    t = local(now, gym)
    return t.weekday() in gym.weekdays and gym.call_start_hour <= t.hour < gym.call_end_hour


def next_calling_day(gym: Gym, at: datetime) -> datetime:
    """The same time of day, on the next day this gym makes calls. In UTC, like every time in the database."""
    t = local(at, gym)
    for _ in range(7):
        t += timedelta(days=1)
        if t.weekday() in gym.weekdays:
            break
    return t.astimezone(UTC).replace(tzinfo=None)


def is_suppressed(db: Session, gym_id: int, phone: str) -> bool:
    """Opted out of this gym, or of every gym."""
    return db.scalar(select(Suppression.id).where(
        Suppression.phone == phone, or_(Suppression.gym_id == gym_id, Suppression.gym_id.is_(None))).limit(1)) is not None


def outreach_purpose(member: Member) -> str:
    """Why we would contact them first: about joining if they aren't a member yet, else about their renewal."""
    return "joining" if member.status == "new" else "renewal"


def _reached(db: Session, member: Member, **filters):
    q = select(Contact).where(Contact.member_id == member.id, Contact.status.not_in(NOT_COUNTED))
    return q.filter_by(**filters)


def taken_care_of(db: Session, gym: Gym, now: datetime) -> set[int]:
    """Who the owner doesn't have to call right now, for the list on the home page: a call is waiting, they were
    contacted today or lately, or every try is used up. One query for the whole gym. check() still decides on each call."""
    gap, today = now - timedelta(hours=gym.min_gap_hours), local(now, gym).date()
    done, tries = set(), {}
    for c, expiry in db.execute(select(Contact, Member.expiry_date).join(Member, Member.id == Contact.member_id).where(
            Contact.gym_id == gym.id, Contact.purpose != "follow_up", or_(
                Contact.status == "queued", Contact.for_expiry == Member.expiry_date, Contact.sent_at >= gap))):
        if c.status == "queued":
            done.add(c.member_id)
        elif c.status not in NOT_COUNTED and c.sent_at:
            if local(c.sent_at, gym).date() == today or (c.status != "no_answer" and c.sent_at > gap):
                done.add(c.member_id)
            if c.for_expiry == expiry and c.purpose in ("renewal", "joining"):
                tries[c.member_id] = tries.get(c.member_id, 0) + 1
    return done | {m for m, n in tries.items() if n >= gym.max_attempts}


def check(db: Session, member: Member, channel: str, purpose: str, now: datetime) -> Decision:
    no = lambda code, wait=False, until=None: Decision(False, code, wait, until)
    gym = member.gym
    today = local(now, gym).date()
    new = member.status == "new"  # they asked about joining, on the day in expiry_date

    # 1. Hard stops
    if not settings.outbound_enabled:
        return no("outbound_disabled", wait=True)
    if channel not in CHANNELS or purpose not in PURPOSES:
        return no("unknown_channel_or_purpose")
    if is_suppressed(db, member.gym_id, member.phone):
        return no("opted_out")
    if member.status == "left":
        return no("member_left")
    if purpose == "joining" and not new:
        return no("already_joined")  # for example at the desk, while this call was waiting
    if purpose == "renewal" and new:
        return no("not_a_member_yet")
    if purpose == "joining" and channel == "whatsapp":
        return no("calls_only")  # the approved WhatsApp template is about a renewal date
    if member.on_hold_reason:
        return no("on_hold")
    # Asking for a call is itself permission for that one call
    if purpose != "requested_callback" and not getattr(member, f"consent_{channel}"):
        return no(f"no_{channel}_consent")

    # 2. There must be a reason to contact them right now.
    # A follow-up is part of the call they just answered, so steps 2 and 3 don't apply to it.
    if purpose != "follow_up" and member.closed_for_expiry == member.expiry_date:
        return no("already_answered" if new else "renewal_already_settled")
    if purpose in ("renewal", "joining"):
        days_left = (member.expiry_date - today).days
        if days_left > gym.days_before_expiry:
            return no("not_due_yet")
        if days_left < -gym.days_after_expiry:
            return no("asked_too_long_ago" if new else "service_over")

    # 3. Frequency, counted across all channels together
    missed = None  # their last call that nobody picked up, if it was today
    if purpose in ("renewal", "joining"):
        attempts = db.scalar(select(func.count()).select_from(
            _reached(db, member, for_expiry=member.expiry_date, purpose=purpose).subquery()))
        if attempts >= gym.max_attempts:
            return no("max_attempts_reached")
        last = lambda which: db.scalar(select(func.max(Contact.sent_at)).where(
            Contact.member_id == member.id, Contact.status.not_in(NOT_COUNTED), which))
        gap = timedelta(hours=gym.min_gap_hours)
        reached = last(Contact.status != "no_answer")
        if reached and now - reached < gap:
            return no("contacted_recently")
        # A call they missed is no contact: they can be called again the next day, but not twice in one day
        missed = last(Contact.status == "no_answer")
        if missed and (now - missed >= gap or local(missed, gym).date() != today):
            missed = None
    elif purpose == "requested_callback":
        callbacks = db.scalar(select(func.count()).select_from(
            _reached(db, member, for_expiry=member.expiry_date, purpose="requested_callback").subquery()))
        if callbacks >= gym.max_callbacks:
            return no("max_callbacks_reached")

    # 4. Time comes last, so "wait" only ever means everything else is fine
    if missed:
        return no("called_today", wait=True, until=next_calling_day(gym, missed))
    if not in_contact_hours(gym, now):
        return no("outside_contact_hours", wait=True)
    return Decision(True)
