from datetime import timedelta

import httpx

from ..config import settings
from ..models import Contact, Member, utcnow
from .base import Rejected, follow_up_text, outreach_text, raise_for_rejection


class WhatsApp:
    name = "whatsapp"

    def _post(self, member: Member, payload: dict) -> str:
        if not (settings.whatsapp_token and settings.whatsapp_phone_number_id):
            raise Rejected("WHATSAPP_TOKEN or WHATSAPP_PHONE_NUMBER_ID is missing")
        r = httpx.post(
            f"https://graph.facebook.com/{settings.whatsapp_api_version}/{settings.whatsapp_phone_number_id}/messages",
            headers={"Authorization": f"Bearer {settings.whatsapp_token}"}, timeout=20,
            json={"messaging_product": "whatsapp", "to": member.phone.lstrip("+"), **payload})
        raise_for_rejection(r)
        return r.json()["messages"][0]["id"]

    def send_outreach(self, member: Member, contact: Contact) -> str:
        # Free text only works within 24h of the member's last message.
        follow_up = contact.purpose == "follow_up"
        last = member.last_whatsapp_inbound_at
        if last and utcnow() - last < timedelta(hours=23):
            text = follow_up_text(member, contact) if follow_up else outreach_text(member)
            return self._post(member, {"type": "text", "text": {"body": text}})
        if follow_up:
            template, values = settings.whatsapp_followup_template, [member.name, member.gym.name, contact.transcript]
        else:
            template = settings.whatsapp_template
            values = [member.name, member.plan.name, f"{member.expiry_date:%d %b %Y}"]
        return self._post(member, {"type": "template", "template": {
            "name": template,
            "language": {"code": settings.whatsapp_template_lang},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": v} for v in values]}]}})

    def reply(self, member: Member, text: str) -> None:
        self._post(member, {"type": "text", "text": {"body": text}})
