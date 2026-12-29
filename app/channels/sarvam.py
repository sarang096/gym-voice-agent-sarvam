"""Phone calls through Sarvam Voice Agents (https://docs.sarvam.ai/voice-agents).

The agent lives on Sarvam's website: what it says, its voice and settings, and which version and phone number are in use.
This file only starts calls with it and reads how they went. What to set up there is in agent/sarvam.md.
"""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from ..config import settings
from ..models import Contact, Member, utcnow
from ..security import call_token
from .base import Rejected, RetryLater, raise_for_rejection

API = "https://apps.sarvam.ai/api"


def _get(path: str, **params) -> dict:
    r = httpx.get(f"{API}/{path}", params=params, headers={"X-API-Key": settings.sarvam_api_key}, timeout=20)
    raise_for_rejection(r)
    return r.json()


def _agent() -> dict:
    """The agent, version and phone number to call with: whatever the deployment on Sarvam's website says right now."""
    live = _get(f"app-authoring/v1/orgs/{settings.sarvam_org_id}/workspaces/{settings.sarvam_workspace_id}"
                f"/deployments/{settings.sarvam_deployment_id}")
    lines = [(c["connection_id"], number) for c in live["connection_configs"]
             for number in c.get("phone_numbers") or [c.get("agent_phone_number")] if number]  # their docs show both
    if not lines:
        raise Rejected("The deployment on Sarvam's website has no phone number")
    return {"app_id": live["app_id"], "app_version": live["app_version"],
            "connection_config": {"connection_id": lines[0][0], "agent_phone_number": lines[0][1]}}


def facts(member: Member, contact: Contact) -> dict[str, str]:
    """What the agent knows about this call. Every key is an input variable of the agent on Sarvam."""
    new = member.status == "new"  # no plan yet, and the instructions say what "none" means
    return {
        "contact_id": contact.id,
        "gym_name": member.gym.name,
        "member_name": member.name,
        "plan_name": "none" if new else member.plan.name,
        "expiry_date": "none" if new else f"{member.expiry_date:%d %B %Y}",
        "visits_last_30_days": str(member.visits_last_30_days),
        "call_purpose": contact.purpose,
        "today": f"{datetime.now(ZoneInfo(member.gym.timezone)):%A %Y-%m-%d}",
    }


def _transcript(turns) -> str:
    """One line per turn, because the opt-out check only reads lines that start with "user:"."""
    return "\n".join(f"{'user' if role == 'user' else 'assistant'}: {' '.join((text or '').split())}" for role, text in turns)


def from_webhook(p: dict) -> dict:
    """What Sarvam sends once per call, when it is over, whether or not anyone picked up. For calls.apply_result()."""
    answered_by = (p.get("final_agent_variables") or {}).get("answered_by")  # an output variable, see agent/sarvam.md
    return {"status": p.get("status"), "call_id": p.get("attempt_id"), "problem": p.get("failure_reason"),
            "voicemail": str(answered_by).strip().lower() == "voicemail",
            "transcript": _transcript((t.get("role"), t.get("en_text")) for t in p.get("interaction_transcript") or [])}


def fetch_result(contact: Contact) -> dict | None:
    """The same, for a call whose webhook never arrived. None: Sarvam doesn't list that call."""
    calls = f"analytics/v1/{settings.sarvam_org_id}/{settings.sarvam_workspace_id}/{_agent()['app_id']}"

    def find(what: str, field: str, value: str, **more) -> list[dict]:
        # Times without an offset are read as UTC, like every time in the database
        return _get(f"{calls}/{what}", start_datetime=(contact.sent_at - timedelta(hours=1)).isoformat(),
                    end_datetime=utcnow().isoformat(), **more,
                    filter_conditions=json.dumps([{"field": field, "operator": "equals", "value": value}]))["items"]

    found = find("attempts", "attempt_id", contact.provider_id)
    if not found:
        return None
    call, turns = found[0], []
    if call.get("interaction_id"):  # only a call that connected has one
        # Not their transcripts endpoint: it keeps the language that was spoken, and the opt-out check reads English
        talk = find("interactions", "interaction_id", call["interaction_id"], include_transcript=True)[0]
        turns = [(t["role"], t["text"]) for t in talk["translate_transcript"]]
    problem = call.get("failure_reason")
    return {"status": call.get("connectivity_status"), "problem": None if problem == "NO_FAILURE_REASON" else problem,
            "voicemail": call.get("ended_by") == "VOICEMAIL", "transcript": _transcript(turns)}


class SarvamVoice:
    name = "voice"

    def send_outreach(self, member: Member, contact: Contact) -> str:
        if missing := settings.sarvam_problems():
            raise Rejected("; ".join(missing))
        try:
            agent = _agent()
        except (httpx.HTTPError, KeyError, ValueError) as e:  # nothing has gone out yet, so trying again later is safe
            raise RetryLater(f"Can't read the deployment on Sarvam: {type(e).__name__}")
        r = httpx.post(
            f"{API}/outbounds/v1/orgs/{settings.sarvam_org_id}/workspaces/{settings.sarvam_workspace_id}/outbounds",
            headers={"X-API-Key": settings.sarvam_api_key}, timeout=20, json={
                "app_config": {**agent, "agent_variables": facts(member, contact)},
                "user_config": {"user_phone_number": member.phone},
                "webhook_config": {
                    "url": f"{settings.public_url.rstrip('/')}/webhooks/sarvam",
                    "metadata": {"contact_id": contact.id, "token": call_token(contact.id)},
                },
            })
        raise_for_rejection(r)
        return r.json()["attempt_id"]

    def reply(self, member: Member, text: str) -> None:
        raise NotImplementedError("Voice replies happen inside the call")
