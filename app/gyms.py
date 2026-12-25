"""Creating a gym, and what a new gym starts with."""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Gym, GymUser, Member, Plan, utcnow
from .policy import local

# name, price, days, off-peak, max discount %. The owner can change these straight away.
DEFAULT_PLANS = [("Off-peak Monthly", 1200, 30, True, 10), ("Monthly", 1800, 30, False, 10),
                 ("Quarterly", 4500, 90, False, 10), ("Half-yearly", 8100, 180, False, 10),
                 ("Yearly", 15000, 365, False, 15)]

# For trying the dashboard out. The numbers are made up, so a real call to them goes nowhere.
# name, plan name, days until the plan ends, visits in the last 30 days, agreed to be contacted
SAMPLE_MEMBERS = [("Rahul Sharma", "Monthly", 2, 5, True), ("Priya Nair", "Monthly", 5, 22, True),
                  ("Arjun Mehta", "Quarterly", 1, 3, True), ("Sneha Iyer", "Monthly", -3, 0, True),
                  ("Vikram Rao", "Yearly", 40, 12, True), ("Meera Kapoor", "Off-peak Monthly", -30, 0, True),
                  ("Karan Singh", "Monthly", 3, 8, False)]


def create_gym(db: Session, user_id: str, email: str, name: str, **rules) -> Gym:
    gym = Gym(name=name, **rules)
    db.add(gym)
    db.flush()
    db.add(GymUser(user_id=user_id, gym_id=gym.id, email=email, role="owner"))
    db.add_all(Plan(gym_id=gym.id, name=n, price=price, duration_days=days, off_peak=off, max_discount_pct=disc)
               for n, price, days, off, disc in DEFAULT_PLANS)
    return gym


def add_sample_members(db: Session, gym: Gym) -> int:
    plans = {p.name: p for p in db.scalars(select(Plan).where(Plan.gym_id == gym.id))}
    fallback = next(iter(plans.values()))
    today = local(utcnow(), gym).date()
    for i, (name, plan, days, visits, consent) in enumerate(SAMPLE_MEMBERS, 1):
        db.add(Member(gym_id=gym.id, name=name, phone=f"+91000000000{i}", plan=plans.get(plan, fallback),
                      expiry_date=today + timedelta(days=days), visits_last_30_days=visits,
                      consent_voice=consent, consent_whatsapp=consent))
    return len(SAMPLE_MEMBERS)
