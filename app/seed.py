"""python -m app.seed : sample plans and members. The phone numbers are made up."""
from datetime import timedelta

from sqlalchemy import select

from .config import settings
from .models import Member, Plan, SessionLocal, utcnow
from .policy import local

PLANS = [("Monthly", 1800, 30, False, 10), ("Off-peak Monthly", 999, 30, True, 0),
         ("Quarterly", 4500, 90, False, 10), ("Annual", 14000, 365, False, 15)]
# name, plan, days until expiry, visits, consent, what it shows
MEMBERS = [("Rahul", 1, 2, 5, True), ("Priya", 1, 5, 22, True), ("Arjun", 3, 1, 3, True),
           ("Sneha", 1, -3, 0, True), ("Vikram", 1, 40, 12, True), ("Meera", 1, -30, 0, True),
           ("Karan", 1, 3, 8, False)]

if __name__ == "__main__":
    if settings.environment == "production":
        raise SystemExit("Sample data is for development only")
    with SessionLocal() as db:
        if db.scalar(select(Plan)):
            raise SystemExit("Already seeded")
        plans = [Plan(name=n, price=price, duration_days=days, off_peak=off, max_discount_pct=disc)
                 for n, price, days, off, disc in PLANS]
        today = local(utcnow()).date()
        for i, (n, plan, days, visits, consent) in enumerate(MEMBERS, 1):
            db.add(Member(name=n, phone=f"+91000000000{i}", plan=plans[plan - 1], expiry_date=today + timedelta(days=days),
                          visits_last_30_days=visits, consent_voice=consent, consent_whatsapp=consent))
        db.commit()
    print("Seeded", len(MEMBERS), "members")
