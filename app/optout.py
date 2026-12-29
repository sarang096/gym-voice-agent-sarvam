"""Spotting "don't contact me" in English, Hindi and Hinglish, and acting on it."""
import re

from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import ConsentEvent, Contact, Member, Suppression, utcnow
from .policy import is_suppressed

STOP_WORDS = {"stop", "unsubscribe", "optout", "opt out", "dnd", "band karo", "bandh karo", "mat karo", "बंद करो"}

PHRASES = re.compile(
    r"(?:\b(?:do not|don'?t|dont|never|stop|quit)\s+(?:ever\s+)?(?:call|calling|contact|contacting|message|messaging|msg|text|texting|disturb|disturbing|phone|phoning|ring)\b)"
    # Sarvam's transcripts are in English, and "call mat karo" can come back as "don't make a call"
    r"|(?:\b(?:do not|don'?t|dont|never|stop|quit)\s+(?:make|making|give|giving|send|sending)\s+(?:\w+\s+){0,3}?(?:calls?|messages?|msgs?|texts?)\b)"
    r"|(?:\bremove (?:me|my (?:number|name))\b)|(?:\btake me off\b)"
    r"|(?:\b(?:call|phone|msg|message|contact|disturb)\s+(?:mat|na|nahi|nahin)\s+(?:kar|kijiye|karo|karna|karein|kariye)\w*)"
    r"|(?:\bmat\s+(?:call|phone|msg|message|contact|disturb)\b)"
    r"|(?:(?:कॉल|फोन|फ़ोन|मैसेज|मेसेज)\s*(?:मत|ना)\s*(?:कर|कीजिए))",
    re.IGNORECASE,
)
# "don't call me now, call tomorrow" is a timing request, not necessarily an opt-out
TIMING = re.compile(
    r"\b(?:now|right now|today|tomorrow|later|before|after|until|till|morning|evening|afternoon|night|"
    r"abhi|aaj|kal|baad|subah|shaam|sham|raat)\b|अभी|आज|कल|बाद|सुबह|शाम",
    re.IGNORECASE,
)


def classify(text: str) -> str | None:
    """'opt_out', 'unclear' (a person should look) or None."""
    clean = text.replace("’", "'").strip()
    if re.sub(r"[^\w\s]", "", clean).strip().lower() in STOP_WORDS:
        return "opt_out"
    if PHRASES.search(clean):
        return "unclear" if TIMING.search(clean) else "opt_out"
    return None


def classify_transcript(transcript: str) -> str | None:
    """Only the member's lines count, not the agent saying "we won't call you again"."""
    lines = [l.split(":", 1)[1] for l in transcript.splitlines() if re.match(r"\s*(user|human|customer)\s*:", l, re.I)]
    found = {classify(l) for l in lines}
    return "opt_out" if "opt_out" in found else "unclear" if "unclear" in found else None


def cancel_queued(db: Session, member_id: int, why: str) -> None:
    db.execute(update(Contact).where(Contact.member_id == member_id, Contact.status == "queued")
               .values(status="skipped", note=why))


def record(db: Session, gym_id: int | None, phone: str, event: str, channel: str, source: str) -> None:
    db.add(ConsentEvent(gym_id=gym_id, phone=phone, event=event, channel=channel, source=source, created_at=utcnow()))


def suppress(db: Session, gym_id: int | None, phone: str, source: str) -> None:
    """gym_id None blocks the number for every gym."""
    if (gym_id is None and db.scalar(
            select(Suppression.id).where(Suppression.phone == phone, Suppression.gym_id.is_(None)))) \
            or (gym_id is not None and is_suppressed(db, gym_id, phone)):
        return
    try:
        with db.begin_nested():  # two opt-outs can arrive together
            db.add(Suppression(gym_id=gym_id, phone=phone, source=source, created_at=utcnow()))
    except IntegrityError:
        return
    record(db, gym_id, phone, "opted_out", "all", source)


def opt_out(db: Session, member: Member, source: str) -> None:
    suppress(db, member.gym_id, member.phone, source)
    cancel_queued(db, member.id, "opted_out")


def opt_in(db: Session, member: Member, source: str) -> None:
    """Only ever called when the member writes START themselves."""
    gone = db.execute(delete(Suppression).where(
        Suppression.phone == member.phone,
        or_(Suppression.gym_id == member.gym_id, Suppression.gym_id.is_(None)))).rowcount
    if gone:
        record(db, member.gym_id, member.phone, "opted_in", "all", source)


def set_consent(db: Session, member: Member, channel: str, value: bool, source: str) -> None:
    if getattr(member, f"consent_{channel}") != value:
        setattr(member, f"consent_{channel}", value)
        record(db, member.gym_id, member.phone, "consent_given" if value else "consent_removed", channel, source)


def hold(db: Session, member: Member, why: str) -> None:
    member.on_hold_reason = why
    cancel_queued(db, member.id, "on_hold")


def close_renewal(db: Session, member: Member, why: str) -> None:
    member.closed_for_expiry, member.closed_reason = member.expiry_date, why
    cancel_queued(db, member.id, why)
