"""Checks the Bolna -> backend function calls without placing a phone call (no credits used).

It reads your agent's live function settings from Bolna, makes a throwaway "call in progress"
for one member, then sends each function request exactly the way Bolna would:
same URL, same headers (secret), same body template. Afterwards it deletes the throwaway call.

    .venv\\Scripts\\python scripts\\check_bolna_tools.py                   # through ngrok, like Bolna
    .venv\\Scripts\\python scripts\\check_bolna_tools.py --base http://localhost:8000
    .venv\\Scripts\\python scripts\\check_bolna_tools.py --member 9 --accept

--accept also tests accept_offer. That really accepts the offer for that member, so it is off by default.
What this cannot check: whether the AI fills in the right values during a real conversation.
"""
import argparse
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import delete, select  # noqa: E402

from app.config import settings  # noqa: E402
from app.models import Contact, Member, Offer, SessionLocal, utcnow  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--base", help="send to this host instead of the URL saved in Bolna, e.g. http://localhost:8000")
ap.add_argument("--member", type=int, help="member id to test with (default: the first member)")
ap.add_argument("--accept", action="store_true", help="also test accept_offer (really accepts the offer)")
args = ap.parse_args()
sys.stdout.reconfigure(encoding="utf-8")  # offers contain ₹, which the Windows console can't print by default

if not (settings.bolna_api_key and settings.bolna_agent_id):
    sys.exit("BOLNA_API_KEY and BOLNA_AGENT_ID must be set in .env")
r = httpx.get(f"https://api.bolna.ai/v2/agent/{settings.bolna_agent_id}", timeout=20,
              headers={"Authorization": f"Bearer {settings.bolna_api_key}"})
r.raise_for_status()
api_tools = r.json()["tasks"][0]["tools_config"]["api_tools"]
schemas = {t["name"]: t for t in api_tools["tools"]}
params = api_tools["tools_params"]

problems = []
for name, t in schemas.items():  # settings that break calls before any request is sent
    props = t["parameters"]["properties"]
    for key, tmpl in (params.get(name, {}).get("param") or {}).items():
        if key not in props:
            problems.append(f"{name}: body field '{key}' is not listed in its parameters")
    for key, p in props.items():
        if "{" in p.get("description", ""):
            problems.append(f"{name}.{key}: description contains a variable {p['description']!r}; "
                            "the AI may send it literally")

with SessionLocal() as db:
    m = db.get(Member, args.member) if args.member else db.scalar(select(Member).order_by(Member.id))
    if not m:
        sys.exit("No such member")
    c = Contact(gym_id=m.gym_id, member_id=m.id, channel="voice", purpose="renewal", status="sent", note="tool-check",
                for_expiry=m.expiry_date, sent_at=utcnow())
    db.add(c)
    db.commit()
    contact_id = c.id
    print(f"Testing as member {m.id} ({m.name}) of {m.gym.name}, throwaway call {contact_id}\n")

values = {"contact_id": contact_id, "reason": "price", "outcome": "undecided", "callback_date": "none"}
order = ["get_eligible_offers"] + (["accept_offer"] if args.accept else []) + ["log_outcome"]
results = {}
try:
    for name in order:
        if name not in params:
            problems.append(f"{name}: not set up on the Bolna agent")
            continue
        p = params[name]
        url = p["url"]
        if args.base:
            url = args.base.rstrip("/") + urlsplit(url).path
        body = {k: (v % values if isinstance(v, str) else v) for k, v in (p.get("param") or {}).items()}
        try:
            resp = httpx.request(p["method"], url, json=body, headers=p.get("headers") or {}, timeout=20)
        except httpx.HTTPError as e:
            results[name] = False
            print(f"FAIL {name}: could not reach {url} ({e.__class__.__name__}). Is the server / ngrok running?")
            continue
        ok = resp.status_code == 200
        results[name] = ok
        print(f"{'OK  ' if ok else 'FAIL'} {name}: {resp.status_code} {resp.text[:300]}")
        if name == "get_eligible_offers" and ok:
            offers = resp.json().get("offers") or []
            if offers:
                values["offer_id"] = offers[0]["offer_id"]
            elif args.accept:
                print("     no offers came back, so accept_offer will fail")
finally:
    with SessionLocal() as db:
        if not args.accept:  # an accepted offer is real; leave it for the owner to see
            db.execute(delete(Offer).where(Offer.contact_id == contact_id))
            db.execute(delete(Contact).where(Contact.id == contact_id))
            db.commit()

print()
for p in problems:
    print("WARN", p)
hint = {401: "secret in Bolna headers does not match TOOL_SECRET in .env",
        404: "wrong URL, or the call could not be found"}
if all(results.values()) and results:
    print("All function calls reached the backend and worked.")
else:
    sys.exit("Some function calls failed. A 401 means " + hint[401] + "; a 404 means " + hint[404] + ".")
