"""To add a channel (SMS, email...): write a class with send_outreach and reply, add it
here, add its name to policy.CHANNELS, and add a consent_<name> column on Member."""
import logging

from ..config import settings
from ..models import Contact, Member
from .sarvam import SarvamVoice
from .whatsapp import WhatsApp

log = logging.getLogger("channels")


class DryRun:
    """Stands in for a real channel. Logs only."""

    def __init__(self, name: str):
        self.name = name

    def send_outreach(self, member: Member, contact: Contact) -> str:
        # The id lets you try the agent in Sarvam's test panel, functions included, without a phone call
        log.warning("[DRY RUN] %s outreach to member %s, contact_id %s", self.name, member.id, contact.id)
        return f"dry-{contact.id}"

    def reply(self, member: Member, text: str) -> None:
        log.warning("[DRY RUN] %s reply to member %s: %s", self.name, member.id, text)


_real = {c.name: c for c in (SarvamVoice(), WhatsApp())}


def get_channel(name: str):
    return DryRun(name) if settings.dry_run else _real[name]
