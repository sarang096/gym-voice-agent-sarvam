"""What happens when a member messages us on WhatsApp."""
import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import optout, policy
from .channels.registry import get_channel
from .dispatcher import enqueue
from .models import Contact, InboundMessage, Member, Plan, utcnow

log = logging.getLogger("inbound")


def find_member(db: Session, phone: str, channel: str) -> Member | None:
    """All gyms share one WhatsApp number for now, and one person can belong to two gyms.
    A reply goes to the gym that contacted them last on that channel."""
    members = db.scalars(select(Member).where(Member.phone == phone).order_by(Member.id)).all()
    if len(members) < 2:
        return members[0] if members else None
    last = db.scalar(select(Contact.member_id).where(
        Contact.member_id.in_([m.id for m in members]), Contact.channel == channel, Contact.sent_at.is_not(None))
        .order_by(Contact.sent_at.desc()).limit(1))
    return next((m for m in members if m.id == last), members[0])


def already_seen(db: Session, channel: str, provider_id: str, member: Member | None, text: str) -> bool:
    db.add(InboundMessage(gym_id=member and member.gym_id, channel=channel, provider_id=provider_id,
                          member_id=member and member.id, text=text))
    try:
        db.flush()
        return False
    except IntegrityError:
        db.rollback()
        return True


def request_callback(db: Session, member: Member, when=None) -> str:
    """The member asked for a call. Returns 'ok' or the reason it can't happen."""
    now = utcnow()
    waiting = db.scalar(select(Contact).where(Contact.member_id == member.id, Contact.status == "queued",
                                             Contact.purpose == "requested_callback"))
    closed = member.closed_for_expiry, member.closed_reason
    member.closed_for_expiry = member.closed_reason = None  # they reopened it themselves
    d = policy.check(db, member, "voice", "requested_callback", now)
    if not d.allowed and not d.wait:
        member.closed_for_expiry, member.closed_reason = closed
        return d.code
    if waiting:
        waiting.not_before = when
    else:
        enqueue(db, member, "voice", "requested_callback", not_before=when)
    return "ok"


def respond(db: Session, member: Member, channel: str, text: str) -> str | None:
    """Update state and return the reply, or None to stay silent."""
    command = text.strip().lstrip("/").strip().upper()
    intent = optout.classify(text.strip().lstrip("/"))

    if intent == "opt_out":
        optout.opt_out(db, member, channel)
        return "Done. We won't call or message you again. If you change your mind, send START."
    if policy.is_suppressed(db, member.gym_id, member.phone):
        if command != "START":
            return None
        optout.opt_in(db, member, channel)
        optout.set_consent(db, member, channel, True, channel)
        return "You're subscribed again. Send STOP at any time to opt out."
    if intent == "unclear":
        optout.hold(db, member, f"Check {channel} message: {text[:200]}")
        return ("Understood, we've paused all calls and messages. Someone from the gym will read this. "
                "Send STOP to opt out completely.")
    if command == "START":
        optout.set_consent(db, member, channel, True, channel)
        return "You're subscribed to renewal reminders. Send STOP at any time to opt out."
    if command == "OFFERS":
        plans = db.scalars(select(Plan).where(Plan.gym_id == member.gym_id).order_by(Plan.price)).all()
        return "Our plans:\n" + "\n".join(f"- {p.name}: ₹{p.price} for {p.duration_days} days" for p in plans) \
            + "\n\nSend CALL ME to talk it through."
    if command in ("CALL ME", "CALLME"):
        if request_callback(db, member) != "ok":
            return "We can't place that call automatically. The gym team can see your message."
        return (f"Sure, we'll call you. Calls go out between {member.gym.call_start_hour}:00 and "
                f"{member.gym.call_end_hour}:00.")
    return "Thanks, the gym team can see your message. You can send OFFERS, CALL ME or STOP."


def handle(db: Session, channel: str, provider_id: str, member: Member | None, text: str,
           phone: str | None = None) -> None:
    if already_seen(db, channel, provider_id, member, text):
        return
    reply = None
    if member:
        if channel == "whatsapp":
            member.last_whatsapp_inbound_at = utcnow()
        reply = respond(db, member, channel, text)
    elif phone and optout.classify(text):
        optout.suppress(db, None, phone, channel)  # not a member anywhere: blocked for every gym
    db.commit()  # save first: an opt-out must stick even if the reply fails
    if reply:
        try:
            get_channel(channel).reply(member, reply)
        except Exception as e:
            log.error("Could not reply on %s: %s", channel, type(e).__name__)
