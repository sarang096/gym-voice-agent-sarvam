"""Creating a gym, and what a new gym starts with."""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Gym, GymUser, Member, Plan, utcnow
from .policy import local

_INSIDE = ("There are dumbbells, barbells, squat racks, weight machines, treadmills and cycles. A trainer is on the floor "
           "to help with your form and your workout plan. Lockers and drinking water are included.")
_ANY_TIME = f"Full use of the gym at any time it is open. {_INSIDE}"

# name, price, days, off-peak, only for new members, max discount %, description. The owner can change these straight away.
# The descriptions are only examples, but the agent tells members what they say, so the Plans page asks
# the owner to check them. What sets a plan apart comes first, because the page's cards cut long ones off.
DEFAULT_PLANS = [
    ("Off-peak Monthly", 1200, 30, True, False, 10,
     "Good for students and anyone with a flexible day. Full use of the gym, but only in the quieter hours, so there is "
     f"usually less waiting. {_INSIDE}"),
    ("New Member Monthly", 1500, 30, False, True, 0,
     "A lower price for your first month, to see if the gym suits you. A trainer shows you around on your first day. "
     f"{_ANY_TIME}"),
    ("Monthly", 1800, 30, False, False, 10,
     f"Good if you like to pay month by month, or your plans change often. {_ANY_TIME}"),
    ("Quarterly", 4500, 90, False, False, 10,
     f"Good for keeping a steady routine, with one payment instead of three. {_ANY_TIME}"),
    ("Half-yearly", 8100, 180, False, False, 10,
     f"Good for working towards a goal, with one payment instead of six. {_ANY_TIME}"),
    ("Yearly", 15000, 365, False, False, 15,
     f"Good for regulars, with one payment and no renewals to think about until next year. {_ANY_TIME}"),
]

# For trying the dashboard out. The numbers are made up, so a real call to them goes nowhere.
# name, plan name, days until the plan ends, visits in the last 30 days, agreed to be contacted
SAMPLE_MEMBERS = [("Rahul Sharma", "Monthly", 2, 5, True), ("Priya Nair", "Monthly", 5, 22, True),
                  ("Arjun Mehta", "Quarterly", 1, 3, True), ("Sneha Iyer", "Monthly", -3, 0, True),
                  ("Vikram Rao", "Yearly", 40, 12, True), ("Meera Kapoor", "Off-peak Monthly", -30, 0, True),
                  ("Karan Singh", "Monthly", 3, 8, False)]
# People who asked about joining: name, how many days ago
SAMPLE_NEW_PEOPLE = [("Ananya Das", 0), ("Rohan Gupta", 2)]


def create_gym(db: Session, user_id: str, email: str, name: str, **rules) -> Gym:
    gym = Gym(name=name, **rules)
    db.add(gym)
    db.flush()
    db.add(GymUser(user_id=user_id, gym_id=gym.id, email=email, role="owner"))
    db.add_all(Plan(gym_id=gym.id, name=n, price=price, duration_days=days, off_peak=off, new_members_only=new,
                    max_discount_pct=disc, description=text) for n, price, days, off, new, disc, text in DEFAULT_PLANS)
    return gym


def add_sample_members(db: Session, gym: Gym) -> int:
    plans = {p.name: p for p in db.scalars(select(Plan).where(Plan.gym_id == gym.id))}
    fallback = next(iter(plans.values()))
    first_plan = next((p for p in plans.values() if p.new_members_only), fallback)
    today = local(utcnow(), gym).date()
    for i, (name, plan, days, visits, consent) in enumerate(SAMPLE_MEMBERS, 1):
        db.add(Member(gym_id=gym.id, name=name, phone=f"+91000000000{i}", plan=plans.get(plan, fallback),
                      expiry_date=today + timedelta(days=days), visits_last_30_days=visits,
                      consent_voice=consent, consent_whatsapp=consent))
    for i, (name, days_ago) in enumerate(SAMPLE_NEW_PEOPLE, len(SAMPLE_MEMBERS) + 1):
        db.add(Member(gym_id=gym.id, name=name, phone=f"+91000000000{i}", plan=first_plan, status="new",
                      expiry_date=today - timedelta(days=days_ago), consent_voice=True, consent_whatsapp=True))
    return len(SAMPLE_MEMBERS) + len(SAMPLE_NEW_PEOPLE)
