"""Decides what the agent may offer. Prices come from here, never from the LLM."""
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Contact, Member, Offer, Plan
from .optout import cancel_queued, close_renewal
from .policy import local

REASONS = ("price", "no_time", "travelling", "no_results", "happy", "other")


def describe(p: Plan, price: int | None = None, pct: int = 0) -> str:
    """A plan in words, the same on calls, on WhatsApp and on the dashboard. An off-peak plan always
    says so, or a member could agree to it without knowing the limit."""
    return (f"{p.name} for {p.duration_days} days at ₹{p.price if price is None else price}"
            + (f" ({pct}% off)" if pct else "") + (", off-peak hours only" if p.off_peak else ""))


def offers_for(db: Session, contact: Contact, reason: str, now: datetime) -> list[Offer]:
    m, current = contact.member, contact.member.plan
    plans = db.scalars(select(Plan).where(Plan.gym_id == m.gym_id).order_by(Plan.price)).all()

    def plan(p: Plan, pct: int = 0) -> Offer:
        pct = min(pct, p.max_discount_pct)
        price = round(p.price * (100 - pct) / 100)
        return Offer(gym_id=m.gym_id, kind="plan", plan_id=p.id, final_price=price, description=describe(p, price, pct))

    freeze = Offer(gym_id=m.gym_id, kind="freeze", description="Freeze the membership for 30 days, no charge")
    trainer = Offer(gym_id=m.gym_id, kind="trainer_session", description="One free personal training session")
    cheaper = [p for p in plans if p.price < current.price]
    longer = [p for p in plans if p.duration_days > current.duration_days and not p.off_peak]
    active = m.expiry_date >= local(now, m.gym).date()  # only a running plan can be frozen

    if reason == "price":
        picks = [plan(p) for p in sorted(cheaper, key=lambda p: not p.off_peak)[:1]] + [plan(current, 10)]
    elif reason in ("no_time", "travelling"):
        picks = ([freeze] if active else []) + [plan(cheaper[0] if cheaper else current)]
    elif reason == "no_results":
        picks = [trainer, plan(current)]
    elif m.visits_last_30_days >= 16 and longer:
        picks = [plan(longer[-1], 10), plan(current)]
    else:
        picks = [plan(current)]

    for o in picks:
        o.contact_id, o.member_id, o.expires_at = contact.id, m.id, now + timedelta(days=2)
        db.add(o)
    db.flush()
    return picks


def other_plans(db: Session, gym_id: int, picks: list[Offer]) -> list[Plan]:
    """The rest of the price list, at full price, for a member who asks what else there is.
    Nothing is saved for these until the member says yes to one: see offer_for_plan()."""
    offered = {o.plan_id for o in picks}
    plans = db.scalars(select(Plan).where(Plan.gym_id == gym_id).order_by(Plan.price)).all()
    return [p for p in plans if p.id not in offered]


def offer_for_plan(db: Session, contact: Contact, offer_id: str, now: datetime) -> Offer | None:
    """Turns "plan-7" from the price list into a full-price offer, if plan 7 belongs to this gym."""
    number = offer_id.removeprefix("plan-")
    if number == offer_id or not (number.isascii() and number.isdigit() and len(number) < 10):
        return None
    p = db.scalar(select(Plan).where(Plan.id == int(number), Plan.gym_id == contact.gym_id))
    if not p:
        return None
    o = db.scalar(select(Offer).where(Offer.contact_id == contact.id, Offer.plan_id == p.id, Offer.final_price == p.price))
    if not o:
        o = Offer(gym_id=contact.gym_id, contact_id=contact.id, member_id=contact.member_id, kind="plan", plan_id=p.id,
                  final_price=p.price, description=describe(p), expires_at=now + timedelta(days=2))
        db.add(o)
        db.flush()
    return o


def accept(db: Session, offer: Offer, now: datetime) -> str:
    """The member said yes. A paid plan waits for payment before anything changes."""
    m = db.get(Contact, offer.contact_id).member
    offer.accepted_at = now
    if offer.kind == "plan":
        close_renewal(db, m, "awaiting_payment")
        return f"Noted: {offer.description}. It starts once they pay ₹{offer.final_price} at the gym."
    if offer.kind == "freeze":
        cancel_queued(db, m.id, "frozen")
        m.expiry_date += timedelta(days=30)
        return f"Frozen for 30 days. New expiry date is {m.expiry_date:%d %B %Y}."
    close_renewal(db, m, "trainer_session")  # the trainer takes it from here
    return "Free trainer session noted. The gym will confirm the slot."


def mark_paid(db: Session, offer: Offer, now: datetime) -> str | None:
    """Returns why it can't be done, or None once the plan has been extended."""
    if offer.kind != "plan" or not offer.accepted_at:
        return "This offer was not accepted"
    if offer.paid_at:
        return "Already marked as paid"
    contact, m = db.get(Contact, offer.contact_id), db.get(Member, offer.member_id, with_for_update=True)
    if m.expiry_date != contact.for_expiry:
        return "The expiry date has changed since this offer, so check the member first"
    plan = db.get(Plan, offer.plan_id)
    m.plan_id = plan.id
    m.expiry_date = max(m.expiry_date, local(now, m.gym).date()) + timedelta(days=plan.duration_days)
    offer.paid_at, contact.outcome = now, "renewed"
    return None
