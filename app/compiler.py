"""Ruleset compiler: deterministic parser first, Claude as fallback for rules it cannot read."""
import asyncio
import json
import logging
import os
import re
from pathlib import Path

from .features import KNOWN_FACTS
from .parser import ParseError, parse_rule

log = logging.getLogger("nightwatch")

OPS = {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"}
DECISIONS = {"APPROVE", "HOLD", "DECLINE"}
REASONS = {"ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM", "CARD_TESTING",
           "DORMANT_REACTIVATION", "NONE"}
SPEC = (Path(__file__).parent / "rule_language.txt").read_text()

SYSTEM = (
    "You compile one spoken fraud rule into the exact JSON rule language defined below. "
    "Use only keywords from the keyword table; if the text mentions something the table does not "
    "define, use the fact name \"x.undefined\". Follow the conventions in section 1.7 exactly: "
    "'X or more'/'at least X' is gte, 'X or less'/'no more than X' is lte, 'more than X' is gt, "
    "'less than X' is lt. Window numbers pick the feature keyword (e.g. f.out_count_10m). "
    "Values keep their JSON type: quoted text is a string, digits are integers unless the text "
    "names another type. Plain-word enum values map to the published enum (\"elderly\" -> \"ELDERLY\", "
    "\"aged 60 or more\" -> \"60+\").\n"
    "Answer with one JSON object only, no prose: "
    "{\"when\": condition, \"then\": {\"decision\": \"APPROVE|HOLD|DECLINE\", \"reason\": CODE, "
    "\"freeze\": bool}, \"stop\": bool}\n\n" + SPEC
)


def valid_cond(c, depth=0):
    if depth > 8 or not isinstance(c, dict):
        return False
    if "all" in c or "any" in c:
        k = "all" if "all" in c else "any"
        return isinstance(c[k], list) and all(valid_cond(x, depth + 1) for x in c[k])
    if "not" in c:
        return valid_cond(c["not"], depth + 1)
    return isinstance(c.get("fact"), str) and c.get("op") in OPS


def valid_rule(r):
    try:
        return (valid_cond(r["when"]) and r["then"]["decision"] in DECISIONS
                and r["then"].get("reason", "NONE") in REASONS and isinstance(r["stop"], bool))
    except Exception:
        return False


class Compiler:
    def __init__(self):
        self.cache = {}
        self.key = os.environ.get("ANTHROPIC_API_KEY")
        self.model = os.environ.get("NW_MODEL", "claude-opus-5-5")
        self.timeout = float(os.environ.get("NW_LLM_TIMEOUT", "5.5"))
        self.client = None
        if self.key:
            try:
                import anthropic
                self.client = anthropic.AsyncAnthropic(max_retries=0, timeout=self.timeout)
            except Exception:
                log.exception("anthropic client unavailable")

    async def llm_openai_compat(self, text):
        """Any OpenAI-compatible chat endpoint (e.g. Puku): LLM_BASE_URL, LLM_API_KEY, LLM_MODEL."""
        import httpx
        base = os.environ["LLM_BASE_URL"].rstrip("/")
        async with httpx.AsyncClient(timeout=self.timeout) as c:
            r = await c.post(base + "/chat/completions",
                             headers={"Authorization": "Bearer " + os.environ.get("LLM_API_KEY", "")},
                             json={"model": os.environ.get("LLM_MODEL", "gpt-4o-mini"), "temperature": 0,
                                   "messages": [{"role": "system", "content": SYSTEM},
                                                {"role": "user", "content": "Rule text:\n" + text}]})
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]

    async def llm(self, text):
        if self.client is None and not os.environ.get("LLM_BASE_URL"):
            return None
        try:
            if self.client is None:
                out = await asyncio.wait_for(self.llm_openai_compat(text), timeout=self.timeout)
                return self._finish(out)
            resp = await asyncio.wait_for(self.client.messages.create(
                model=self.model, max_tokens=2000,
                output_config={"effort": "low"},
                system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": "Rule text:\n" + text}],
            ), timeout=self.timeout)
            out = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
            return self._finish(out)
        except Exception as e:
            log.warning("llm compile failed: %s", e)
            return None

    def _finish(self, out):
        try:
            m = re.search(r"\{.*\}", out, re.S)
            r = json.loads(m.group(0))
            r["then"].setdefault("freeze", False)
            r["then"]["freeze"] = bool(r["then"]["freeze"]) and r["then"]["decision"] == "DECLINE"
            return r if valid_rule(r) else None
        except Exception as e:
            log.warning("llm compile failed: %s", e)
            return None

    async def compile_rule(self, text):
        if text in self.cache:
            return self.cache[text]
        r = None
        try:
            r = parse_rule(text)
            if not valid_rule(r):
                r = None
        except ParseError as e:
            log.warning("parser failed (%s) on: %s", e, text)
        except Exception:
            log.exception("parser crashed on: %s", text)
        if r is None:
            r = await self.llm(text)
            if r is not None:
                log.info("llm compiled: %s -> %s", text, json.dumps(r))
        if r is not None:
            self.cache[text] = r
        return r

    async def compile_ruleset(self, rs):
        rules = rs["rules"]
        enabled = [r for r in rules if r.get("enabled")]
        results = await asyncio.gather(*(self.compile_rule(r["text"]) for r in enabled))
        out = []
        for meta, c in zip(enabled, results):
            if c is None:
                log.error("could not compile rule %s; failing the ruleset (422)", meta["id"])
                return None
            out.append({"id": meta["id"], "priority": meta["priority"], "enabled": True,
                        "when": c["when"], "then": c["then"], "stop": c["stop"]})
            log.info("rule %s: %s", meta["id"], json.dumps(c))
        return {"default": rs["default"], "rules": out}
