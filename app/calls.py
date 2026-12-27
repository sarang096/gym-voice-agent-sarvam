"""Applies a Bolna call update. Used by the webhook and by the catch-up poll."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import followup, optout, policy
from .models import Campaign, Contact, locked, utcnow

STATUS = {"in-progress": "in_progress", "call-disconnected": "ended", "completed": "completed",
          "no-answer": "no_answer", "busy": "no_answer", "failed": "failed", "error": "failed", "stopped": "failed",
          "canceled": "not_sent", "balance-low": "not_sent"}
# Not final yet. "ended" means hung up: the line is free again, but the transcript comes a few minutes later.
OPEN = ("sending", "sent", "in_progress", "ended")
STEP = {"sending": 0, "sent": 1, "in_progress": 2, "ended": 3}  # final statuses rank above all of these


def apply_update(db: Session, p: dict) -> bool:
    context = p.get("context_details") or {}
    contact_id = (context.get("recipient_data") or {}).get("contact_id")
    status = STATUS.get(p.get("status"))
    if not status:
        return False
    key = Contact.provider_id == p["id"] if p.get("id") else None
    c = db.scalar(locked(select(Contact).where(key))) if key is not None else None
    if not c and contact_id:
        c = db.scalar(locked(select(Contact).where(Contact.id == contact_id)))
    if not c:
        return False
    never_connected = p["status"] == "failed" and c.status in ("sending", "sent") and not p.get("transcript")
    if (status == "completed" and p.get("answered_by_voice_mail")) or never_connected:  # for example: phone switched off
        status = "no_answer"
    c.provider_id = c.provider_id or p.get("id")
    result = None
    # Only move forward: a late "in-progress" must not put a finished call back on the line
    if c.status in OPEN and STEP.get(status, len(STEP)) > STEP[c.status]:
        c.status, c.note = status, p.get("error_message") or None
        result = status
    if p.get("transcript") and not c.transcript:
        c.transcript = p["transcript"]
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
