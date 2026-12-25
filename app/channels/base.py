"""A channel only knows how to send. It never decides whether to send."""
from typing import Protocol

from ..models import Contact, Member


class Rejected(Exception):
    """The provider definitely did not send it. Any other error is treated as 'may have been sent'."""


class RetryLater(Exception):
    """Not sent because of us, not the member: rate limit, bad API key or empty balance."""


class Channel(Protocol):
    name: str

    def send_outreach(self, member: Member, contact: Contact) -> str:
        """Start a contact and return the provider's id for it."""

    def reply(self, member: Member, text: str) -> None:
        """Answer a message the member just sent us."""


def raise_for_rejection(response) -> None:
    if response.status_code in (401, 402, 403, 429):
        raise RetryLater(f"HTTP {response.status_code}: {response.text[:300]}")
    if 400 <= response.status_code < 500:
        raise Rejected(f"HTTP {response.status_code}: {response.text[:300]}")
    response.raise_for_status()


def outreach_text(member: Member) -> str:
    return (f"Hi {member.name}, this is {member.gym.name}'s assistant (automated). Your {member.plan.name} plan "
            f"has its renewal date on {member.expiry_date:%d %b %Y}.\n\n"
            "Reply OFFERS to see your options, CALL ME for a call, or STOP and we won't contact you again.")


def follow_up_text(member: Member, contact: Contact) -> str:
    return (f"Hi {member.name}, thanks for speaking with {member.gym.name}. {contact.transcript}.\n\n"
            "Reply OFFERS to see all plans, CALL ME for another call, or STOP to opt out.")
