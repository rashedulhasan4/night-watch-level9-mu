import json
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .compiler import Compiler
from .engine import Engine
from .validate import Invalid, validate_event

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("nightwatch")

app = FastAPI(title="Night Watch")
engine = Engine(Compiler())


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/")
async def root():
    return {"status": "ok", "service": "night-watch"}


@app.post("/decide")
async def decide(request: Request):
    raw = await request.body()
    try:
        ev = json.loads(raw)
    except Exception:
        return JSONResponse({"error": "MALFORMED_JSON"}, status_code=400)
    try:
        validate_event(ev)
    except Invalid as e:
        return JSONResponse({"error": e.code}, status_code=e.status)
    try:
        status, body = await engine.handle(ev)
    except Exception:
        log.exception("handle failed")
        status, body = 200, {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
    return JSONResponse(body, status_code=status)
