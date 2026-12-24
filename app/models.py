"""Tables. All datetimes are stored as naive UTC."""
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import settings


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def new_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class Plan(Base):
    __tablename__ = "plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    price: Mapped[int]
    duration_days: Mapped[int]
    off_peak: Mapped[bool] = mapped_column(default=False)
    max_discount_pct: Mapped[int] = mapped_column(default=0)


class Member(Base):
    __tablename__ = "members"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    phone: Mapped[str] = mapped_column(unique=True)  # E.164, e.g. +919876543210
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    expiry_date: Mapped[date] = mapped_column(index=True)
    visits_last_30_days: Mapped[int] = mapped_column(default=0)
    language: Mapped[str] = mapped_column(default="hinglish")
    status: Mapped[str] = mapped_column(default="active")  # active | left

    consent_voice: Mapped[bool] = mapped_column(default=False)
    consent_whatsapp: Mapped[bool] = mapped_column(default=False)
    last_whatsapp_inbound_at: Mapped[datetime | None]

    # Set once this renewal is settled (renewed, declined...). It holds the expiry
    # date it was settled for, so the next renewal starts fresh by itself.
    closed_for_expiry: Mapped[date | None]
    closed_reason: Mapped[str | None]
    on_hold_reason: Mapped[str | None]  # a person must look before we contact again

    plan: Mapped[Plan] = relationship()


class Suppression(Base):
    """Do-not-contact list, keyed by phone so deleting or re-importing a member can't undo it."""
    __tablename__ = "suppressions"
    phone: Mapped[str] = mapped_column(primary_key=True)
    source: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Campaign(Base):
    __tablename__ = "campaigns"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    name: Mapped[str]
    channel: Mapped[str]
    ends_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Contact(Base):
    """One outbound contact on any channel. Also the queue the worker reads."""
    __tablename__ = "contacts"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), index=True)
    campaign_id: Mapped[str | None] = mapped_column(ForeignKey("campaigns.id"), index=True)
    channel: Mapped[str]  # voice | whatsapp
    purpose: Mapped[str]  # renewal | requested_callback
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
    transcript: Mapped[str | None] = mapped_column(Text)

    member: Mapped[Member] = relationship()


class Offer(Base):
    __tablename__ = "offers"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    contact_id: Mapped[str] = mapped_column(ForeignKey("contacts.id"), index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"))
    kind: Mapped[str]  # plan | freeze | trainer_session
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id"))
    final_price: Mapped[int] = mapped_column(default=0)
    description: Mapped[str]
    expires_at: Mapped[datetime]
    accepted_at: Mapped[datetime | None]
    paid_at: Mapped[datetime | None]


class ConsentEvent(Base):
    """Append-only history of every permission change, kept as proof."""
    __tablename__ = "consent_events"
    id: Mapped[int] = mapped_column(primary_key=True)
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
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    **({"connect_args": {"check_same_thread": False, "timeout": 15}} if _sqlite else {"pool_size": 5, "max_overflow": 5}),
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)
