"""Per-night state, reorder buffer and the decision pipeline (Problem Statement §6, §10)."""
import asyncio
import json
import logging

from .features import FactContext, MONEY_IN, MONEY_OUT
from .rules import run_rules
from .timeutil import parse_ts, dhaka_dt

log = logging.getLogger("nightwatch")

ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def payload_key(ev):
    e = {k: v for k, v in ev.items() if k != "received_at"}
    return json.dumps(e, sort_keys=True, ensure_ascii=False)


def err(code, status):
    return status, {"error": code}


class Session:
    def __init__(self, ev, compiled):
        cfg = ev["config"]
        self.id = ev["session_id"]
        self.gap = cfg["gap_timeout_ms"] / 1000.0
        self.cap = cfg["hold_capacity_per_hour"]
        self.accounts = {a["account_id"]: a for a in cfg["accounts"]}
        self.avail = {a["account_id"]: a["balance"] for a in cfg["accounts"]}
        self.default = cfg["rules"]["default"]
        self.ruleset = compiled  # dict or None
        self.frozen = set()
        self.holds = {}  # seq -> (amount, account, receiver)
        self.hold_used = {}
        self.fraud_payees = set()
        self.history = []  # (event, t)
        self.events = {}  # seq -> event
        self.done = {}  # seq -> (key, status, body)
        self.pending = {}  # seq -> (ev, key, compiled, future)
        self.given_up = set()
        self.next_seq = ev["seq"]
        self.timer = None
        self.timer_for = None

    # ---------- ordering ----------
    async def submit(self, ev, compiled, compile_coro=None):
        seq = ev["seq"]
        key = payload_key(ev)
        if compile_coro is not None and (seq in self.done or seq in self.pending
                                         or seq < self.next_seq or seq in self.given_up):
            compile_coro.close()
            compile_coro = None
        if seq in self.done:
            k, st, body = self.done[seq]
            return (st, body) if k == key else err("PAYLOAD_MISMATCH", 409)
        if seq in self.pending:
            k, fut = self.pending[seq][1], self.pending[seq][3]
            if k != key:
                return err("PAYLOAD_MISMATCH", 409)
            return await asyncio.shield(fut)
        if seq < self.next_seq or seq in self.given_up:
            return err("STALE_SEQ", 409)
        fut = asyncio.get_running_loop().create_future()
        entry = [ev, key, compiled, fut, compile_coro is None]
        self.pending[seq] = entry
        if compile_coro is not None:
            try:
                entry[2] = await compile_coro
            except Exception:
                log.exception("compile failed")
                entry[2] = None
            entry[4] = True
        self.drain()
        return await asyncio.shield(fut)

    def drain(self):
        while self.next_seq in self.pending and self.pending[self.next_seq][4]:
            seq = self.next_seq
            ev, key, compiled, fut, _ = self.pending.pop(seq)
            try:
                st, body = self.process(ev, compiled)
            except Exception:  # never let one event kill the night
                log.exception("process failed seq=%s", seq)
                st, body = 200, dict(ACK)
            self.done[seq] = (key, st, body)
            self.next_seq += 1
            if not fut.done():
                fut.set_result((st, body))
        if self.pending and self.next_seq not in self.pending:
            if self.timer is None or self.timer_for != self.next_seq:
                if self.timer is not None:
                    self.timer.cancel()
                self.timer_for = self.next_seq
                self.timer = asyncio.get_running_loop().call_later(self.gap, self.give_up)
        elif self.timer is not None:
            self.timer.cancel()
            self.timer = None
            self.timer_for = None

    def give_up(self):
        self.timer = None
        self.timer_for = None
        if not self.pending:
            return
        lo = min(self.pending)
        for s in range(self.next_seq, lo):
            self.given_up.add(s)
        if lo > self.next_seq:
            log.info("session %s gave up seqs %s..%s", self.id, self.next_seq, lo - 1)
            self.next_seq = lo
        self.drain()

    # ---------- processing ----------
    def process(self, ev, compiled):
        typ = ev["type"]
        t = parse_ts(ev["ts"])
        seq = ev["seq"]
        status, body = 200, dict(ACK)
        if typ == "RULES_UPDATE":
            if compiled is None:
                status, body = err("COMPILATION_FAILED", 422)
            else:
                self.ruleset = compiled
                self.default = ev["rules"]["default"]
        elif typ == "ANALYST_VERDICT":
            self.verdict(ev)
        elif typ in MONEY_IN:
            acct = ev["account_id"]
            self.avail[acct] += ev["amount"]
            body = {"decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [],
                    "actions": [], "balance_after": self.avail[acct], "facts": {},
                    "explanation": f"Money in: credited {ev['amount']} Taka."}
        elif typ in MONEY_OUT:
            body = self.money_out(ev, t)
        self.history.append((ev, t))
        self.events[seq] = ev
        return status, body

    def verdict(self, ev):
        ref = ev["ref_seq"]
        if ref in self.holds:
            amount, acct, receiver = self.holds.pop(ref)
            if ev["verdict"] == "FRAUD":
                self.avail[acct] += amount
            elif receiver is not None:
                self.avail[receiver] += amount
        rev = self.events.get(ref)
        if ev["verdict"] == "FRAUD" and rev is not None and rev.get("type") == "TRANSFER":
            self.fraud_payees.add(rev["counterparty"]["account_id"])

    def money_out(self, ev, t):
        acct = ev["account_id"]
        amount = ev["amount"]
        avail = self.avail[acct]

        def resp(decision, reasons, matched=(), actions=(), facts=None, expl=""):
            return {"decision": decision, "reason_codes": list(reasons),
                    "matched_rules": list(matched), "actions": list(actions),
                    "balance_after": self.avail[acct], "facts": facts or {}, "explanation": expl}

        if acct in self.frozen:
            return resp("DECLINE", ["ACCOUNT_FROZEN"], expl=f"DECLINE: account {acct} is frozen.")
        if avail < amount:
            return resp("DECLINE", ["INSUFFICIENT_FUNDS"],
                        expl=f"DECLINE: available balance {avail} is lower than amount {amount}.")

        ctx = FactContext(ev, t, self.history, avail, self.fraud_payees)
        if self.ruleset is None:
            d = self.default
            decision, reasons, matched, freeze, facts = d["decision"], [d.get("reason") or "NONE"], [], False, {}
        else:
            decision, reasons, matched, freeze, facts = run_rules(self.ruleset, ctx)
        expl_rule = (f"{decision} by {', '.join(matched)} ({', '.join(reasons)})" if matched
                     else f"{decision} by default ({', '.join(reasons)})")

        if decision == "HOLD":
            dt = dhaka_dt(t)
            hk = (dt.date().isoformat(), dt.hour)
            if self.hold_used.get(hk, 0) >= self.cap:
                decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
                expl_rule += "; analyst capacity for this hour is used up, so approved"
            else:
                self.hold_used[hk] = self.hold_used.get(hk, 0) + 1

        actions = []
        if decision == "DECLINE" and freeze:
            actions = [{"type": "FREEZE", "account_id": acct}]
            self.frozen.add(acct)

        receiver = None
        if ev["type"] == "TRANSFER" and ev.get("rail") == "INTERNAL":
            receiver = ev["counterparty"]["account_id"]
            if receiver not in self.avail:
                receiver = None
        if decision == "APPROVE":
            self.avail[acct] -= amount
            if receiver is not None:
                self.avail[receiver] += amount
        elif decision == "HOLD":
            self.avail[acct] -= amount
            self.holds[ev["seq"]] = (amount, acct, receiver)

        fact_txt = ", ".join(f"{k}={json.dumps(v)}" for k, v in facts.items())
        expl = expl_rule + (f"; facts: {fact_txt}." if fact_txt else ".")
        return resp(decision, reasons, matched, actions, facts, expl)


class Engine:
    def __init__(self, compiler):
        self.sessions = {}
        self.starting = {}  # session_id -> future of (status, body) while compiling
        self.compiler = compiler

    async def handle(self, ev):
        from .validate import MONEY_TYPES
        sid = ev["session_id"]
        typ = ev["type"]
        if typ == "SESSION_START":
            s = self.sessions.get(sid)
            if s is not None:
                return await s.submit(ev, None)
            if sid in self.starting:
                key, fut = self.starting[sid]
                if key != payload_key(ev):
                    return err("PAYLOAD_MISMATCH", 409)
                return await asyncio.shield(fut)
            fut = asyncio.get_running_loop().create_future()
            self.starting[sid] = (payload_key(ev), fut)
            try:
                compiled = await self.compiler.compile_ruleset(ev["config"]["rules"])
            except Exception:
                log.exception("compile failed")
                compiled = None
            s = Session(ev, compiled)
            st, body = (200, dict(ACK)) if compiled is not None else err("COMPILATION_FAILED", 422)
            s.done[ev["seq"]] = (payload_key(ev), st, body)
            s.history.append((ev, parse_ts(ev["ts"])))
            s.events[ev["seq"]] = ev
            s.next_seq = ev["seq"] + 1
            self.sessions[sid] = s
            del self.starting[sid]
            fut.set_result((st, body))
            return st, body

        s = self.sessions.get(sid)
        if s is None:
            if sid in self.starting:
                await asyncio.shield(self.starting[sid][1])
                s = self.sessions.get(sid)
            if s is None:
                return err("UNKNOWN_SESSION", 400)
        if typ in MONEY_TYPES:
            if ev["account_id"] not in s.accounts:
                return err("UNKNOWN_ACCOUNT", 400)
            if (typ == "TRANSFER" and ev["rail"] == "INTERNAL"
                    and ev["counterparty"]["account_id"] not in s.accounts):
                return err("UNKNOWN_ACCOUNT", 400)
        if typ == "RULES_UPDATE":
            return await s.submit(ev, None, self.compiler.compile_ruleset(ev["rules"]))
        return await s.submit(ev, None)
