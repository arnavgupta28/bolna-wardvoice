"""Create (or update) the WardVoice agents on Bolna and save their ids to server/.env.local.

Usage:  venv/bin/python scripts/bolna_setup.py https://<public-backend-url>

Run it again whenever the public URL changes (e.g. a new tunnel): it updates the doctor agent's tool URLs.
Needs BOLNA_API_KEY in server/.env.local (or the environment). Creates TOOLS_SECRET there if missing.
"""
import os
import re
import secrets
import sys

import httpx
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SERVER, "src"))
ENV = os.path.join(SERVER, ".env.local")
load_dotenv(ENV, override=True)

import bolna  # noqa: E402
from prompts import FAMILY_LANGS  # noqa: E402


def set_env(key: str, value: str) -> None:
    text = open(ENV).read() if os.path.exists(ENV) else ""
    line = f"{key}={value}"
    text = re.sub(rf"^{key}=.*$", line, text, flags=re.M) if re.search(rf"^{key}=", text, re.M) else text.rstrip() + f"\n{line}\n"
    open(ENV, "w").write(text)
    os.environ[key] = value


def upsert(client: httpx.Client, agent_id: str | None, body: dict) -> str:
    if agent_id:
        r = client.put(f"/v2/agent/{agent_id}", json=body)
        if r.status_code < 300:
            return agent_id
        print(f"  update failed ({r.status_code}: {r.text[:200]}); creating a new agent")
    r = client.post("/v2/agent", json=body)
    if r.status_code >= 300:
        sys.exit(f"Create failed for {body['agent_config']['agent_name']}: {r.status_code} {r.text}")
    return r.json()["agent_id"]


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].startswith("https://"):
        sys.exit(__doc__)
    public_url = sys.argv[1].rstrip("/")
    key = os.getenv("BOLNA_API_KEY") or sys.exit("BOLNA_API_KEY missing in server/.env.local")
    secret = os.getenv("TOOLS_SECRET") or secrets.token_urlsafe(24)
    set_env("TOOLS_SECRET", secret)

    with httpx.Client(base_url=bolna.BOLNA_API, headers={"Authorization": f"Bearer {key}"}, timeout=60) as client:
        doctor = upsert(client, os.getenv("BOLNA_DOCTOR_AGENT_ID"), bolna.doctor_agent(public_url, secret))
        set_env("BOLNA_DOCTOR_AGENT_ID", doctor)
        print(f"doctor agent: {doctor}")

        family = bolna.family_agent_ids()
        for lang in FAMILY_LANGS:
            family[lang] = upsert(client, family.get(lang), bolna.family_agent(lang))
            print(f"family agent ({lang}): {family[lang]}")
        set_env("BOLNA_FAMILY_AGENTS", ",".join(f"{k}:{v}" for k, v in family.items()))
    print(f"Saved ids to {ENV}. Tools are called at {public_url}/tools/<name>.")


if __name__ == "__main__":
    main()
