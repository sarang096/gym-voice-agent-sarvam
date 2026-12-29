"""Applies the result of a phone call. Used by Sarvam's webhook and by the catch-up poll."""
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import followup, optout, policy
from .models import Campaign, Contact, locked, utcnow

log = logging.getLogger("calls")
STATUS = {"connected": "completed", "no_answer": "no_answer", "busy": "no_answer", "failed": "failed"}
OPEN = ("sending", "sent", "in_progress")  # no result yet


def apply_result(db: Session, contact_id: str, *, status: str | None, call_id: str | None = None,
                 problem: str | None = None, voicemail: bool = False, transcript: str = "") -> bool:
    c = db.scalar(locked(select(Contact).where(Contact.id == contact_id)))
    status = STATUS.get(status)
    if not c or not status:
        return False
    never_connected = status == "failed" and c.status in ("sending", "sent") and not transcript
    if (status == "completed" and voicemail) or never_connected:  # for example: phone switched off
        status = "no_answer"
    c.provider_id = c.provider_id or call_id
    result = None
    if c.status in OPEN:  # a result can come twice, and the second one must not change anything
        c.status, c.note = status, problem
        result = status
        if problem:
            log.warning("Contact %s: %s", c.id, problem)  # the website puts this in plainer words
    if transcript and not c.transcript:
        c.transcript = transcript
        # Safety net for when the agent forgets to call log-outcome
        intent = optout.classify_transcript(c.transcript)
        if intent == "opt_out":
            optout.opt_out(db, c.member, "voice_transcript")
            c.outcome = "do_not_contact"
        elif intent == "unclear" and c.outcome not in ("callback", "do_not_contact"):
            optout.hold(db, c.member, "Check transcript: may have asked not to be called")
    if c.channel == "voice":  # after the transcript check, so an opt-out wins
        if result == "completed":
            followup.queue(db, c, utcnow())
        elif result == "no_answer":
            call_again(db, c)
    return True


def call_again(db: Session, c: Contact) -> None:
    """Nobody picked up a campaign's call: queue them for the same time on the gym's next calling day, while the
    campaign runs. It is a new row, so the missed call stays in the history and counts as one of their tries."""
    if not c.campaign_id:
        return  # "Call now" is a single call
    campaign = db.scalar(locked(select(Campaign).where(Campaign.id == c.campaign_id)))  # someone may be stopping it
    at = policy.next_calling_day(c.member.gym, c.sent_at)
    if at >= campaign.ends_at:
        return
    d = policy.check(db, c.member, c.channel, c.purpose, at)  # no point in waiting for a call the rules won't allow
    if d.allowed or d.wait:
        db.add(Contact(gym_id=c.gym_id, member_id=c.member_id, campaign_id=c.campaign_id, channel=c.channel,
                       purpose=c.purpose, for_expiry=c.member.expiry_date, not_before=at, not_after=campaign.ends_at))
