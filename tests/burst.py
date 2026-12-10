import asyncio, json, random, sys, uuid, httpx
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
C = {"id": "C-1", "segment": "GENERAL", "age_band": "26-35", "avg_monthly_out": 1000, "home_geo": "Dhaka", "account_age_days": 10, "last_active_days": 1}
def ts(m): return f"2026-12-10T{22 + m // 60:02d}:{m % 60:02d}:00+06:00"
async def main():
    sid = "B-" + uuid.uuid4().hex[:6]
    start = {"session_id": sid, "seq": 1, "type": "SESSION_START", "ts": ts(0), "received_at": ts(0), "config": {
        "night_start": ts(0), "night_end": ts(100), "hold_capacity_per_hour": 2, "gap_timeout_ms": 1500,
        "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 10000}],
        "rules": {"version": "1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
            {"id": "R", "priority": 1, "enabled": True, "text": "If the account made 3 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, hold it for the analysts as mule activity, and keep checking the rest."}]}}}
    evs = [{"session_id": sid, "seq": s, "type": "BILL_PAY", "ts": ts(s), "received_at": ts(s), "customer": C,
            "account_id": "A-1", "amount": 1000, "biller_category": "GAS"} for s in range(2, 32)]
    async with httpx.AsyncClient(base_url=BASE, timeout=10) as c:
        await c.post("/decide", json=start)
        random.shuffle(evs)
        rs = await asyncio.gather(*(c.post("/decide", json=e) for e in evs))
        out = sorted((e["seq"], r.json()["decision"], r.json()["balance_after"]) for e, r in zip(evs, rs))
        print(out)
asyncio.run(main())
