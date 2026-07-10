# ElevenLabs Agent Setup Guide

This guide walks you through setting up the voice agent on ElevenLabs' Conversational AI
platform (free tier is enough for a demo — no telephony/Twilio required).

## Overview

Unlike a platform that pushes call data to you asynchronously, ElevenLabs agents call your
backend directly as **tools** — including reporting the outcome when the call ends. The flow:

```
Browser widget (public, no login)
      ↓ WebRTC, direct to ElevenLabs — no backend involved
ElevenLabs Agent: "Carrier Sales Agent"
├── Tool: verify_carrier      ──▶ POST /api/v1/carriers/verify
├── Tool: search_loads        ──▶ POST /api/v1/loads/search
├── Tool: evaluate_offer      ──▶ POST /api/v1/negotiation/evaluate
├── System tool: Transfer to number   (built into ElevenLabs — no backend call)
└── Tool: call_complete       ──▶ POST /api/v1/calls/complete
```

`call_complete` is called by the agent itself at the end of every call, with the LLM filling in
the outcome/rate/sentiment fields — the backend does its own rule-based analysis from there
(see `api/routes/calls.py`). There's no separate "AI Extract" or "AI Classify" step to configure.

---

## Step 1: Create the agent

1. Sign up at [elevenlabs.io](https://elevenlabs.io) (free tier).
2. Go to **Agents** → **Create an agent** → start from blank.
3. Name it `Carrier Sales Agent`.
4. Under **System prompt**, paste the contents of
   [`prompts/carrier_agent.md`](../prompts/carrier_agent.md) — keep editing it there, not here,
   so you can iterate on behavior without touching this guide.
5. Set the first message to something like: *"Grüß Gott, hier ist Lena von Alpenland
   Logistik. Danke für Ihren Anruf!"*
6. Under **Voice**, pick a German-capable voice and set the agent language to German with
   English as an additional language (the prompt tells the agent to switch when the caller
   speaks English).

---

## Step 2: Add the webhook tools

In the agent's **Tools** section, add each of these as a **Webhook** tool
(`https://YOUR-BACKEND-URL` is your Railway/deployed URL, or an ngrok tunnel for local testing).
For each tool, add a custom header `X-API-Key` set to your backend's `API__API_KEY` (store it
once as a secret under **Workspace Auth Connections**, then reuse it across tools).

### Tool 1: verify_carrier

| Field | Value |
|---|---|
| Method | `POST` |
| URL | `https://YOUR-BACKEND-URL/api/v1/carriers/verify` |

Body parameters (LLM-populated):

```json
{
  "vat_id": { "type": "string", "description": "The carrier's EU VAT ID with country prefix (e.g. DE143454214 or ATU12345678)" }
}
```

### Tool 2: search_loads

| Field | Value |
|---|---|
| Method | `POST` |
| URL | `https://YOUR-BACKEND-URL/api/v1/loads/search` |

Body parameters:

```json
{
  "origin_city": { "type": "string", "description": "City where carrier wants to pick up" },
  "origin_country": { "type": "string", "description": "Two-letter country code for origin (e.g. DE, AT, PL)" },
  "destination_city": { "type": "string", "description": "City where carrier wants to deliver" },
  "destination_country": { "type": "string", "description": "Two-letter country code for destination" },
  "equipment_type": { "type": "string", "description": "curtainsider, box, reefer, flatbed, mega_trailer, low_loader, tanker, van, etc." },
  "max_results": { "type": "integer", "description": "Maximum number of loads to return (default 5)" }
}
```

### Tool 3: evaluate_offer

| Field | Value |
|---|---|
| Method | `POST` |
| URL | `https://YOUR-BACKEND-URL/api/v1/negotiation/evaluate` |

Body parameters:

```json
{
  "load_id": { "type": "string", "description": "The load being negotiated" },
  "carrier_vat_id": { "type": "string", "description": "Carrier's VAT ID" },
  "carrier_offer": { "type": "number", "description": "The rate the carrier is asking for in EUR" },
  "current_round": { "type": "integer", "description": "Current negotiation round (1, 2, or 3)" },
  "loadboard_rate": { "type": "number", "description": "The original posted rate for the load" }
}
```

Required: `load_id`, `carrier_vat_id`, `carrier_offer`, `loadboard_rate`.

### Tool 4: call_complete

| Field | Value |
|---|---|
| Method | `POST` |
| URL | `https://YOUR-BACKEND-URL/api/v1/calls/complete` |

Body parameters — the agent should call this once, right before ending the call or handing off
to a rep, filling in whatever it knows:

```json
{
  "outcome": { "type": "string", "description": "One of: load_booked, price_agreed_transfer, no_agreement, carrier_ineligible, no_matching_loads, carrier_hung_up, call_dropped" },
  "run_id": { "type": "string", "description": "Use the current conversation ID" },
  "caller_number": { "type": "string", "description": "Caller's phone number if this was a phone call" },
  "call_duration_seconds": { "type": "integer", "description": "Approximate call length in seconds" },
  "carrier_vat_id": { "type": "string", "description": "Carrier's VAT ID" },
  "carrier_name": { "type": "string", "description": "Carrier company name" },
  "load_id": { "type": "string", "description": "Load ID discussed or booked" },
  "agreed_rate": { "type": "number", "description": "Final agreed rate in EUR, if any" },
  "transcript": { "type": "string", "description": "Short summary of what was discussed" },
  "sentiment": { "type": "string", "description": "One of: positive, neutral, negative" }
}
```

Required: `outcome`.

---

## Step 3: Add the transfer system tool

Instead of a webhook, use ElevenLabs' built-in **Transfer to number** system tool (Tools →
System tools) so the agent can hand the call to a real rep once a deal is agreed. Configure the
destination number in the tool settings and reference it in the system prompt's "TRANSFER OR
CLOSE" step in place of a `transfer_to_rep` webhook call.

---

## Step 4: Make the agent public

Widgets require a **public** agent with authentication disabled — under the agent's
**Security** settings, turn off "Enable authentication". This is safe here: the agent itself
holds no secrets, and every tool call to your backend is authenticated separately via the
`X-API-Key` header configured in Step 2.

---

## Step 5: Wire up your backend

1. Copy the **Agent ID** from the agent's dashboard URL (`.../agents/<agent_id>`).
2. Set `ELEVENLABS__AGENT_ID=<agent_id>` in your backend `.env`.
3. Restart the backend.

---

## Step 6: Test it

Open `web/test-call.html` directly in a browser (double-click, or `open web/test-call.html`),
point "Backend API URL" at your running backend, and reload — it fetches `/api/v1/voice/config`,
mounts the real `<elevenlabs-convai>` widget, and you can place a call straight from the page.
No SDK, no token exchange, no paid platform account.

You can also test the agent directly from the ElevenLabs dashboard's built-in call simulator
before wiring up the widget at all.

---

## Troubleshooting

### Widget shows nothing / console error about the agent
- Confirm "Enable authentication" is off — widgets only work with public agents.
- Double check `ELEVENLABS__AGENT_ID` matches the agent you published, and that the backend was
  restarted after setting it.

### Tools not responding / agent says it can't check something
- Verify your backend is reachable from the internet (not `localhost` — use ngrok or your
  deployed URL).
- Check the `X-API-Key` header is attached to each tool, matching `API__API_KEY` in `.env`.
- Test the endpoints directly with curl first, independent of the agent.

### Dashboard never shows the call
- The agent has to actually call `call_complete` before ending the call — check the system
  prompt's "TRANSFER OR CLOSE" step tells it to do so, and check ElevenLabs' conversation logs
  to see whether the tool call was attempted and what it returned.

---

## Next steps

1. Deploy your backend (Railway, Render, etc.) and swap in the real URL for all four tools.
2. Check your current free-tier minutes/credits in the ElevenLabs dashboard before a live demo.
3. Optionally add a phone number (Twilio/SIP) later — the same four tools work unchanged for
   phone calls, no backend changes needed.
