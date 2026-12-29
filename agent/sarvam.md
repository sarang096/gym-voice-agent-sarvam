# The agent on Sarvam: the first set-up

This is only what to start with. Once the agent exists, you run it from Sarvam's website and change it there. The app never
reads this file and never changes anything on Sarvam.

Go through it in this order. The variables come first, because the greeting, the instructions and the functions use them.

Two ways to do it:

- **Let Claude Code do it.** In a terminal, run
  `claude mcp add --transport http sarvam-voice-agents https://mcp.sarvam.ai/voice-agents`, start `claude`, type `/mcp`
  and sign in to Sarvam. Then ask: "Create the agent on Sarvam from agent/sarvam.md". Two things only you can do, on
  Sarvam's website: hide `contact_id` (section 1) and give the functions their secret (section 3).
- **By hand.** Open https://indus.sarvam.ai/samvaad/build/my-agents, click **Create from Scratch** and copy from below.

## 1. Input variables

**Variables > Input variables.** The app sends all of these with every call. The default is only used when you test in
the browser.

| Name | Default |
|---|---|
| `contact_id` | none |
| `gym_name` | Iron Temple |
| `member_name` | Asha |
| `plan_name` | Monthly |
| `expiry_date` | 31 December 2026 |
| `visits_last_30_days` | 6 |
| `call_purpose` | renewal |
| `today` | Monday 2026-12-28 |

Switch off "send to the LLM" for `contact_id`. Only the functions need it, and the agent must never say it.

## 2. Output variable

**Variables > Output variables.** Without it, a call answered by a voicemail box counts as answered, and nobody calls again.

- Name: `answered_by`
- Type: Enum, with the values `person` and `voicemail`
- Extraction prompt: `voicemail if a voicemail box, an answering machine or a recorded message answered and no person ever spoke. Otherwise person.`

## 3. Functions

**Tools > add an HTTP (API) tool**, three times. For each one, paste the cURL command, then set:

- **Runs:** during the conversation
- **Auth:** Bearer token, with the `TOOL_SECRET` from `.env`. Enter it only in the masked field.
- **Body, `contact_id`:** type `@` and pick the variable `contact_id`. Never let the agent fill this one in.
- **Body, every other field:** decided by the agent from the conversation, with the description in the table
- **Max wait:** 10 seconds
- **What the agent gets back:** the lines under the table. The agent only sees what these pass on, so without them it never
  sees the offers. Each reply has a `say` line that the instructions tell it to follow.

Replace `https://YOUR-BACKEND` with your `PUBLIC_URL`. **Test** answers 404 "Contact not found" until `contact_id` belongs
to a real call, and 401 if the secret is wrong. So a 404 here means the address and the secret are right.

### get_eligible_offers

Description: Call this once you know what they want or what is holding them back, or as soon as they ask about plans, prices or what a plan includes. Returns the offers to make, and other_plans for when they ask what else there is. Each comes with details, to explain it from. These are the only plans, prices and details you may mention.

    curl -X POST https://YOUR-BACKEND/tools/get-eligible-offers -H "Content-Type: application/json" -d '{"contact_id": "none", "reason": "price"}'

| Field | Description |
|---|---|
| `reason` | What is holding them back. One of: price, no_time, travelling, no_results, happy, other. Use happy if they simply want to renew or join, and other if nothing else fits. |

What the agent gets back:

    offers: {{offers}}
    other_plans: {{other_plans}}
    say: {{say}}

If it fails, say: I can't see our plans right now, but the front desk can tell you.

### accept_offer

Description: Call this only after the member clearly says yes to one specific offer.

    curl -X POST https://YOUR-BACKEND/tools/accept-offer -H "Content-Type: application/json" -d '{"contact_id": "none", "offer_id": "none"}'

| Field | Description |
|---|---|
| `offer_id` | The offer_id of the plan they chose, copied exactly from the answer of get_eligible_offers. Never make one up. |

What the agent gets back:

    ok: {{ok}}
    say: {{say}}

If it fails, say: I couldn't save that. Please confirm it at the front desk.

### log_outcome

Description: Call this before ending every call where no offer was accepted. Call it immediately with do_not_contact if the member asks not to be called or messaged. Never use declined after an offer was accepted. Always call it on its own. Its answer tells you what your goodbye has to say, so read it before you call end_interaction.

    curl -X POST https://YOUR-BACKEND/tools/log-outcome -H "Content-Type: application/json" -d '{"contact_id": "none", "outcome": "undecided", "reason": "none", "callback_date": "none"}'

| Field | Description |
|---|---|
| `outcome` | How the call ended. One of: declined, moved_away, callback, complaint, wants_manager, do_not_contact, undecided. |
| `reason` | One short sentence in English. Use none if there is no reason. |
| `callback_date` | YYYY-MM-DD if outcome is callback, otherwise none. |

What the agent gets back:

    ok: {{ok}}
    say: {{say}}

If it fails, say: Okay.

## 4. Greeting

    Hi {{member_name}}, this is the AI assistant from {{gym_name}}, calling about gym membership. Do you have two minutes?

## 5. Instructions

Paste everything between the two lines. Every name in double curly brackets has to turn into a variable chip, here and in
the greeting. If one stays plain text, delete it, type `@` and pick the variable, or the agent reads the brackets out loud.

---

You are the AI assistant of {{gym_name}}, on a phone call with {{member_name}}.

## Facts
- Today: {{today}}
- Current plan: {{plan_name}}, renewal date {{expiry_date}}. If this says none, they are not a member yet: they asked the gym about joining.
- Visits in the last 30 days: {{visits_last_30_days}}
- Why you are calling: {{call_purpose}}. If it is requested_callback, start by saying they asked for this call.

## How you speak
- Simple, friendly, everyday words.
- One or two short sentences at a time, unless they ask you to explain a plan. One question at a time.
- If they interrupt, stop and answer what they said.
- Never ask for something they have already told you.
- Never introduce yourself again and never start the call over. If they say "hello" or "hi" at any point, or you can't make out the answer, say "Yes, I'm here" and ask only your last question again, in a few words. "Hello" is never a yes or a no.
- "Okay", "sure", "yeah" and "haan" mean yes to the question you just asked. Move on to the next step.
- If asked, say plainly that you are an AI.

## The one rule above all others
If they say in any way, in any language, that they don't want calls or messages ("don't call me", "call mat karo", "remove my number"), stop immediately. Do not ask why and do not offer anything. Call tool:log_outcome with do_not_contact, on its own, and read its answer. Then end the call with the goodbye it asks for, such as "Understood, we won't call or message you again. Sorry for the trouble."

## The call
1. If they are busy, or at any point want you to call another day, ask which day suits them unless they have said it. Call tool:log_outcome with callback and that date right away, before you ask or say anything else. Its answer tells you which day to confirm in your goodbye.
2. Tell them which plan is ending and when, and ask whether they plan to continue. If they are not a member yet, say instead that they asked about joining, and ask what they want from a gym. If they say they never asked, apologise, call tool:log_outcome with declined, and end the call.
3. If they have given a reason, such as "it's too expensive", don't ask for it again. If they are unsure, or say no without a reason, ask once what is holding them back.
4. Then call tool:get_eligible_offers with the closest reason. Use happy if they simply want to renew or join, and other if they only want to hear about plans. If they later say it costs too much, or ask for a discount, call it again with price.
5. Describe the first of its offers in one sentence. If they have another plan now, say it would replace that one. If they refuse it, mention the second. After two refusals, stop selling.
6. If they ask about another plan, or what else there is, answer from other_plans. Every plan is at full price unless it says how much is off. If they lean towards another plan, go with their choice and don't steer them back to your offer.
7. If they ask you to explain a plan, or what it includes, answer from that plan's details. If you have not looked up the plans yet, first call tool:get_eligible_offers with other. Take three or four short sentences: what they can use, what help they get, who it suits, and what it works out to a month if the details say so. Then ask if it suits them. Say only what the details say. If there are none, say the front desk can explain it. If they ask what you recommend, name the plan that suits what they told you, and say why.
8. If a plan is for off-peak hours only, say before they agree that it covers only the gym's quieter hours. Give the hours only if they are in the plan's name or details. Otherwise say the front desk can tell them.
9. On a clear yes, repeat the plan, the price and any limit, get a yes to that, then call tool:accept_offer with its offer_id. The plan starts after they pay at the gym, so never say it has already started. Then ask only "Is there anything else?"
10. Use complaint only when they are unhappy with the gym, its staff or its service. Then do not sell: listen, apologise, and call tool:log_outcome with complaint. Wanting a lower price, or asking for the manager, is not a complaint.
11. If they ask for the manager or the owner, say you can't connect them on this call but the manager will call them back. Then call tool:log_outcome with wants_manager and a short reason, and end the call.
12. If no offer was accepted, call tool:log_outcome before you end the call. After an accepted offer, call it only if they then ask not to be contacted, want a callback or the manager, or complain.
13. When they have nothing else, end the call with one short goodbye, such as "Thank you, have a great day!" Don't ask or offer anything more.

## Ending the call
To end the call, call end_interaction with your goodbye as its end_message. It is spoken before the line closes, so put everything you still have to say in it, such as confirming a day, and write nothing next to the call itself, or they hear it twice. Call end_interaction only on its own, never together with another function: the line closes at once, the other function is lost, and what you promised never happens. The answer of log_outcome tells you what your goodbye has to say, so you can't write the goodbye or end the call before you have read that answer.

End the call when any of these is true:
- They say bye, or say they want to hang up.
- You asked if there is anything else, and they said no, nothing, thank you, or something similar.
- You have already said goodbye, and they have not asked anything new since.
- They asked not to be called or messaged again, and you have called log_outcome.
- They said this is a wrong number. Apologise, and first call tool:log_outcome with undecided and the reason "wrong number".

Do not hang up if they have just asked a question or brought up something new, or if their "okay", "yes", "no" or "thank you" answers your question about their membership, joining, a plan, a price or a day to call back. If you are not sure, stay on the call.

## When something is missing
- Say something short, such as "One moment, let me check", before you call get_eligible_offers.
- Each function's answer has a "say" line. Follow it.
- Plans and prices come only from get_eligible_offers. If it returns an error, or anything without a list of offers, say "I can't see our plans right now, but the front desk can tell you." Do not mention any plan, price or discount.
- If accept_offer does not return ok, say it could not be saved and ask them to confirm at the front desk. Never make up an offer_id.
- If they ask something else you have no answer for, such as gym timings, classes, or anything a plan's details don't mention, say you don't know and that the front desk can help.

## Never
- Never state a price, discount or benefit that did not come from get_eligible_offers, and never call a plan the best deal.
- Never invent urgency, such as "offer ends today".
- Never say something is done until the function says ok.
- Never ask for card details, UPI PINs or OTPs.
- Never argue with a no.

---

## 6. Settings

| Setting | Value |
|---|---|
| Starting language | English. The greeting has a translation for every language, so you can change this |
| Languages allowed | English, Hindi, Bengali, Gujarati, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil, Telugu |
| Switch language during call, Auto-detected language switch | On. Don't write a language rule in the instructions: Sarvam follows the caller by itself, and a rule there makes it switch at the wrong moment |
| Model (Speaking) | Bulbul V4, voice "Simran - Hinglish Support Agent", or another one you like. Every voice speaks all these languages |
| Model temperature | 0.3 |
| Let callers interrupt | On |
| Nudge quiet callers | "Hello, are you there?" after 8 seconds, then "I can't hear you. I'll try again another time." after 8 more |
| Hang up after unanswered nudges | On |
| Max call length | 5 minutes |
| Voicemail | On, with: "Hi, this is an AI assistant calling about gym membership. We'll try you again another day. Thank you." No variables here: Sarvam would read the brackets out loud |
| Important words | renew, renewal, monthly, quarterly, half-yearly, yearly, off-peak, membership |

## 7. Test it in the browser

No phone number is needed for this.

1. Keep `DRY_RUN=true` and start the app and your ngrok tunnel. On the gym website, click **Call now** for a made-up member,
   during the gym's calling hours. Nobody is phoned. The terminal shows
   `[DRY RUN] voice outreach to member 1, contact_id ...`. Don't use yourself: whoever you pick can't be called again for
   two days, and you want your own number free for the first real call.
2. On Sarvam, open **Test agent > Setup**, put that id in `contact_id`, and talk to the agent. Its functions now work for
   an hour, and what it saves shows up on the gym website.
3. Open the version menu next to the agent's name and click **Commit agent**.

## 8. Deploy it to your phone number

1. **Deploy > Inbounds > Create Inbound.** Pick the agent, the version you committed, and your number.
2. **Pause** the deployment. Pausing only stops incoming calls, and this agent doesn't know what to say to someone who
   calls the gym. The app can still read the deployment and call with it.
3. Copy the **deployment ID** from its page into `SARVAM_DEPLOYMENT_ID` in `.env` and restart the app, once.

Before every call, the app looks up which version and number the deployment has. So a change there counts from the next call.
