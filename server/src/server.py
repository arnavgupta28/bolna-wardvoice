# -*- coding: utf-8 -*-
"""
WardVoice backend for Bolna.

HTTP APIs:
- POST /bolna/session    -> mint a Bolna web-call session (doctor scribe or family explainer)
- POST /tools/{name}     -> WardVoice custom functions that Bolna calls during a call
- /ward/*                -> ward state + touch fallback (polled by the apps)
"""
import logging
import os
from typing import Any, Dict, Literal, Optional
from dotenv import load_dotenv

# Load environment variables from .env.local or .env
_base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_base_dir, '.env.local'), override=True)
load_dotenv(os.path.join(_base_dir, '.env'), override=True)

from fastapi import APIRouter, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from fastapi import Header, Request
from fastapi.responses import JSONResponse

import bolna
import secrets

logger = logging.getLogger("uvicorn.error")

# --- MCP mount (single-process): serve the FastMCP server in this same uvicorn ---
from contextlib import asynccontextmanager
import mcp_server  # exposes `mcp = FastMCP(...)`
import ward  # WardVoice domain shared by MCP tools (voice) and REST (touch)

# FastMCP serves the streamable-HTTP app at its default /mcp path; mounting the app
# at root lands the public endpoint at exactly /mcp (no trailing-slash redirect).
_mcp_asgi = mcp_server.mcp.streamable_http_app()


@asynccontextmanager
async def _lifespan(_app):
    # Starlette mount() does not auto-run a sub-app lifespan, so run the FastMCP
    # session manager here for the life of the server process.
    async with mcp_server.mcp.session_manager.run():
        yield


def _log_route_error(route: str, exc: Exception, **context) -> None:
    """Log route failures with safe request context and a traceback."""
    safe_context = {key: value for key, value in context.items() if value is not None}
    logger.exception(
        "Request failed route=%s context=%s error_type=%s error=%s",
        route,
        safe_context,
        type(exc).__name__,
        exc,
    )


def _to_http_error(exc: Exception) -> HTTPException:
    """Convert SDK exceptions to HTTP errors"""
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, RuntimeError):
        return HTTPException(status_code=500, detail=str(exc))
    return HTTPException(status_code=500, detail=f"Internal error: {exc}")

# FastAPI application
app = FastAPI(
    title="WardVoice (Bolna)",
    version="1.0.0",
    description="WardVoice voice scribe on Bolna",
    lifespan=_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

router = APIRouter()


def family_context(patient_id: str) -> str:
    """The latest signed-and-sent family update for one patient, as plain text for the family assistant."""
    snap = ward.snapshot()
    patient = next((p for p in snap.get("patients", []) if p.get("id") == patient_id), None)
    reports = [r for r in snap.get("reports", []) if r.get("patient_id") == patient_id and r.get("status") == "sent"]
    if not patient or not reports:
        return "There is no signed update yet. Say the doctor will share one after the ward round."
    r = sorted(reports, key=lambda x: (x.get("date", ""), x.get("signed_at", "")))[-1]
    v = r.get("vitals") or {}
    lines = [
        f"Patient: {patient['name']}, {patient.get('age', '')}, {patient.get('ward', '')} bed {patient.get('bed', '')}.",
        f"Reason for admission: {patient.get('diagnosis', '')}.",
        f"Update date: {r.get('date')}, signed by {r.get('signed_by')} at {r.get('signed_at')}.",
        f"Overall condition: {ward.CONDITIONS.get(r.get('condition'), r.get('condition'))}.",
        "Vitals: " + ", ".join(f"{k}={val}" for k, val in v.items() if val is not None)
        + " (hr = heart rate per minute, bp_sys/bp_dia = blood pressure, temp_c = temperature in Celsius,"
          " spo2 = blood oxygen %, rr = breaths per minute, pain = 0 to 10).",
        "Plan for today: " + ("; ".join(r.get("plan") or []) or "no changes."),
        f"Note from the doctor to the family: {r.get('family_note') or 'none'}.",
    ]
    return "\n".join(lines)


class WardActionRequest(BaseModel):
    action: str
    payload: Dict[str, Any] = {}


@router.post("/bolna/session")
async def bolna_session(
    persona: Literal["doctor", "family"] = Query(default="doctor"),
    language: Literal["en", "hi", "kn", "ta", "bn", "mr"] = Query(default="en"),
    patientId: str = Query(default="P1"),
):
    """Mint a single-use Bolna web-call session. The bn- key never leaves the server."""
    from ward import now

    n = now()
    user_data: Dict[str, Any] = {"today": n.strftime("%A %d %B %Y"), "time": n.strftime("%H:%M")}
    if persona == "family":
        agent_id = bolna.family_agent_ids().get(language) or bolna.family_agent_ids().get("en")
        user_data["family_context"] = family_context(patientId)
    else:
        agent_id = os.getenv("BOLNA_DOCTOR_AGENT_ID")
    if not agent_id:
        raise HTTPException(status_code=500, detail="Bolna agent id not configured. Run server/scripts/bolna_setup.py")
    status, body = await bolna.mint_session(agent_id, user_data)
    if status >= 400:
        logger.error("Bolna session mint failed status=%s body=%s", status, body)
    return JSONResponse(status_code=status, content=body)


@router.post("/tools/{name}")
async def bolna_tool(name: str, request: Request, authorization: Optional[str] = Header(default=None)):
    """A WardVoice custom function, called by Bolna mid-call. Same ward rules as voice MCP and touch."""
    secret = os.getenv("TOOLS_SECRET", "")
    if not secret or not secrets.compare_digest(authorization or "", f"Bearer {secret}"):
        raise HTTPException(status_code=401, detail="Unauthorized")
    if name not in bolna.TOOLS:
        raise HTTPException(status_code=404, detail=f"Unknown tool {name}")
    try:
        raw = await request.json()
    except ValueError:
        raw = dict(request.query_params)
    try:
        args = bolna.coerce_args(name, raw if isinstance(raw, dict) else {})
    except (TypeError, ValueError) as exc:
        return {"error": f"Invalid input: {exc}"}
    result = getattr(mcp_server, name)(**args)
    logger.info("[TOOL] %s %s -> %s", name, args, str(result)[:300])
    return result


@router.get("/ward/state")
async def ward_state():
    """Patients, round records, reports — polled by the doctor and family apps."""
    return ward.snapshot()


@router.post("/ward/patients/{patient_id}/action")
async def ward_action(patient_id: str, request: WardActionRequest):
    """Touch fallback: same rules and audit trail as the voice tools."""
    try:
        return ward.apply_touch(patient_id, request.action, request.payload)
    except (ward.WardError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/ward/reports/{report_id}/email.html")
async def ward_email(report_id: str):
    report = ward.report_by_id(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return HTMLResponse(ward.render_email(report)["html"])


@router.post("/ward/reset")
async def ward_reset():
    """Reset the ward so the next demo run starts clean."""
    ward.reset()
    return {"code": 0, "msg": "reset"}


app.include_router(router)

# Mount the FastMCP streamable-HTTP server in-process (serves its own /mcp path).
# Kept for MCP clients; Bolna uses /tools/* instead.
# token endpoints. Mounted last, so the server's own routes match first.
app.mount("/", _mcp_asgi)


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
