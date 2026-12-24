"""Queue and worker. Rules are checked again at the moment of sending, so someone who
opts out halfway through a campaign is not contacted by the rest of it."""
import logging
import threading
from datetime import datetime, timedelta

import httpx
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.orm import Session

from . import calls, policy
from .channels.base import Rejected, RetryLater
from .channels.registry import get_channel
from .config import settings
from .models import Contact, Heartbeat, InboundMessage, Member, SessionLocal, locked, utcnow

log = logging.getLogger("dispatcher")
_lock = threading.Lock()
LIVE = ("sending", "sent", "in_progress")  # holds a line; "ended" (hung up, results pending) does not
BATCH = 200


def enqueue(db: Session, member: Member, channel: str, purpose: str, *, campaign_id=None,
            not_before=None, not_after=None) -> Contact:
    c = Contact(member_id=member.id, channel=channel, purpose=purpose, campaign_id=campaign_id,
                for_expiry=member.expiry_date, not_before=not_before, not_after=not_after)
    db.add(c)
    db.flush()
    return c


def _live_calls(db: Session, now: datetime, member_id: int | None = None) -> int:
    q = select(func.count(Contact.id)).where(
        Contact.channel == "voice", Contact.status.in_(LIVE), Contact.sent_at > now - timedelta(minutes=15))
    return db.scalar(q.where(Contact.member_id == member_id) if member_id else q)


def _claim(db: Session, contact_id: str, now: datetime) -> Contact | None:
    """Check the rules and reserve the attempt in one step. Returns None if it can't go out."""
    with _lock:
        if db.get_bind().dialect.name == "postgresql":
            # One claim at a time across every worker, or the limits could be overshot
            db.execute(text("SELECT pg_advisory_xact_lock(724001)"))
        member_id = select(Contact.member_id).where(Contact.id == contact_id).scalar_subquery()
        member = db.scalar(locked(select(Member).where(Member.id == member_id)))
        c = db.scalar(locked(select(Contact).where(Contact.id == contact_id)))
        if not c or c.status != "queued":
            db.rollback()
            return None
        if c.not_after and now > c.not_after:
            c.status, c.note = "skipped", "campaign_ended"
        elif c.channel == "voice" and (_live_calls(db, now) >= settings.max_concurrent_calls
                                       or _live_calls(db, now, member.id)):
            pass  # stays queued, a line will free up
        else:
            d = policy.check(db, member, c.channel, c.purpose, now)
            if d.allowed:
                c.status, c.sent_at, c.note = "sending", now, None
                c.for_expiry = member.expiry_date
            elif d.wait:
                c.note = d.code
            else:
                c.status, c.note = "skipped", d.code
        db.commit()
        return c if c.status == "sending" else None


def process(db: Session, contact_id: str, now: datetime | None = None) -> bool:
    """Returns False when the provider can't take anything right now, so the caller stops."""
    now = now or utcnow()
    c = _claim(db, contact_id, now)
    if not c:
        return True
    provider_id, status, note, healthy = None, "sent", None, True
    try:
        provider_id = get_channel(c.channel).send_outreach(c.member, c)
    except RetryLater as e:
        log.error("%s can't send right now: %s", c.channel, e)
        status, note, healthy = "queued", f"retrying: {e}", False
    except Rejected as e:
        status, note = "not_sent", str(e)
    except Exception as e:  # e.g. a timeout: it may have gone out, so it counts and is not retried
        log.error("Send result unknown for contact %s: %s", c.id, type(e).__name__)
        note = f"unconfirmed: {type(e).__name__}"
    # Lock the row: a fast webhook may already have moved it on
    db.refresh(c, with_for_update=True)
    c.provider_id = c.provider_id or provider_id
    if c.status == "sending":
        c.status, c.note = status, note
        if status == "queued":
            c.sent_at, c.not_before = None, now + timedelta(minutes=10)
            if policy.is_suppressed(db, c.member.phone):  # opted out while we were trying
                c.status, c.note = "skipped", "opted_out"
    db.commit()
    return healthy


def tick(now: datetime | None = None) -> None:
    now = now or utcnow()
    if not settings.outbound_enabled or not policy.in_contact_hours(now):
        return
    paused: set[str] = set()
    with SessionLocal() as db:
        rows = db.execute(select(Contact.id, Contact.channel).where(
            Contact.status == "queued", or_(Contact.not_before.is_(None), Contact.not_before <= now),
        ).order_by(Contact.created_at)).all()
        sent = 0
        for cid, channel in rows:
            if channel in paused:
                continue
            if channel == "voice" and _live_calls(db, now) >= settings.max_concurrent_calls:
                paused.add(channel)
                continue
            if not process(db, cid, now):
                paused.add(channel)
            sent += 1
            if sent >= BATCH:
                break


def catch_up(now: datetime | None = None) -> None:
    """Repairs calls whose webhook never arrived, for example while the server was down."""
    now = now or utcnow()
    with SessionLocal() as db:
        stuck = db.scalars(select(Contact).where(
            Contact.channel == "voice", Contact.status.in_(calls.OPEN), Contact.sent_at < now - timedelta(minutes=15))
            .order_by(Contact.sent_at).limit(20)).all()
        for c in stuck:
            too_old = c.sent_at < now - timedelta(hours=24)
            try:
                if c.provider_id and not settings.dry_run:
                    r = httpx.get(f"https://api.bolna.ai/executions/{c.provider_id}", timeout=20,
                                  headers={"Authorization": f"Bearer {settings.bolna_api_key}"})
                    r.raise_for_status()
                    calls.apply_update(db, {**r.json(), "id": c.provider_id})
            except Exception as e:
                db.rollback()
                log.error("Catch-up failed for contact %s: %s", c.id, type(e).__name__)
            if c.status in calls.OPEN and (too_old or not c.provider_id):
                # A call that hung up did connect, so it still counts as answered
                c.status = "completed" if c.status == "ended" else "failed"
                c.note = "no result received"
            db.commit()


def purge(now: datetime | None = None) -> None:
    """Wipes old conversations. Outcomes and the do-not-contact list stay."""
    cutoff = (now or utcnow()) - timedelta(days=settings.retention_days)
    with SessionLocal() as db:
        db.execute(update(Contact).where(Contact.created_at < cutoff, Contact.transcript.is_not(None))
                   .values(transcript="[deleted]"))
        db.execute(update(InboundMessage).where(InboundMessage.created_at < cutoff).values(text="[deleted]"))
        db.commit()


def beat() -> None:
    with SessionLocal() as db:
        db.merge(Heartbeat(name="worker", at=utcnow()))
        db.commit()


def run_worker(stop: threading.Event) -> None:
    next_catch_up = next_purge = utcnow()
    while not stop.is_set():
        now = utcnow()
        try:
            beat()
            tick()
            if now >= next_catch_up:
                next_catch_up = now + timedelta(minutes=5)
                catch_up()
            if now >= next_purge:
                next_purge = now + timedelta(days=1)
                purge()
        except Exception:
            log.exception("Worker tick failed")
        stop.wait(settings.worker_interval_seconds)
