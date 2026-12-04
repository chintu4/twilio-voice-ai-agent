# Maya — Real-Time Voice & SMS Dispatch Agent

Built for the **[Twilio Voice AI Hackathon](https://twilio.devpost.com/)** (**Track 1: The Voice AI Agent**) using the official **[Twilio Agent Connect (TAC)](https://github.com/twilio/twilio-agent-connect-python)** starter template, **ConversationRelay** token streaming, **Twilio Conversation Memory**, and the **OpenAI Agents SDK**.

## What It Does

Maya is a low-latency, interruption-resilient Voice & SMS AI agent that handles real scheduling and dispatch workflows over a live phone call:

- **Sub-second Voice Streaming**: Uses `ConversationRelayProviderConfig(memory_mode="once")` with an async token generator (`Runner.run_streamed`) for ~40-50% faster time-to-first-audio.
- **Persistent Caller Memory**: Automatically retrieves and injects caller context via `MemoryPromptBuilder.compose()` so returning callers don't have to repeat themselves.
- **Real Tool Calling**: Checks live slot availability, books appointments, looks up bookings by phone number, reschedules, cancels, and escalates to a human specialist.
- **Multi-Channel Ready**: Runs both `VoiceChannel` and `SMSChannel` on a single `TACFastAPIServer`.

## Architecture

```mermaid
flowchart LR
    Caller["Caller (Phone / SMS)"] -->|Voice / SMS| Twilio["Twilio Voice + ConversationRelay"]
    Twilio -->|"/twiml, /ws, /webhook"| TAC["TACFastAPIServer"]
    TAC -->|Recall & Profile| Memory["Twilio Conversation Memory"]
    TAC -->|Streamed Turn| Agent["OpenAI Agents SDK (Maya)"]
    Agent -->|Tool Calls| Store["SQLite DispatchStore"]
    Agent -->|Token Stream| Twilio
```

## Quickstart

### 1. Clone and install dependencies

```bash
git clone https://github.com/chintu4/twilio-voice-ai-agent.git
cd twilio-voice-ai-agent
uv sync
```

*(Built on top of the [twilio-agent-connect-python](https://github.com/twilio/twilio-agent-connect-python) starter template.)*

### 2. Configure environment variables

```bash
cp .env.example .env
```

Fill in your Twilio credentials (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_API_KEY`, `TWILIO_API_SECRET`, `TWILIO_PHONE_NUMBER`, `TWILIO_CONVERSATION_CONFIGURATION_ID`) and `OPENAI_API_KEY`.

> **Tip from the Devpost Resources Tab**: Free Twilio trial accounts do not include ConversationRelay or Agent Connect. Upgrade your account (or redeem your hackathon $25 promo code in Twilio Console -> Billing -> Redeem promo code).

### 3. Expose your local server with ngrok

```bash
ngrok http 8000
```

Copy your ngrok domain (e.g. `abc123.ngrok.app`, without `https://`) into `TWILIO_VOICE_PUBLIC_DOMAIN` in `.env`.

### 4. Run the agent

```bash
uv run python -m voice_agent.main
```

### 5. Run tests

```bash
uv run pytest
```

## Devpost Submission Checklist

- [x] Built with **Twilio Agent Connect (TAC)** + **ConversationRelay**
- [x] Public GitHub repository with **MIT License** visible at the top of the repo
- [ ] Record a <3-minute public YouTube demo showing a live call in the first 10-15 seconds
- [ ] Add your live Twilio phone number to the Devpost submission for judges to dial in

## License

MIT License — see [LICENSE](LICENSE).
