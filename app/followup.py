"""The WhatsApp message a member gets after a call they answered: what was offered or agreed."""
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import policy
from .config import settings
from .models import Contact, Offer

# They said no, or a person from the gym has to speak to them first
NO_FOLLOW_UP = ("declined", "moved_away", "do_not_contact", "complaint", "wants_manager")


def summary(db: Session, call: Contact) -> str:
    """One line with no full stop at the end: WhatsApp templates refuse line breaks inside a variable."""
    m = call.member
    offers = db.scalars(select(Offer).where(Offer.contact_id == call.id).order_by(Offer.final_price.desc())).all()
    accepted = next((o for o in offers if o.accepted_at), None)
    if accepted and accepted.kind == "plan":
        return f"You chose {accepted.description}. It starts once you pay at the gym"
    if accepted and accepted.kind == "freeze":
        return f"Your membership is frozen for 30 days and now ends on {m.expiry_date:%d %b %Y}"
    if accepted:
        return "Your free personal training session is noted, and the gym will confirm the time"
    if call.outcome == "callback":
        return "We'll call you again on the day you asked for"
    if offers:  # a plan can be offered twice, the second time with a discount: the lower price is the one that counts
        lowest = {(o.kind, o.plan_id): o.description for o in offers}
        return "Here is what we can offer you: " + "; ".join(sorted(lowest.values()))
    if m.status == "new":
        return "You asked about joining, and the front desk can answer anything else"
    return f"Your {m.plan.name} plan has its renewal date on {m.expiry_date:%d %b %Y}"


def queue(db: Session, call: Contact, now: datetime) -> None:
    """Called once, when an answered call is finished. The worker sends it like any other contact."""
    if call.outcome in NO_FOLLOW_UP or not (settings.dry_run or settings.whatsapp_token):
        return
    d = policy.check(db, call.member, "whatsapp", "follow_up", now)
    if d.allowed or d.wait:
        # A day later it would only confuse them
        db.add(Contact(gym_id=call.gym_id, member_id=call.member_id, channel="whatsapp", purpose="follow_up",
                       for_expiry=call.member.expiry_date, not_after=(call.sent_at or now) + timedelta(days=1),
                       transcript=summary(db, call)))
