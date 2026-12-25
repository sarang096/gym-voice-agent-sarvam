"""Applies a Bolna call update. Used by the webhook and by the catch-up poll."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import followup, optout
from .models import Contact, locked, utcnow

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
    if status == "completed" and p.get("answered_by_voice_mail"):
        status = "no_answer"
    c.provider_id = c.provider_id or p.get("id")
    just_completed = False
    # Only move forward: a late "in-progress" must not put a finished call back on the line
    if c.status in OPEN and STEP.get(status, len(STEP)) > STEP[c.status]:
        c.status, c.note = status, p.get("error_message") or None
        just_completed = status == "completed"
    if p.get("transcript") and not c.transcript:
        c.transcript = p["transcript"]
        # Safety net for when the agent forgets to call log-outcome
        intent = optout.classify_transcript(c.transcript)
        if intent == "opt_out":
            optout.opt_out(db, c.member, "voice_transcript")
            c.outcome = "do_not_contact"
        elif intent == "unclear" and c.outcome not in ("callback", "do_not_contact"):
            optout.hold(db, c.member, "Check transcript: may have asked not to be called")
    if just_completed and c.channel == "voice":  # after the transcript check, so an opt-out wins
        followup.queue(db, c, utcnow())
    return True
