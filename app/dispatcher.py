"""Queue and worker. Rules are checked again at the moment of sending, so someone who
opts out halfway through a campaign is not contacted by the rest of it."""
import logging
import threading
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.orm import Session

from . import calls, policy
from .channels.base import Rejected, RetryLater
from .channels.registry import get_channel
from .channels.sarvam import fetch_result
from .config import settings
from .models import Contact, Gym, Heartbeat, Member, SessionLocal, locked, utcnow

log = logging.getLogger("dispatcher")
_lock = threading.Lock()
LIVE = calls.OPEN  # these hold a line
BATCH = 200


def enqueue(db: Session, member: Member, channel: str, purpose: str, *, campaign_id=None,
            not_before=None, not_after=None) -> Contact:
    c = Contact(gym_id=member.gym_id, member_id=member.id, channel=channel, purpose=purpose, campaign_id=campaign_id,
                for_expiry=member.expiry_date, not_before=not_before, not_after=not_after)
    db.add(c)
    db.flush()
    return c


def live_calls(db: Session, now: datetime, *, member_id: int | None = None, gym_id: int | None = None) -> int:
    """Calls on the line: for one member, one gym, or (no filter) the whole shared Sarvam account."""
    q = select(func.count(Contact.id)).where(
        Contact.channel == "voice", Contact.status.in_(LIVE), Contact.sent_at > now - timedelta(minutes=15))
    if member_id:
        q = q.where(Contact.member_id == member_id)
    if gym_id:
        q = q.where(Contact.gym_id == gym_id)
    return db.scalar(q)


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
        elif c.channel == "voice" and (live_calls(db, now) >= settings.max_concurrent_calls
                                       or live_calls(db, now, gym_id=member.gym_id) >= member.gym.max_concurrent_calls
                                       or live_calls(db, now, member_id=member.id)):
            pass  # stays queued, a line will free up
        else:
            d = policy.check(db, member, c.channel, c.purpose, now)
            if d.allowed:
                c.status, c.sent_at, c.note = "sending", now, None
                c.for_expiry = member.expiry_date
            elif d.wait:
                c.note, c.not_before = d.code, d.until or c.not_before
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
        log.error("%s refused contact %s: %s", c.channel, c.id, e)  # the website only says that it was refused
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
            if policy.is_suppressed(db, c.gym_id, c.member.phone):  # opted out while we were trying
                c.status, c.note = "skipped", "opted_out"
    db.commit()
    return healthy


def take_turns(db: Session, rows: list) -> list:
    """Round robin: everyone's oldest contact first, then everyone's second oldest, and so on, so a gym with a big
    campaign can't hold up the others. Whoever had a turn longest ago starts. That is read from the database, so it
    carries on fairly in the next tick, after a restart and across workers. Each channel takes its own turns.
    Expects the rows oldest first."""
    if not rows:
        return []
    last = {(channel, gym_id): at for channel, gym_id, at in db.execute(
        select(Contact.channel, Contact.gym_id, func.max(Contact.sent_at))
        .where(Contact.gym_id.in_({r.gym_id for r in rows})).group_by(Contact.channel, Contact.gym_id))}
    place: dict[tuple, int] = {}
    order = []
    for r in rows:
        queue = (r.channel, r.gym_id)
        place[queue] = place.get(queue, 0) + 1
        order.append((place[queue], last.get(queue) or datetime.min))  # never had a turn: goes first
    return [r for _, r in sorted(zip(order, rows), key=lambda pair: pair[0])]  # a tie keeps the oldest first


def tick(now: datetime | None = None) -> None:
    """Each gym has its own calling hours and call limit, so the queue never pauses for everyone:
    a contact waits while its own gym is closed or busy. These are quick skips only; _claim()
    checks every rule again under a lock before anything goes out."""
    now = now or utcnow()
    if not settings.outbound_enabled:
        return
    paused: set[str] = set()  # channels that can't take more right now
    busy: set[int] = set()  # gyms with every line in use
    with SessionLocal() as db:
        rows = db.execute(select(Contact.id, Contact.channel, Contact.gym_id).where(
            Contact.status == "queued", or_(Contact.not_before.is_(None), Contact.not_before <= now),
        ).order_by(Contact.created_at)).all()
        gyms = {g.id: g for g in db.scalars(select(Gym).where(Gym.id.in_({r.gym_id for r in rows})))}
        open_now = {g.id for g in gyms.values() if policy.in_contact_hours(g, now)}
        sent = 0
        for cid, channel, gym_id in take_turns(db, rows):
            if channel in paused or gym_id not in open_now or (channel == "voice" and gym_id in busy):
                continue
            if channel == "voice" and live_calls(db, now) >= settings.max_concurrent_calls:
                paused.add(channel)
                continue
            if not process(db, cid, now):
                paused.add(channel)
            if channel == "voice" and live_calls(db, now, gym_id=gym_id) >= gyms[gym_id].max_concurrent_calls:
                busy.add(gym_id)
            sent += 1
            if sent >= BATCH:
                break


def catch_up(now: datetime | None = None) -> None:
    """Repairs calls whose webhook never arrived, for example while the server was down."""
    now = now or utcnow()
    with SessionLocal() as db:
        stuck = db.scalars(select(Contact).where(
            Contact.channel == "voice", Contact.status.in_(LIVE), Contact.sent_at < now - timedelta(minutes=15))
            .order_by(Contact.sent_at).limit(20)).all()
        for c in stuck:
            too_old = c.sent_at < now - timedelta(hours=24)
            try:
                if c.provider_id and not settings.dry_run:
                    result = fetch_result(c)
                    if result:
                        calls.apply_result(db, c.id, **result)
            except Exception as e:
                db.rollback()
                log.error("Catch-up failed for contact %s: %s", c.id, type(e).__name__)
            if c.status in LIVE and (too_old or not c.provider_id):
                # Once the agent used one of its functions they were talking, so it still counts as answered
                c.status = "completed" if c.status == "in_progress" else "failed"
                c.note = "no result received"
            db.commit()


def purge(now: datetime | None = None) -> None:
    """Wipes old conversations. Outcomes and the do-not-contact list stay."""
    cutoff = (now or utcnow()) - timedelta(days=settings.retention_days)
    with SessionLocal() as db:
        db.execute(update(Contact).where(Contact.created_at < cutoff, Contact.transcript.is_not(None))
                   .values(transcript="[deleted]"))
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
