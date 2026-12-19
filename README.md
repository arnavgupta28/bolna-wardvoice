<p align="center"><img src="docs/brand/wardvoice-logo.svg" width="420" alt="WardVoice"></p>

# WardVoice

**Doctors run ward rounds by voice, so they never touch a tablet with gloved hands. Every field is checked twice, and each family gets a plain-language daily update once the doctor signs off.**

Built on **[Bolna Voice AI](https://platform.bolna.ai)**. The browser talks to a Bolna agent through `@bolna/web-call`, and the agent writes the ward record only through WardVoice's custom functions.

<p align="center">
  <a href="https://bolna-wardvoice-web.onrender.com"><img src="https://img.shields.io/badge/Try_it_live-bolna--wardvoice--web.onrender.com-0B5FFF?style=for-the-badge" alt="Try WardVoice live"></a>
  <a href="https://www.youtube.com/watch?v=DvFn6KTHZfo"><img src="https://img.shields.io/badge/Watch_demo-YouTube-FF0000?style=for-the-badge&logo=youtube&logoColor=white" alt="Watch the demo on YouTube"></a>
</p>

> **Live app:** https://bolna-wardvoice-web.onrender.com
> - Doctor app: [/doctor?as=doctor](https://bolna-wardvoice-web.onrender.com/doctor?as=doctor). Open Bed 12 and tap **Start voice round** (allow the mic).
> - Family app: [/family?as=family](https://bolna-wardvoice-web.onrender.com/family?as=family). Pick a language, then tap **Ask about today's update**.
> - Or sign in at [/signin](https://bolna-wardvoice-web.onrender.com/signin) with the pre-filled demo accounts (Supabase Auth).
>
> It runs on Render's free tier, so the first visit after a quiet spell can take about a minute to wake up.

<p align="center"><img src="docs/screenshots/wardvoice_qr.png" width="180" alt="QR code for https://bolna-wardvoice-web.onrender.com"><br><sub>Scan to open WardVoice on your phone</sub></p>

## Demo video

<p align="center">
  <a href="https://www.youtube.com/watch?v=DvFn6KTHZfo"><img src="https://img.youtube.com/vi/DvFn6KTHZfo/maxresdefault.jpg" width="720" alt="Watch the WardVoice demo on YouTube"></a>
</p>

▶️ **[Watch the demo on YouTube](https://www.youtube.com/watch?v=DvFn6KTHZfo)**

| Doctor app | Voice round | Family app | Family email |
|---|---|---|---|
| <img src="docs/screenshots/03_doctor_home.png" width="200"> | <img src="docs/screenshots/04_round_p1.png" width="200"> | <img src="docs/screenshots/06_family_home.png" width="200"> | <img src="docs/screenshots/08_email.png" width="260"> |

## Problem

On a ward round a doctor examines a patient, then has to record vitals, status, orders and notes. In isolation rooms, ICUs and post-op wards that means taking gloves off or touching a shared tablet, a known cross-contamination route, or writing it up later from memory. Meanwhile families phone the nurses' station all day asking "how is he today?", because nobody has time to tell them.

## Solution

WardVoice is a phone app with two logins:

- **Doctor app.** The doctor says "Bed 12". The agent reads back the name and MRN and waits for "correct" before anything is written. The doctor then dictates naturally ("pulse 88, BP 124 over 78, temp 37.2…"), and the record fills in live on screen: **amber** means captured, **green** means confirmed. Each section is read back and confirmed (layer 1). The whole round is read back before "sign and send" locks it (layer 2).
- **Family app.** After sign-off, consented relatives get a plain-language update by email and in the app: condition, the doctor's note for the family, vitals and the plan. The internal clinical note is never sent.

Safeguards built into the tools, not just the prompt:
- Nothing is written before the identity is confirmed.
- Vitals are range-checked: impossible values are rejected, abnormal ones are flagged for a re-check, and °F is converted to °C.
- Condition, consciousness, diet and mobility only accept values from fixed lists. Orders are typed (kind and action). Only the two notes are free text.
- **Deteriorating or critical:** the family email is held and the patient is added to the doctor's "call the family" list. Bad news is never delivered by email.
- **No consent on file:** nothing is sent.
- Every change is audit-logged with `via=voice` or `via=touch`. Every field also has a touch fallback that follows the same rules.

## Agentic workflow (Initiate → Plan → Execute → Adapt → Confirm)

| Stage | What happens |
|---|---|
| Initiate | The doctor taps **Start voice round** and says "Bed 12." |
| Plan | The LLM maps speech to the round's fixed sequence (identity → vitals → status → orders → notes → sign) and works out which section each utterance belongs to. |
| Execute | Bolna custom-function calls: `select_patient`, `confirm_identity`, `record_vitals`, `set_status`, `add_order`, `remove_order`, `set_notes`, `confirm_section`, `read_back`, `sign_and_send`. A typical round makes 12 or more coordinated calls. |
| Adapt | Tools refuse or flag: implausible vitals, writes before identity is confirmed, an unknown bed, signing with unconfirmed sections. They return `out_of_range` flags for abnormal values, and hold the email for critical patients. The agent asks the doctor to re-check or confirm instead of guessing. Touch edits revert a section to amber. |
| Confirm and follow up | `sign_and_send` requires explicit doctor confirmation. It locks the record, writes the audit entry, builds the family report, and emails consented relatives (or holds it). |

## How we use Bolna

- **Agents from code.** `server/scripts/bolna_setup.py` creates or updates one doctor scribe agent and six family explainer agents through the Bolna API, and saves their ids. The definitions live in `server/src/bolna.py`.
- **Web call in the browser.** The round screen starts the call with `@bolna/web-call` (`web/src/wardvoice/VoiceControl.tsx`). The backend mints a short-lived, single-use session (`POST /bolna/session`), so the Bolna API key never reaches the browser. The session carries `user_data` such as today's date and, for families, the signed update.
- **Custom functions are the ward tools.** Each of the 10 tools is a Bolna custom function: a JSON schema plus `POST /tools/<name>` on our FastAPI server, protected by a shared secret (`TOOLS_SECRET`). Bolna sends every parameter as a string, so `bolna.coerce_args` converts them back to typed values before the ward rules in `server/src/ward.py` run.
- **Pipeline.** Deepgram `nova-3` speech-to-text for the doctor (endpointing tuned for short replies like "yes" and "bed 12"), OpenAI `gpt-5.4-mini` as the LLM, and Sarvam `bulbul:v3` (voice Suhani) for every spoken read-back.

| Piece | Bolna setting |
|---|---|
| LLM | OpenAI `gpt-5.4-mini` (override with `BOLNA_LLM_MODEL`) |
| Speech-to-text | Deepgram `nova-3` for English, Sarvam `saaras:v4` for Indian languages |
| Voice | Sarvam `bulbul:v3`, voice Suhani, in every language |
| Tools | 10 custom functions → `POST /tools/<name>`, protected by `TOOLS_SECRET` |

## Family voice assistant (multilingual)

The family app has a second voice agent, **"Questions about these words?"**, that explains the signed update in plain language: what SpO₂ 96% means, what "oral antibiotics" means, what today's plan involves.

- **Choose a language on the first visit:** English, हिन्दी, ಕನ್ನಡ, தமிழ், বাংলা or मराठी. The choice is remembered and can be changed on the card. Each language is its own Bolna agent.
- **Read-only by design:** the family agents have **no tools**, so they cannot change the clinical record. Their only knowledge is the latest *signed and sent* report for that patient (`family_context()` in `server/src/server.py`), passed in when the session is minted. The internal clinical note is never included.
- **Guard-rails in the prompt:** no diagnosis, prognosis or dose advice, and nothing that isn't in the update. For anything else it points the family to the doctor or the ward desk.
- The code is in `FAMILY_LANGS` / `FAMILY_INSTRUCTIONS` (`server/src/prompts.py`), `family_agent()` (`server/src/bolna.py`) and `web/src/wardvoice/FamilyAssistant.tsx`.

## Screens

| Landing | Sign in | Doctor home | Voice round (signed) |
|---|---|---|---|
| <img src="docs/screenshots/01_landing.png" width="200"> | <img src="docs/screenshots/02_signin.png" width="200"> | <img src="docs/screenshots/03_doctor_home.png" width="200"> | <img src="docs/screenshots/04_round_p1.png" width="200"> |

| Family reports (doctor) | Family home | Daily updates | Email |
|---|---|---|---|
| <img src="docs/screenshots/05_reports.png" width="200"> | <img src="docs/screenshots/06_family_home.png" width="200"> | <img src="docs/screenshots/07_family_updates.png" width="200"> | <img src="docs/screenshots/08_email.png" width="260"> |

Design language: light neumorphic cards (`#E9EBEE` / `#F5F6F8`), primary blue `#0B5FFF`, **amber = captured**, **green = confirmed**, red only for critical or out-of-range values; 28px radius, pill buttons, Instrument Sans display type. Tokens live in `web/tailwind.config.js` (`colors.wv.*`).

**Design catalogue:** [docs/DESIGN.md](docs/DESIGN.md) has the logo, colour and type, every illustration (DNA helix, heart, lungs, hip bone, blood cells, stethoscope, ECG, care badge) and where each one is used.

| <img src="docs/design/figures/dna-helix.svg" width="90"> | <img src="docs/design/figures/heart.svg" width="90"> | <img src="docs/design/figures/lungs.svg" width="90"> | <img src="docs/design/figures/bone.svg" width="90"> | <img src="docs/design/figures/blood-cells.svg" width="90"> | <img src="docs/design/figures/stethoscope.svg" width="90"> | <img src="docs/design/figures/care-badge.svg" width="70"> |
|---|---|---|---|---|---|---|

## Tech stack

| Layer | Technology | Role |
|---|---|---|
| Voice agent | **Bolna Voice AI** | Turn-taking, interruptions, STT → LLM → TTS pipeline, custom-function calls |
| In-browser call | **`@bolna/web-call`** | Doctor's mic and agent voice in the round screen, family assistant |
| Speech-to-text | Deepgram `nova-3`, Sarvam `saaras:v4` (through Bolna) | English for the doctor; Indian languages for families |
| LLM | OpenAI `gpt-5.4-mini` (through Bolna) | Plans and calls the tools |
| Text-to-speech | **Sarvam `bulbul:v3`** (through Bolna) | Every spoken read-back, in every language |
| Tools | Bolna custom functions → FastAPI `/tools/*` | 10 ward-round tools |
| Backend | FastAPI | Session minting, tools, ward record, REST, email |
| Frontend | Next.js 16, React 19, Tailwind | Doctor and family phone apps |
| Persistence and login | Supabase (optional) | Ward state snapshot, email/password sign-in |
| Email | Resend or SMTP (preview-only fallback) | Family update after sign-off |

## Architecture

<img src="docs/screenshots/architecture.png" width="800">

```
Doctor phone app (Next.js)                    Family phone app (Next.js)
  │ @bolna/web-call (mic + voice)                │ GET /ward/state · family web call
  ▼                                              ▼
Bolna agent ──── custom functions ──▶ FastAPI backend (:8000)
  Deepgram → LLM → Sarvam Bulbul      ├─ /bolna/session  single-use web-call session (key stays here)
                                      ├─ /tools/<name>   ward tools, Bearer TOOLS_SECRET
                                      ├─ /ward/*         state, touch actions, email preview
                                      └─ ward.py         validation, sign-off, audit, report, email
```

The UI polls `/ward/state`, so tiles change colour the moment a tool call lands.

## Run it

1. In `server/.env.local`, set `BOLNA_API_KEY` (platform.bolna.ai → Developers → API Keys).
2. `bun run setup`
3. Expose the backend so Bolna can call the tools: `cloudflared tunnel --url http://localhost:8000`
4. Create the agents: `cd server && venv/bin/python scripts/bolna_setup.py https://<tunnel-url>`. This makes the doctor scribe with 10 tools and six family explainers (en, hi, kn, ta, bn, mr), creates `TOOLS_SECRET` if it is missing, and saves the agent ids. Re-run it whenever the tunnel URL changes.
5. `bun run dev`, open http://localhost:3000/doctor?as=doctor, open Bed 12 and tap **Start voice round**.

- Family app: `/family?as=family`
- Reset between demos: `curl -X POST localhost:8000/ward/reset`
- Without a backend, the app runs on offline demo data and labels itself as such.
- Optional real email: `RESEND_API_KEY` (or SMTP) plus `FAMILY_EMAIL_OVERRIDE=<your inbox>`.

Checks:

```bash
cd server && venv/bin/python -m pytest -q    # 24 backend tests
bun run verify:web                           # builds every web route
```

## Deploy on Render

`render.yaml` is a Render Blueprint for two services: `bolna-wardvoice-api` (the Dockerfile: FastAPI) and `bolna-wardvoice-web` (Next.js).

1. Render dashboard → **New → Blueprint** → choose this repo.
2. Enter the secrets it asks for: `BOLNA_API_KEY`, and optionally the Supabase keys.
3. Point the agents at the deployed API: `cd server && venv/bin/python scripts/bolna_setup.py https://bolna-wardvoice-api.onrender.com`.
4. Copy `BOLNA_DOCTOR_AGENT_ID`, `BOLNA_FAMILY_AGENTS` and `TOOLS_SECRET` from `server/.env.local` into the API service and redeploy.
5. If Render renames the API service (e.g. adds a suffix), set `AGENT_BACKEND_URL` on `bolna-wardvoice-web` to its URL and redeploy.

Free instances sleep when idle, so open the API URL once about a minute before a demo.

## Supabase (login and persistence)

Optional. When the keys are not set, the app uses in-memory state and demo sign-in, exactly as in the local demo.

- **Persistence:** `server/src/persistence.py` stores the whole ward state as one `jsonb` snapshot in `ward_state`, written by a background thread after every ward action and restored on startup. Restarts and free-tier sleeps don't lose rounds.
- **Login:** Supabase Auth with email and password (`web/src/lib/supabase.ts`, `web/src/wardvoice/session.ts`). The role (doctor or family) comes from user metadata or `profiles`. The `?as=doctor` / `?as=family` demo links still work.
- **Setup:**
  1. Create a Supabase project and run `supabase/schema.sql` in the SQL editor.
  2. Run `cd server && SUPABASE_URL=… SUPABASE_SERVICE_ROLE_KEY=… venv/bin/python scripts/supabase_seed_users.py` to create the demo doctor (`kavya.rao@wardvoice.demo`) and family user (`anita.kumar@wardvoice.demo`).
  3. Set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` on `bolna-wardvoice-api`, and `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY` on `bolna-wardvoice-web` (redeploy the web service, since these are baked in at build time).

## Future scope

- EHR write-back (FHIR `Observation`, `MedicationRequest`) instead of a single ward snapshot.
- Voice notes attached to the family email in the family's language.
- A phone-call version of the family assistant on a Bolna number, for families without a smartphone.
- Auto-generated nursing shift handover.
- Hospital SSO and per-ward consent management.

## License

**Proprietary. All rights reserved.** See [LICENSE](./LICENSE). No permission is granted to use, copy, modify or host this software without written permission.

Open-source notices are kept in [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md). See [PLAN.md](./PLAN.md) and [DEMO.md](./DEMO.md).
