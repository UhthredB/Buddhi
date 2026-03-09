# Buddhi 🧠📞

> *An AI assistant anyone can call — no smartphone, no app, no data plan needed.*

Buddhi is a voice AI accessible through an ordinary phone call. Dial the number, speak in Hindi or English (or Hinglish), and get intelligent, conversational answers back — instantly — in your own language. Built in 48 hours at the **AIGIxZo Build Sprint #1** at Zo House Bangalore.

---

## What It Does

- **Answer questions over a phone call** — general knowledge, health info, government schemes, calculations, translations, directions, and more.
- **Speak naturally in Hindi or English** — language is auto-detected from what the caller says; the AI responds in kind. Hinglish is handled gracefully.
- **Works on any phone** — landlines, feature phones, basic smartphones. No internet data required on the caller's side; it's a regular PSTN call.
- **Free-tier usage tracking** — each phone number gets a configurable number of free minutes per month. Usage is tracked per-number in Supabase. When minutes near zero, a warning is played mid-call.

---

## Architecture

```
Caller (phone)
    │  PSTN call
    ▼
Twilio (voice gateway)
    │  Twilio Media Streams (mulaw 8kHz audio over WebSocket)
    ▼
Buddhi (FastAPI server on Railway)
    ├─ STT: Deepgram Nova-3 (multilingual, streaming, 200ms endpointing)
    ├─ LLM: Claude Haiku 4.5 via Anthropic (≤200 tokens, per-call conversation history)
    └─ TTS: Google Cloud Neural2 (hi-IN-Neural2-A / en-US-Neural2-J → mulaw 8kHz)
    │  Audio back over WebSocket → Twilio → caller
    ▼
Supabase (usage_tracking table + atomic upsert RPC)
```

**Call flow:**
1. Caller dials the Twilio number.
2. Twilio calls the `/voice` webhook → Buddhi checks remaining free minutes.
   - If limit reached: plays a pre-synthesised message and hangs up.
   - Otherwise: connects the call to the `/media-stream` WebSocket.
3. Twilio streams raw mulaw audio to Buddhi in real time.
4. Buddhi forwards audio to Deepgram, which returns final transcripts (~200ms silence window).
5. Each transcript triggers Claude Haiku, which generates a short (≤3 sentence) voice-appropriate reply.
6. The reply is synthesised by Google TTS, converted to mulaw, and streamed back to the caller.
7. A background monitor checks usage every 30 s and announces a 2-minute warning or cuts the call at the limit.
8. On call end, Twilio posts to `/call-status` — Buddhi records the authoritative call duration to Supabase.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Voice gateway | Twilio (Media Streams, TwiML) |
| STT | Deepgram Nova-3 (`language=multi`, streaming WebSocket) |
| LLM | Anthropic Claude Haiku 4.5 |
| TTS | Google Cloud Text-to-Speech Neural2 |
| Backend | Python 3.11+, FastAPI, Uvicorn |
| Database | Supabase (PostgreSQL) |
| Deployment | Railway (Procfile) |

---

## Project Structure

```
buddhi/
├── main.py           # FastAPI app — Twilio webhooks & WebSocket endpoint
├── pipeline.py       # AudioPipeline — orchestrates STT → LLM → TTS per call
├── stt.py            # Deepgram streaming STT (raw websockets, no SDK)
├── llm.py            # ConversationManager — Claude Haiku calls, history trimming
├── tts.py            # Google TTS synthesis → mulaw, in-memory audio cache
├── prompts.py        # System prompt + all bilingual static phrases
├── usage.py          # Supabase usage read/write (fail-open on DB error)
├── config.py         # Typed env-var loader (fails fast on missing vars)
├── supabase_schema.sql  # DB schema + atomic upsert_usage() function
├── requirements.txt
├── Procfile          # Railway: uvicorn main:app --host 0.0.0.0 --port $PORT
└── .env.example
```

---

## Getting Started

### Prerequisites

- Python 3.11+
- A [Twilio](https://twilio.com) account with a phone number
- A [Deepgram](https://deepgram.com) API key
- An [Anthropic](https://console.anthropic.com) API key
- A [Google Cloud](https://cloud.google.com) project with Text-to-Speech API enabled, and a service account JSON key
- A [Supabase](https://supabase.com) project

### 1. Set Up the Database

Run `supabase_schema.sql` in your Supabase SQL editor. This creates the `usage_tracking` table and the `upsert_usage()` atomic function.

### 2. Configure Environment Variables

Copy `.env.example` to `.env` and fill in your credentials:

```bash
cp .env.example .env
```

| Variable | Description |
|---|---|
| `TWILIO_ACCOUNT_SID` | Twilio account SID |
| `TWILIO_AUTH_TOKEN` | Twilio auth token |
| `DEEPGRAM_API_KEY` | Deepgram API key |
| `ANTHROPIC_API_KEY` | Anthropic API key |
| `GOOGLE_CREDENTIALS_JSON` | Full JSON content of your GCP service account key |
| `SUPABASE_URL` | Your Supabase project URL |
| `SUPABASE_KEY` | Supabase `service_role` or `anon` key |
| `FREE_TIER_MINUTES` | Minutes per phone number per month (default: `10`) |
| `SERVER_URL` | Public URL of your deployed server (e.g. Railway URL) |

### 3. Install Dependencies & Run Locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Use [ngrok](https://ngrok.com) to expose your local server: `ngrok http 8000`

### 4. Configure Twilio

In your Twilio phone number settings:
- **Voice webhook (POST):** `https://<your-server>/voice`
- **Call status callback (POST):** `https://<your-server>/call-status`
- **Stream protocol:** WebSocket (configured automatically via TwiML)

### 5. Deploy to Railway

Push to GitHub and connect to Railway. Set all environment variables in the Railway dashboard. The `Procfile` handles the start command automatically.

---

## Design Decisions

**Why Deepgram `nova-3` with `language=multi`?**  
Nova-3 handles Hindi-English code-switching in a single stream without requiring manual language selection. 200ms endpointing is tuned for natural conversational pauses over PSTN audio quality.

**Why Claude Haiku 4.5?**  
Low latency at low cost. The system prompt enforces ≤3 sentence answers — phrasing constraints that are essential for voice (callers can't re-read). Conversation history is trimmed to 10 turns to keep token counts bounded.

**Why Google TTS Neural2 instead of a faster API?**  
Neural2 voices (`hi-IN-Neural2-A`, `en-US-Neural2-J`) produce natural, warm speech that works well for a general-public audience. Responses are cached in memory so repeated phrases (greetings, warnings) add zero latency after the first synthesis.

**Fail-open on usage DB errors:** If Supabase is unreachable during a `get_usage()` call, the call is allowed through rather than blocking the caller. Usage is still recorded on call end.

---

## API Reference

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Health check, returns `{"status": "ok"}` |
| `/voice` | POST | Twilio webhook — checks usage, returns TwiML |
| `/media-stream` | WebSocket | Twilio Media Stream — real-time audio I/O |
| `/call-status` | POST | Twilio status callback — records call duration |

---

## Free Tier Logic

- Each unique phone number gets `FREE_TIER_MINUTES` minutes per calendar month.
- Usage is tracked in Supabase per `(phone_number, month_key)` pair.
- A 2-minute warning is played mid-call when less than 2 minutes remain.
- When the limit is hit mid-call, the system speaks a limit message and stops the pipeline.
- Twilio's `CallDuration` in the `/call-status` callback is used as the authoritative source for usage; the pipeline also records on `stop()` as a fallback.

---

## Built At

**AIGIxZo Build Sprint #1** — Zo House Bangalore, March 7–8, 2026  
Powered by Zo World & AI Grants India
