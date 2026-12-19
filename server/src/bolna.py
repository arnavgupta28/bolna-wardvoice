"""Bolna integration: agent definitions, the WardVoice custom functions, and web-call session minting.

Bolna calls our tools as plain HTTP (POST /tools/<name>), not MCP. Every parameter is declared required and
sent as a string (Bolna fills "%(name)s" templates), so the model passes "null" for anything the doctor did
not say and `coerce_args` turns the strings back into typed values before the ward rules run.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Tuple

import httpx

from prompts import AGENT_GREETING, AGENT_INSTRUCTIONS, FAMILY_INSTRUCTIONS, FAMILY_LANGS

BOLNA_API = "https://api.bolna.ai"
VOICE = {"voice": "Suhani", "voice_id": "suhani", "model": "bulbul:v3"}  # Sarvam v3: one voice, every language
LLM = {"provider": "openai", "model": os.getenv("BOLNA_LLM_MODEL", "gpt-5.4-mini"), "max_tokens": 400, "temperature": 1}

# name -> (description, {param: (type, description, enum|None)})
Param = Tuple[str, str, Any]
TOOLS: Dict[str, Tuple[str, Dict[str, Param]]] = {
    "select_patient": ("Select the patient by bed number (e.g. \"12\"). Returns name and MRN to read back for identity confirmation.",
                       {"bed": ("string", "Bed number the doctor said", None)}),
    "confirm_identity": ("Call after reading back name + MRN: true if the doctor said yes/correct, false otherwise.",
                         {"confirmed": ("boolean", "true or false", None)}),
    "record_vitals": ("Record the vitals the doctor spoke. Pass the string null for any vital that was not said. "
                      "Temperature in Celsius (Fahrenheit is auto-converted).",
                      {"hr": ("number", "Heart rate / pulse per minute, or null", None),
                       "bp_sys": ("number", "Systolic blood pressure, or null", None),
                       "bp_dia": ("number", "Diastolic blood pressure, or null", None),
                       "temp_c": ("number", "Temperature, or null", None),
                       "spo2": ("number", "Oxygen saturation % (sats), or null", None),
                       "rr": ("number", "Respiratory rate per minute, or null", None),
                       "pain": ("number", "Pain score 0-10, or null", None)}),
    "set_status": ("Set overall condition, consciousness, diet and/or mobility. Map the doctor's words to the closest allowed "
                   "value; pass null for anything not mentioned.",
                   {"condition": ("string", "improving | stable | deteriorating | critical | null", None),
                    "consciousness": ("string", "alert | drowsy | responds_to_voice | unresponsive | null", None),
                    "diet": ("string", "nil_by_mouth | liquids | soft | normal | diabetic | null", None),
                    "mobility": ("string", "bed_rest | assisted | independent | null", None)}),
    "add_order": ("Add one clinical decision. Call once per order.",
                  {"kind": ("string", "medication | test | consult | discharge", None),
                   "action": ("string", "start | stop | change | order | plan", None),
                   "text": ("string", "Concise complete order, e.g. \"Paracetamol 1 g IV 6-hourly\"", None)}),
    "remove_order": ("Remove a captured order by id (e.g. \"O2\") when the doctor cancels it.",
                     {"order_id": ("string", "Order id such as O2", None)}),
    "set_notes": ("Free-text notes. clinical_note is internal. family_note goes to the family in warm, plain language with "
                  "no jargon, numbers or doses. Pass null for a note that was not given.",
                  {"clinical_note": ("string", "Internal clinical note, or null", None),
                   "family_note": ("string", "Plain-language note for the family, or null", None)}),
    "confirm_section": ("Mark a section confirmed ONLY after you read it back and the doctor said yes.",
                        {"section": ("string", "vitals | status | orders | notes", None)}),
    "read_back": ("Summary of the whole round to read aloud before final sign-off; also lists sections still to confirm.",
                  {"scope": ("string", "Always the string all", None)}),
    "sign_and_send": ("Final sign-off. Only after read_back and the doctor saying \"sign and send\". Locks the record and "
                      "sends the family update.",
                      {"doctor_confirmed": ("boolean", "true only if the doctor clearly said yes", None)}),
}
NO_ARG_TOOLS = {"read_back"}
TOOL_PARAM_TYPES = {name: {p: spec[0] for p, spec in params.items()} for name, (_, params) in TOOLS.items()}

DOCTOR_PROMPT_SUFFIX = """
Tool calls: every tool parameter is required. For anything the doctor did not say, pass the string null.
Booleans are true/false. Tool results are JSON: read the relevant parts back briefly.
"""


def coerce_args(tool: str, raw: Dict[str, Any]) -> Dict[str, Any]:
    """Turn Bolna's stringly-typed params into the values ward.py expects ("null"/"" -> None)."""
    out: Dict[str, Any] = {}
    for name, kind in TOOL_PARAM_TYPES[tool].items():
        if tool in NO_ARG_TOOLS:
            continue
        v = raw.get(name)
        if isinstance(v, str):
            v = v.strip()
            if v.lower() in ("", "null", "none", "nil", "n/a", "undefined"):
                v = None
        if v is None:
            out[name] = None
        elif kind == "number":
            out[name] = float(v)
        elif kind == "boolean":
            out[name] = v if isinstance(v, bool) else str(v).lower() in ("true", "yes", "1", "y")
        else:
            out[name] = str(v)
    return out


def _tools_config(public_url: str, secret: str) -> Dict[str, Any]:
    tools: List[Dict[str, Any]] = []
    params: Dict[str, Any] = {}
    for name, (desc, props) in TOOLS.items():
        tools.append({
            "name": name,
            "description": desc,
            "key": "custom_task",
            "parameters": {
                "type": "object",
                "properties": {p: {"type": "string", "description": d} for p, (_, d, _) in props.items()},
                "required": list(props),
            },
        })
        params[name] = {
            "method": "POST",
            "url": f"{public_url.rstrip('/')}/tools/{name}",
            "api_token": f"Bearer {secret}",
            "headers": {"Content-Type": "application/json"},
            "param": {p: f"%({p})s" for p in props},
        }
    return {"tools": tools, "tools_params": params}


def _task(transcriber: Dict[str, Any], language: str, api_tools: Dict[str, Any] | None) -> Dict[str, Any]:
    tools_config: Dict[str, Any] = {
        "llm_agent": {"agent_type": "simple_llm_agent", "agent_flow_type": "streaming", "llm_config": LLM},
        "synthesizer": {"provider": "sarvam", "provider_config": {**VOICE, "language": language},
                        "stream": True, "buffer_size": 200, "audio_format": "wav"},
        "transcriber": transcriber,
        "input": {"provider": "plivo", "format": "wav"},
        "output": {"provider": "plivo", "format": "wav"},
    }
    if api_tools:
        tools_config["api_tools"] = api_tools
    return {
        "task_type": "conversation",
        "toolchain": {"execution": "parallel", "pipelines": [["transcriber", "llm", "synthesizer"]]},
        "tools_config": tools_config,
        "task_config": {"call_terminate": 1500, "hangup_after_silence": 90},
    }


def _transcriber(language: str) -> Dict[str, Any]:
    if language == "en":
        return {"provider": "deepgram", "model": "nova-3", "language": "en", "stream": True,
                "encoding": "linear16", "sampling_rate": 16000, "endpointing": 300}
    return {"provider": "sarvam", "model": "saaras:v4", "language": language, "stream": True,
            "encoding": "linear16", "sampling_rate": 16000, "endpointing": 300}


def doctor_agent(public_url: str, secret: str) -> Dict[str, Any]:
    """Scribe agent. {today} and {time} are Bolna variables filled per session via user_data."""
    return {
        "agent_config": {
            "agent_name": "WardVoice Doctor Scribe",
            "agent_welcome_message": AGENT_GREETING,
            "tasks": [_task(_transcriber("en"), "en", _tools_config(public_url, secret))],
        },
        "agent_prompts": {"task_1": {"system_prompt": AGENT_INSTRUCTIONS + DOCTOR_PROMPT_SUFFIX}},
    }


def family_agent(language: str) -> Dict[str, Any]:
    """Read-only explainer in one language (no tools). {today} and {family_context} come from user_data."""
    lang = FAMILY_LANGS[language]
    prompt = FAMILY_INSTRUCTIONS.format(lang=lang["name"], today="{today}", context="{family_context}")
    return {
        "agent_config": {
            "agent_name": f"WardVoice Family ({lang['name']})",
            "agent_welcome_message": lang["greeting"],
            "tasks": [_task(_transcriber(language), language, None)],
        },
        "agent_prompts": {"task_1": {"system_prompt": prompt}},
    }


def family_agent_ids() -> Dict[str, str]:
    """BOLNA_FAMILY_AGENTS="en:<id>,hi:<id>,..." -> {"en": "<id>", ...}"""
    pairs = (p.split(":", 1) for p in os.getenv("BOLNA_FAMILY_AGENTS", "").split(",") if ":" in p)
    return {k.strip(): v.strip() for k, v in pairs}


async def mint_session(agent_id: str, user_data: Dict[str, Any]) -> Tuple[int, Any]:
    """Ask Bolna for a single-use web-call session; the browser SDK uses the JSON as-is."""
    key = os.getenv("BOLNA_API_KEY")
    if not key:
        return 500, {"detail": "BOLNA_API_KEY is not set"}
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(
            f"{BOLNA_API}/web-call/freeswitch-session",
            headers={"Authorization": f"Bearer {key}"},
            json={"agent_id": agent_id, "user_data": user_data},
        )
    try:
        body = r.json()
    except ValueError:
        body = {"detail": r.text}
    return r.status_code, body
