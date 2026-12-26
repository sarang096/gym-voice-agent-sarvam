"""Tables. All datetimes are stored as naive UTC.

Every row a gym owns carries gym_id, and every owner request is filtered by it, so one gym
can never see another gym's members, calls or opt-outs."""
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import ForeignKey, MetaData, String, Text, UniqueConstraint, create_engine, false
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import settings


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def new_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    # Fixed constraint names, the same on SQLite and Postgres, so later migrations can find them
    metadata = MetaData(naming_convention={
        "ix": "ix_%(column_0_label)s", "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s", "pk": "pk_%(table_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"})


class Gym(Base):
    """One customer of the platform, with its own contact rules."""
    __tablename__ = "gyms"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    timezone: Mapped[str] = mapped_column(default="Asia/Kolkata")
    call_start_hour: Mapped[int] = mapped_column(default=10)
    call_end_hour: Mapped[int] = mapped_column(default=19)
    allowed_weekdays: Mapped[str] = mapped_column(default="0,1,2,3,4,5")  # Monday = 0
    days_before_expiry: Mapped[int] = mapped_column(default=7)
    days_after_expiry: Mapped[int] = mapped_column(default=7)
    min_gap_hours: Mapped[int] = mapped_column(default=48)
    max_attempts: Mapped[int] = mapped_column(default=3)
    max_callbacks: Mapped[int] = mapped_column(default=2)
    max_concurrent_calls: Mapped[int] = mapped_column(default=3)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    @property
    def weekdays(self) -> set[int]:
        return {int(d) for d in self.allowed_weekdays.split(",") if d.strip()}


class GymUser(Base):
    """A Supabase Auth login that can run a gym. One gym per login; a gym can have several."""
    __tablename__ = "gym_users"
    user_id: Mapped[str] = mapped_column(primary_key=True)  # the "sub" in the Supabase token
    gym_id: Mapped[int] = mapped_column(ForeignKey("gyms.id"), index=True)
    email: Mapped[str]
    role: Mapped[str] = mapped_column(default="owner")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Plan(Base):
    __tablename__ = "plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    gym_id: Mapped[int] = mapped_column(ForeignKey("gyms.id"), index=True)
    name: Mapped[str]
    price: Mapped[int]
    duration_days: Mapped[int]
    off_peak: Mapped[bool] = mapped_column(default=False)
    max_discount_pct: Mapped[int] = mapped_column(default=0)
    # What the plan includes, in the owner's words. The agent explains the plan from this.
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    # For someone's first plan at the gym: members are never offered it, and nobody can renew it.
    new_members_only: Mapped[bool] = mapped_column(default=False, server_default=false())


class Member(Base):
    """Someone on a gym's list. With status "new" they asked about joining and aren't a member yet: plan_id is
    the plan to offer them first and expiry_date is the day they asked, so the rules about dates fit them too."""
    __tablename__ = "members"
    __table_args__ = (UniqueConstraint("gym_id", "phone"),)  # the same person can belong to two gyms
    id: Mapped[int] = mapped_column(primary_key=True)
    gym_id: Mapped[int] = mapped_column(ForeignKey("gyms.id"), index=True)
    name: Mapped[str]
    phone: Mapped[str] = mapped_column(index=True)  # E.164, e.g. +919876543210
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    expiry_date: Mapped[date] = mapped_column(index=True)
    visits_last_30_days: Mapped[int] = mapped_column(default=0)
    language: Mapped[str] = mapped_column(default="english")
    status: Mapped[str] = mapped_column(default="active")  # new | active | left

    consent_voice: Mapped[bool] = mapped_column(default=False)
    consent_whatsapp: Mapped[bool] = mapped_column(default=False)
    last_whatsapp_inbound_at: Mapped[datetime | None]

    # Set once this renewal is settled (renewed, declined...). It holds the expiry
    # date it was settled for, so the next renewal starts fresh by itself.
    closed_for_expiry: Mapped[date | None]
    closed_reason: Mapped[str | None]
    on_hold_reason: Mapped[str | None]  # a person must look before we contact again

    plan: Mapped[Plan] = relationship()
    gym: Mapped[Gym] = relationship()


class Suppression(Base):
    """Do-not-contact list, keyed by phone so deleting or re-importing a member can't undo it.
    gym_id None means every gym: someone who isn't a member anywhere said STOP."""
    __tablename__ = "suppressions"
    __table_args__ = (UniqueConstraint("gym_id", "phone"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    gym_id: Mapped[int | None] = mapped_column(ForeignKey("gyms.id"), index=True)
    phone: Mapped[str] = mapped_column(index=True)
    source: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Campaign(Base):
    __tablename__ = "campaigns"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    gym_id: Mapped[int] = mapped_column(ForeignKey("gyms.id"), index=True)
    name: Mapped[str]
    channel: Mapped[str]
    ends_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Contact(Base):
    """One outbound contact on any channel. Also the queue the worker reads."""
    __tablename__ = "contacts"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    gym_id: Mapped[int] = mapped_column(ForeignKey("gyms.id"), index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), index=True)
    campaign_id: Mapped[str | None] = mapped_column(ForeignKey("campaigns.id"), index=True)
    channel: Mapped[str]  # voice | whatsapp
    purpose: Mapped[str]  # renewal | joining | requested_callback | follow_up (WhatsApp, after a call)
    # queued -> sending -> sent -> in_progress -> ended (hung up, line free) -> completed | no_answer | failed
    # queued -> skipped (rules said no) ; sending -> not_sent (provider rejected it)
    status: Mapped[str] = mapped_column(default="queued", index=True)
    note: Mapped[str | None]
    for_expiry: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    not_before: Mapped[datetime | None]
    not_after: Mapped[datetime | None]
    sent_at: Mapped[datetime | None]
    provider_id: Mapped[str | None] = mapped_column(index=True)
    reason: Mapped[str | None]
    outcome: Mapped[str | None]
    transcript: Mapped[str | None] = mapped_column(Text)  # for a follow_up: what the message says

    member: Mapped[Member] = relationship()


class Offer(Base):
    __tablename__ = "offers"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    gym_id: Mapped[int] = mapped_column(ForeignKey("gyms.id"), index=True)
    contact_id: Mapped[str] = mapped_column(ForeignKey("contacts.id"), index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"))
    kind: Mapped[str]  # plan | freeze | trainer_session
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id"))
    final_price: Mapped[int] = mapped_column(default=0)
    description: Mapped[str]
    expires_at: Mapped[datetime]
    accepted_at: Mapped[datetime | None]
    paid_at: Mapped[datetime | None]

    plan: Mapped[Plan | None] = relationship()


class ConsentEvent(Base):
    """Append-only history of every permission change, kept as proof."""
    __tablename__ = "consent_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    gym_id: Mapped[int | None] = mapped_column(ForeignKey("gyms.id"), index=True)  # None: every gym
    phone: Mapped[str] = mapped_column(index=True)
    event: Mapped[str]  # opted_out | opted_in | consent_given | consent_removed
    channel: Mapped[str]
    source: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Heartbeat(Base):
    """Lets /health/ready notice a dead worker."""
    __tablename__ = "heartbeats"
    name: Mapped[str] = mapped_column(primary_key=True)
    at: Mapped[datetime]


class InboundMessage(Base):
    """Everything members send us. The unique key also drops provider retries."""
    __tablename__ = "inbound_messages"
    __table_args__ = (UniqueConstraint("channel", "provider_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    gym_id: Mapped[int | None] = mapped_column(ForeignKey("gyms.id"), index=True)  # None: not a member
    channel: Mapped[str]
    provider_id: Mapped[str] = mapped_column(String(200))
    member_id: Mapped[int | None] = mapped_column(ForeignKey("members.id"))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


def locked(query):
    """Lock the rows and re-read them, so a decision never uses an old copy.
    Lock order everywhere: a call in progress, then its member, then queued contacts."""
    return query.with_for_update().execution_options(populate_existing=True)


_sqlite = settings.database_url.startswith("sqlite")
# Supabase's transaction pooler (port 6543) can't keep prepared statements between requests.
# Its session pooler (port 5432) can, and is the one to use.
_transaction_pooler = ":6543/" in settings.database_url
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    # Small pools: the API and the worker share the database's connection limit (15 on Supabase's free plan)
    **({"connect_args": {"check_same_thread": False, "timeout": 15}} if _sqlite else
       {"pool_size": 3, "max_overflow": 2, "connect_args": {"prepare_threshold": None} if _transaction_pooler else {}}),
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)
