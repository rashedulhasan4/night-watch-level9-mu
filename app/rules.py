"""Evaluate compiled rules (Rule Language §1.3, §1.4)."""
import unicodedata

from .features import MISSING, KNOWN_FACTS

SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}


def _is_num(v):
    return isinstance(v, int) and not isinstance(v, bool) or (isinstance(v, float))


def _same_type(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool)
    if _is_num(a) and _is_num(b):
        return True
    if a is None or b is None:
        return False
    return type(a) is type(b)


def _norm(s):
    return unicodedata.normalize("NFC", s).lower()


def eval_leaf(op, fv, value):
    if op == "is_missing":
        return fv is MISSING or fv is None
    if fv is MISSING or fv is None:
        return False
    if op in ("eq", "neq"):
        if not _same_type(fv, value):
            return False
        return (fv == value) if op == "eq" else (fv != value)
    if op in ("gt", "gte", "lt", "lte"):
        if not _is_num(fv) or not _is_num(value):
            return False
        return {"gt": fv > value, "gte": fv >= value, "lt": fv < value, "lte": fv <= value}[op]
    if op in ("in", "not_in"):
        if not isinstance(value, list):
            return False
        found = any(_same_type(fv, x) and fv == x for x in value)
        return found if op == "in" else not found
    if op == "contains_any":
        if not isinstance(fv, str) or not isinstance(value, list):
            return False
        h = _norm(fv)
        return any(isinstance(x, str) and _norm(x) in h for x in value)
    return False


def eval_cond(c, ctx):
    if "all" in c:
        return all(eval_cond(x, ctx) for x in c["all"])
    if "any" in c:
        return any(eval_cond(x, ctx) for x in c["any"])
    if "not" in c:
        return not eval_cond(c["not"], ctx)
    fact = c.get("fact")
    fv = ctx.get(fact) if fact in KNOWN_FACTS else MISSING
    return eval_leaf(c.get("op"), fv, c.get("value"))


def facts_read(c, out):
    if "all" in c:
        for x in c["all"]:
            facts_read(x, out)
    elif "any" in c:
        for x in c["any"]:
            facts_read(x, out)
    elif "not" in c:
        facts_read(c["not"], out)
    else:
        f = c.get("fact")
        if f and f not in out:
            out.append(f)
    return out


def run_rules(ruleset, ctx):
    """ruleset: {'default':..., 'rules':[compiled]} -> (decision, reasons, matched, freeze, facts)"""
    rules = [r for r in ruleset["rules"] if r.get("enabled", True)]
    rules.sort(key=lambda r: (r["priority"], r["id"]))
    # facts: every non-event fact any enabled rule reads (keyword-table names only)
    names = []
    for r in rules:
        facts_read(r["when"], names)
    facts = {}
    for n in names:
        if n.startswith("event.") or n not in KNOWN_FACTS:
            continue
        v = ctx.get(n)
        facts[n] = None if v is MISSING else v

    matched = []
    for r in rules:
        if eval_cond(r["when"], ctx):
            matched.append(r)
            if r.get("stop"):
                break
    if not matched:
        d = ruleset["default"]
        return d["decision"], [d.get("reason") or "NONE"], [], False, facts
    decision = max((r["then"]["decision"] for r in matched), key=lambda d: SEVERITY[d])
    reasons = []
    for r in matched:
        if r["then"]["decision"] != decision:
            continue  # organizer clarification: only the winning decision's rules give reasons
        rc = r["then"].get("reason") or "NONE"
        if rc != "NONE" and rc not in reasons:
            reasons.append(rc)
    if not reasons:
        reasons = ["NONE"]
    freeze = decision == "DECLINE" and any(
        r["then"]["decision"] == "DECLINE" and r["then"].get("freeze") for r in matched)
    return decision, reasons, [r["id"] for r in matched], freeze, facts
