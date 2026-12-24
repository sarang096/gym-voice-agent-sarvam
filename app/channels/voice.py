from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from ..config import settings
from ..models import Contact, Member
from .base import Rejected, raise_for_rejection


class BolnaVoice:
    name = "voice"

    def send_outreach(self, member: Member, contact: Contact) -> str:
        if not (settings.bolna_api_key and settings.bolna_agent_id):
            raise Rejected("BOLNA_API_KEY or BOLNA_AGENT_ID is missing")
        body = {
            "agent_id": settings.bolna_agent_id,
            "recipient_phone_number": member.phone,
            # Bolna's own retries stay off: they would skip our rules.
            "retry_config": {"enabled": False},
            "user_data": {  # every key becomes a {variable} in the agent prompt
                "contact_id": contact.id,
                "gym_name": settings.gym_name,
                "member_name": member.name,
                "plan_name": member.plan.name,
                "expiry_date": f"{member.expiry_date:%d %B %Y}",
                "visits_last_30_days": str(member.visits_last_30_days),
                "language": member.language,
                "call_purpose": contact.purpose,
                "today": f"{datetime.now(ZoneInfo(settings.timezone)):%A %Y-%m-%d}",
            },
        }
        if settings.bolna_from_number:
            body["from_phone_number"] = settings.bolna_from_number
        r = httpx.post("https://api.bolna.ai/call", json=body, timeout=20,
                       headers={"Authorization": f"Bearer {settings.bolna_api_key}"})
        raise_for_rejection(r)
        return r.json()["execution_id"]

    def reply(self, member: Member, text: str) -> None:
        raise NotImplementedError("Voice replies happen inside the call")
