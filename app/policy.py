"""The one place that decides whether we may contact someone.

Every outbound call or message goes through check(). There is deliberately no
"force" option.
"""
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .models import Contact, Member, Suppression

# These never reached the member, so they don't use up an attempt.
NOT_COUNTED = ("queued", "skipped", "not_sent")
CHANNELS = ("voice", "whatsapp")
PURPOSES = ("renewal", "requested_callback")


@dataclass
class Decision:
    allowed: bool
    code: str = "ok"
    wait: bool = False  # True: fine later, so keep it queued


def local(now: datetime) -> datetime:
    return now.replace(tzinfo=UTC).astimezone(ZoneInfo(settings.timezone))


def in_contact_hours(now: datetime) -> bool:
    t = local(now)
    return t.weekday() in settings.weekdays and settings.call_start_hour <= t.hour < settings.call_end_hour


def is_suppressed(db: Session, phone: str) -> bool:
    return db.get(Suppression, phone) is not None


def _reached(db: Session, member: Member, **filters):
    q = select(Contact).where(Contact.member_id == member.id, Contact.status.not_in(NOT_COUNTED))
    return q.filter_by(**filters)


def check(db: Session, member: Member, channel: str, purpose: str, now: datetime) -> Decision:
    no = lambda code, wait=False: Decision(False, code, wait)
    today = local(now).date()

    # 1. Hard stops
    if not settings.outbound_enabled:
        return no("outbound_disabled", wait=True)
    if channel not in CHANNELS or purpose not in PURPOSES:
        return no("unknown_channel_or_purpose")
    if is_suppressed(db, member.phone):
        return no("opted_out")
    if member.status != "active":
        return no("member_left")
    if member.on_hold_reason:
        return no("on_hold")
    # Asking for a call is itself permission for that one call
    if purpose != "requested_callback" and not getattr(member, f"consent_{channel}"):
        return no(f"no_{channel}_consent")

    # 2. There must be a reason to contact them right now
    if member.closed_for_expiry == member.expiry_date:
        return no("renewal_already_settled")
    if purpose == "renewal":
        days_left = (member.expiry_date - today).days
        if days_left > settings.days_before_expiry:
            return no("not_due_yet")
        if days_left < -settings.days_after_expiry:
            return no("service_over")

    # 3. Frequency, counted across all channels together
    if purpose == "renewal":
        attempts = db.scalar(select(func.count()).select_from(
            _reached(db, member, for_expiry=member.expiry_date, purpose="renewal").subquery()))
        if attempts >= settings.max_attempts:
            return no("max_attempts_reached")
        last = db.scalar(select(func.max(Contact.sent_at)).where(
            Contact.member_id == member.id, Contact.status.not_in(NOT_COUNTED)))
        if last and now - last < timedelta(hours=settings.min_gap_hours):
            return no("contacted_recently")
    else:
        callbacks = db.scalar(select(func.count()).select_from(
            _reached(db, member, for_expiry=member.expiry_date, purpose="requested_callback").subquery()))
        if callbacks >= settings.max_callbacks:
            return no("max_callbacks_reached")

    # 4. Time of day comes last, so "wait" only ever means everything else is fine
    if not in_contact_hours(now):
        return no("outside_contact_hours", wait=True)
    return Decision(True)
