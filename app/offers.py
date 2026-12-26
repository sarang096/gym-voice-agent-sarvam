"""Decides what the agent may offer. Prices come from here, never from the LLM."""
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Contact, Member, Offer, Plan
from .optout import cancel_queued, close_renewal
from .policy import local

REASONS = ("price", "no_time", "travelling", "no_results", "happy", "other")


def describe(p: Plan, price: int | None = None, pct: int = 0) -> str:
    """A plan in words, the same on calls, on WhatsApp and on the dashboard. It always says when a plan is
    for off-peak hours or a first plan only, or someone could agree to it without knowing the limit."""
    return (f"{p.name} for {p.duration_days} days at ₹{p.price if price is None else price}"
            + (f" ({pct}% off)" if pct else "") + (", off-peak hours only" if p.off_peak else "")
            + (", first plan only" if p.new_members_only else ""))


def explain(p: Plan, price: int | None = None) -> str:
    """What the agent answers from when a member asks it to explain a plan: the owner's description, then
    the facts that must be right whatever the owner wrote."""
    lines = [p.description.strip() or "The front desk can explain what it includes."]
    if p.off_peak:
        lines.append("It is valid in off-peak hours only.")
    if p.new_members_only:
        lines.append("It is only for someone's first plan at this gym. After it ends, they choose a regular plan.")
    if p.duration_days > 31:
        a_month = round((p.price if price is None else price) / p.duration_days * 30)
        lines.append(f"It works out to about ₹{a_month} a month.")
    return "\n".join(lines)


def explain_offer(o: Offer) -> str:
    if o.kind == "freeze":
        return "The plan is paused for 30 days: its end date moves 30 days later, and there is nothing to pay."
    if o.kind == "trainer_session":
        return "One session alone with a trainer, to go over exercises and plan a routine. It is free, and the gym " \
               "confirms the time."
    return explain(o.plan, o.final_price)


def plans_for(db: Session, m: Member) -> list[Plan]:
    """The plans this person may take, cheapest first. Plans for new members are left out for everyone else."""
    q = select(Plan).where(Plan.gym_id == m.gym_id).order_by(Plan.price)
    return list(db.scalars(q if m.status == "new" else q.where(~Plan.new_members_only)))


def main_plan(m: Member, plans: list[Plan]) -> Plan:
    """The plan they have, or for someone new the one the owner picked to offer first. A member whose plan was
    for new members can't take it again, so they go on with the regular plan closest to it in length."""
    if m.plan in plans or not plans:
        return m.plan
    return min(plans, key=lambda p: (abs(p.duration_days - m.plan.duration_days), p.off_peak != m.plan.off_peak))


def offers_for(db: Session, contact: Contact, reason: str, now: datetime) -> list[Offer]:
    m = contact.member
    plans = plans_for(db, m)
    current = main_plan(m, plans)

    def plan(p: Plan, pct: int = 0) -> Offer:
        pct = min(pct, p.max_discount_pct)
        price = round(p.price * (100 - pct) / 100)
        return Offer(gym_id=m.gym_id, kind="plan", plan=p, final_price=price, description=describe(p, price, pct))

    freeze = Offer(gym_id=m.gym_id, kind="freeze", description="Freeze the membership for 30 days, no charge")
    trainer = Offer(gym_id=m.gym_id, kind="trainer_session", description="One free personal training session")
    cheaper = [p for p in plans if p.price < current.price]
    longer = [p for p in plans if p.duration_days > current.duration_days and not p.off_peak]
    active = m.expiry_date >= local(now, m.gym).date()  # only a running plan can be frozen

    if reason == "price":  # someone new hears about a plan made for them before an off-peak one
        cheaper.sort(key=lambda p: (not p.new_members_only, not p.off_peak))
        picks = [plan(p) for p in cheaper[:1]] + [plan(current, 10)]
    elif reason in ("no_time", "travelling") and m.status != "new":  # someone new has nothing to pause yet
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


def other_plans(db: Session, m: Member, picks: list[Offer]) -> list[Plan]:
    """The rest of the price list, at full price, for a member who asks what else there is.
    Nothing is saved for these until the member says yes to one: see offer_for_plan()."""
    offered = {o.plan_id for o in picks}
    return [p for p in plans_for(db, m) if p.id not in offered]


def offer_for_plan(db: Session, contact: Contact, offer_id: str, now: datetime) -> Offer | None:
    """Turns "plan-7" from the price list into a full-price offer, if this person may take plan 7."""
    number = offer_id.removeprefix("plan-")
    if number == offer_id or not (number.isascii() and number.isdigit() and len(number) < 10):
        return None
    p = next((p for p in plans_for(db, contact.member) if p.id == int(number)), None)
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
    """Returns why it can't be done, or None once the plan has been extended. Paying makes someone new a member."""
    if offer.kind != "plan" or not offer.accepted_at:
        return "This offer was not accepted"
    if offer.paid_at:
        return "Already marked as paid"
    contact, m = db.get(Contact, offer.contact_id), db.get(Member, offer.member_id, with_for_update=True)
    if m.expiry_date != contact.for_expiry:
        return "The expiry date has changed since this offer, so check the member first"
    plan = db.get(Plan, offer.plan_id)
    offer.paid_at, contact.outcome = now, "joined" if m.status == "new" else "renewed"
    m.status, m.plan_id = "active", plan.id
    m.expiry_date = max(m.expiry_date, local(now, m.gym).date()) + timedelta(days=plan.duration_days)
    return None
