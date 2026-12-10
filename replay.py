"""Replay a Night file against a running service and compare every graded field.

usage: python replay.py NIGHT.json [BASE_URL]
"""
import asyncio
import json
import sys
import uuid

import httpx

GRADED = ["decision", "reason_codes", "matched_rules", "actions", "balance_after"]


def compare(exp_status, exp, st, got):
    errs = []
    if st != exp_status:
        errs.append(f"status {st} != {exp_status}")
    if "error" in exp or exp_status != 200:
        if got.get("error") != exp.get("error"):
            errs.append(f"error {got.get('error')} != {exp.get('error')}")
        return errs
    for k in GRADED:
        if k in exp and exp.get(k) != got.get(k):
            errs.append(f"{k}: got {got.get(k)!r} expected {exp.get(k)!r}")
    for k, v in (exp.get("facts") or {}).items():
        if (got.get("facts") or {}).get(k, "<absent>") != v:
            errs.append(f"facts.{k}: got {(got.get('facts') or {}).get(k, '<absent>')!r} expected {v!r}")
    return errs


async def main(path, base):
    night = json.load(open(path))
    sid = "R-" + uuid.uuid4().hex[:8]  # fresh session each run
    dels = night["deliveries"]
    groups = []
    for d in dels:
        key = (d.get("wave"), d.get("block"))
        if groups and key[0] != "seq" and groups[-1][0] == key:
            groups[-1][1].append(d)
        else:
            groups.append((key, [d]))
    fails = 0
    async with httpx.AsyncClient(base_url=base, timeout=10) as c:
        async def send(d, delay):
            await asyncio.sleep(delay)
            ev = dict(d["event"])
            if "session_id" in ev:
                ev["session_id"] = sid
            r = await c.post("/decide", content=json.dumps(ev))
            try:
                body = r.json()
            except Exception:
                body = {"raw": r.text}
            return d, r.status_code, body
        for key, ds in groups:
            res = await asyncio.gather(*(send(d, i * 0.05) for i, d in enumerate(ds)))
            for d, st, body in res:
                errs = compare(d["status"], d["body"], st, body)
                seq = d["event"].get("seq")
                if errs:
                    fails += 1
                    print(f"FAIL seq={seq} type={d['event'].get('type')}: " + "; ".join(errs))
                else:
                    print(f"ok   seq={seq} type={d['event'].get('type')} -> {st} {body.get('decision', body.get('error'))}")
    print(f"\n{len(dels) - fails}/{len(dels)} deliveries match")
    return fails


if __name__ == "__main__":
    base = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8000"
    sys.exit(1 if asyncio.run(main(sys.argv[1], base)) else 0)
