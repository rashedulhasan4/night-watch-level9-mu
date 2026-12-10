"""Hand-written night exercising ordering, duplicates, errors, holds, verdicts, freezes."""
import asyncio, json, sys, time, uuid
import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
SID = "T-" + uuid.uuid4().hex[:6]
CUST = {"id": "C-1", "segment": "ELDERLY", "age_band": "60+", "avg_monthly_out": 20000,
        "home_geo": "Rajshahi", "account_age_days": 3000, "last_active_days": 400}
CUST2 = dict(CUST, id="C-2", segment="STUDENT", age_band="18-25")


def ts(m):
    h, mm = divmod(22 * 60 + m, 60)
    d = 10 + h // 24
    return f"2026-12-{d:02d}T{h % 24:02d}:{mm:02d}:00+06:00"


def ev(seq, m, typ, **kw):
    e = {"session_id": SID, "seq": seq, "type": typ, "ts": ts(m), "received_at": ts(m)}
    e.update(kw)
    return e


RULES = {"version": "R-1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
    {"id": "R1", "priority": 10, "enabled": True, "text": "If the amount is 30000 Taka or more and the customer is elderly, hold it for the analysts as a social engineering scam, and keep checking the rest."},
    {"id": "R2", "priority": 20, "enabled": True, "text": "Decline it as mule activity and freeze the account when the payee has been confirmed as a fraudster by the analysts. Don't check any further rules."},
    {"id": "R0", "priority": 20, "enabled": False, "text": "Approve it with no fraud reason if the hour is 3, and keep checking the rest."},
]}


def tr(seq, m, amt, cp="X-5", rail="NPSB", acct="A-1", cust=CUST, first_seen=None):
    return ev(seq, m, "TRANSFER", customer=cust, account_id=acct, amount=amt, rail=rail,
              device_id="D-1", geo="Dhaka",
              counterparty={"account_id": cp, "bank": "B", "name": "N", "first_seen": first_seen})


async def main():
    start = ev(1, 0, "SESSION_START", config={
        "night_start": ts(0), "night_end": ts(330), "hold_capacity_per_hour": 1, "gap_timeout_ms": 1500,
        "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 100000},
                     {"account_id": "A-2", "customer_id": "C-2", "balance": 5000}], "rules": RULES})
    async with httpx.AsyncClient(base_url=BASE, timeout=10) as c:
        async def post(e, raw=None):
            r = await c.post("/decide", content=raw if raw is not None else json.dumps(e))
            return r.status_code, r.json()
        checks = []
        def chk(name, got, exp):
            ok = got == exp
            checks.append(ok)
            print(("ok  " if ok else "FAIL"), name, got if not ok else "", "" if ok else f"expected {exp}")
        st, b = await post(None, raw=b"{bad")
        chk("malformed", (st, b), (400, {"error": "MALFORMED_JSON"}))
        st, b = await post(tr(2, 5, 100))
        chk("unknown session", (st, b), (400, {"error": "UNKNOWN_SESSION"}))
        st, b = await post(start); chk("start", (st, b["decision"]), (200, "ACK"))
        st, b = await post(dict(tr(2, 5, 100), type="WIRE")); chk("unknown type", b, {"error": "UNKNOWN_TYPE"})
        st, b = await post(dict(tr(2, 5, 0))); chk("amount 0", b, {"error": "INVALID_FIELD"})
        e = tr(2, 5, 100); del e["rail"]
        st, b = await post(e); chk("missing rail", b, {"error": "MISSING_FIELD"})
        st, b = await post(tr(2, 5, 100, acct="A-77")); chk("unknown acct", b, {"error": "UNKNOWN_ACCOUNT"})
        st, b = await post(tr(2, 5, 100, cp="A-77", rail="INTERNAL")); chk("unknown internal", b, {"error": "UNKNOWN_ACCOUNT"})
        # seq 2: hold (elderly, 40000) -> capacity 1 used
        st, b = await post(tr(2, 5, 40000, cp="X-9")); chk("hold", (b["decision"], b["reason_codes"], b["balance_after"]), ("HOLD", ["SOCIAL_ENGINEERING_SCAM"], 60000))
        # dup returns same
        st, b2 = await post(tr(2, 5, 40000, cp="X-9")); chk("dup", b2, b)
        st, b3 = await post(tr(2, 5, 40001)); chk("mismatch", (st, b3), (409, {"error": "PAYLOAD_MISMATCH"}))
        # seq 3: second hold same hour -> capacity exceeded
        st, b = await post(tr(3, 10, 30000)); chk("cap", (b["decision"], b["reason_codes"], b["matched_rules"], b["balance_after"]), ("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R1"], 30000))
        # seq 4 verdict FRAUD on seq 2 -> release 40000 and payee X-9 fraud
        st, b = await post(ev(4, 15, "ANALYST_VERDICT", ref_seq=2, verdict="FRAUD")); chk("verdict ack", b["decision"], "ACK")
        # seq 5: transfer to X-9 -> decline + freeze (R2)
        st, b = await post(tr(5, 20, 100, cp="X-9")); chk("freeze", (b["decision"], b["reason_codes"], b["actions"], b["balance_after"], b["facts"].get("counterparty.confirmed_fraud")), ("DECLINE", ["MULE_ACTIVITY"], [{"type": "FREEZE", "account_id": "A-1"}], 70000, True))
        # seq 6: salary into frozen account credited
        st, b = await post(ev(6, 25, "SALARY_CREDIT", customer=CUST, account_id="A-1", amount=1000, source="ACME"))
        chk("credit frozen", (b["decision"], b["balance_after"]), ("APPROVE", 71000))
        st, b = await post(tr(7, 30, 100, cp="X-1")); chk("frozen", (b["decision"], b["reason_codes"]), ("DECLINE", ["ACCOUNT_FROZEN"]))
        # out of order: send 9 then 8 shortly after
        t0 = time.time()
        r9 = asyncio.create_task(post(tr(9, 40, 6000, acct="A-2", cust=CUST2)))
        await asyncio.sleep(0.1)
        st8, b8 = await post(tr(8, 35, 1000, acct="A-2", cust=CUST2))
        st9, b9 = await r9
        chk("ooo 8", (b8["decision"], b8["balance_after"]), ("APPROVE", 4000))
        chk("ooo 9 insufficient", (b9["decision"], b9["reason_codes"]), ("DECLINE", ["INSUFFICIENT_FUNDS"]))
        # gap: send 11 without 10 -> waits 1.5s then processes
        t0 = time.time()
        st, b = await post(tr(11, 50, 500, acct="A-2", cust=CUST2))
        dt = time.time() - t0
        chk("gap waited", 1.3 < dt < 2.5, True)
        chk("gap processed", (b["decision"], b["balance_after"]), ("APPROVE", 3500))
        st, b = await post(tr(10, 45, 500, acct="A-2", cust=CUST2)); chk("stale", (st, b), (409, {"error": "STALE_SEQ"}))
        # internal approved transfer credits receiver
        st, b = await post(tr(12, 55, 1000, acct="A-2", cust=CUST2, cp="A-1", rail="INTERNAL", first_seen="2026-01-01"))
        chk("internal", (b["decision"], b["balance_after"]), ("APPROVE", 2500))
        # rules update compile + end
        st, b = await post(ev(13, 60, "RULES_UPDATE", rules={"version": "R-2", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []}))
        chk("rules update", b["decision"], "ACK")
        st, b = await post(ev(14, 70, "SESSION_END")); chk("end", b, {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []})
        print(f"{sum(checks)}/{len(checks)} checks pass")

asyncio.run(main())
