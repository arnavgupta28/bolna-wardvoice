# Agent Development Guide

WardVoice on **Bolna**: a hands-free voice scribe for doctors on ward rounds, plus a multilingual family
explainer. The voice pipeline (speech-to-text, LLM, voice) runs on Bolna. This repo holds the ward logic, the tool
endpoints Bolna calls, and the web apps.

## System shape

- **`server/`**: Python FastAPI backend (:8000).
  - `src/ward.py`: ward rules and state (also persisted to Supabase when configured).
  - `src/bolna.py`: agent definitions, tool (custom function) definitions, web-call session minting.
  - `src/prompts.py`: doctor and family prompts and greetings.
  - `src/server.py` routes:
    - `POST /bolna/session?persona=doctor|family&language=..&patientId=..` mints a single-use Bolna web-call
      session (the `bn-` key stays on the server).
    - `POST /tools/{name}`: the ten ward tools Bolna calls mid-call. Requires `Authorization: Bearer $TOOLS_SECRET`.
    - `/ward/*`: state polled by the apps and the touch fallback.
  - `scripts/bolna_setup.py <public-url>`: creates or updates the doctor agent and one family agent per language
    on Bolna and writes their ids to `server/.env.local`.
- **`web/`**: Next.js (:3000). Voice uses `@bolna/web-call` in `src/wardvoice/VoiceControl.tsx`. Browser `/api/*`
  calls are Next rewrites to the backend (`web/next.config.ts`).

## How a voice round works

1. The browser creates `BolnaWebCall({ sessionUrl: "/api/bolna/session?..." })`.
2. The backend asks Bolna for a session (`POST /web-call/freeswitch-session`) with `user_data` (date, time, and
   for the family agent, the signed update).
3. When the model calls a tool, Bolna POSTs to `<public-url>/tools/<name>`. Every parameter arrives as a string, and
   `"null"` means not said. `bolna.coerce_args` converts them before `ward.py` runs.
4. The apps poll `/api/ward/state`, so the record updates on screen as the doctor speaks.

## Run locally

```bash
bun run setup                 # once
cloudflared tunnel --url http://localhost:8000   # Bolna must reach /tools/* publicly
cd server && venv/bin/python scripts/bolna_setup.py https://<tunnel-url>   # re-run when the URL changes
bun run dev
```

## Rules

- Never send `BOLNA_API_KEY` to the browser. Sessions are minted server-side only.
- Keep tool logic in `ward.py`. `/tools/*`, the touch fallback, and `mcp_server.py` all go through the same rules.
- When you change a tool's name or parameters, update `bolna.TOOLS` and re-run `bolna_setup.py`.
- If you change env vars, update `server/.env.example`, `render.yaml` and the README together.

## Git conventions

- Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`), lowercase, present tense.
- No AI tool names in commit messages or PR descriptions. No `Co-Authored-By` trailers. No `--no-verify`.
