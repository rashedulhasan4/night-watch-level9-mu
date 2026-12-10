import json
import re
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .compiler import Compiler
from .engine import Engine
from .validate import Invalid, validate_event

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("nightwatch")

fastapi_app = FastAPI(title="Night Watch", redirect_slashes=False)
engine = Engine(Compiler())
app = fastapi_app


class NormalizePath:
    """Route //decide, /decide/ and //health/ the same as /decide and /health (no redirects)."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = re.sub(r"/{2,}", "/", scope.get("path") or "/")
            if len(path) > 1:
                path = path.rstrip("/") or "/"
            scope = dict(scope, path=path, raw_path=path.encode())
        await self.inner(scope, receive, send)


@fastapi_app.get("/health")
async def health():
    return {"status": "ok"}


@fastapi_app.get("/")
async def root():
    return {"status": "ok", "service": "night-watch"}


@fastapi_app.post("/decide")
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
    except Exception:
        log.exception("validation crashed")
        return JSONResponse({"error": "INVALID_FIELD"}, status_code=400)
    try:
        status, body = await engine.handle(ev)
    except Exception:
        log.exception("handle failed")
        status, body = 200, {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
    return JSONResponse(body, status_code=status)


app = NormalizePath(fastapi_app)
