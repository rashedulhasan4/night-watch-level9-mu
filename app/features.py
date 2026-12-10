"""Facts and features from the keyword table (Rule Language §1.5, §1.6, §2)."""
import json

from .timeutil import dhaka_dt, parse_date

MISSING = object()

OUT4 = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")
MONEY_IN = ("SALARY_CREDIT", "REMITTANCE_IN")
MONEY_OUT = OUT4
MONEY = MONEY_IN + MONEY_OUT

# Event-field keywords defined by the table.
EVENT_FIELDS = {
    "event.type", "event.amount", "event.account_id", "event.customer.id",
    "event.customer.segment", "event.customer.age_band",
    "event.customer.account_age_days", "event.customer.last_active_days",
    "event.customer.avg_monthly_out", "event.customer.home_geo", "event.geo",
    "event.device_id", "event.rail", "event.memo", "event.counterparty.account_id",
    "event.counterparty.bank", "event.counterparty.name",
    "event.counterparty.first_seen", "event.agent_id", "event.card_id",
    "event.merchant.id", "event.merchant.category", "event.merchant.country",
    "event.entry_mode", "event.biller_category", "event.source",
    "event.source_country", "event.success", "event.old_device_id",
    "event.new_device_id", "event.method", "event.beneficiary.account_id",
    "event.beneficiary.bank", "event.beneficiary.name", "event.ref_seq",
    "event.verdict",
}

BUILTINS = {
    "account.balance", "txn.hour", "txn.geo_is_home",
    "txn.amount_pct_of_monthly_avg", "counterparty.is_new",
    "counterparty.first_seen_days", "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
}

KEYS = {
    "account": "account_id",
    "customer": "customer.id",
    "card": "card_id",
    "device": "device_id",
    "payee": "counterparty.account_id",
}


def get_path(ev, path):
    cur = ev
    for p in path.split("."):
        if not isinstance(cur, dict) or p not in cur:
            return MISSING
        cur = cur[p]
    if cur is None:
        return MISSING
    return cur


def _f_success_false(e):
    return get_path(e, "success") is False


def _f_success_true(e):
    return get_path(e, "success") is True


def _f_big(e):
    a = get_path(e, "amount")
    return isinstance(a, int) and not isinstance(a, bool) and a >= 10000


def _f_small(e):
    a = get_path(e, "amount")
    return isinstance(a, int) and not isinstance(a, bool) and a <= 100


def _f_cp_new(e):
    return get_path(e, "counterparty.first_seen") is MISSING


# name -> (kind, types, key, window_min, include_current, filter, field)
FEATURES = {
    "f.agents_90m": ("distinct", ("MFS_CASHOUT",), "account", 90, True, None, "agent_id"),
    "f.bills_20m": ("count", ("BILL_PAY",), "account", 20, False, None, None),
    "f.card_30m": ("count", ("CARD_TXN",), "card", 30, False, None, None),
    "f.card_cnt_5m": ("count", ("CARD_TXN",), "card", 5, False, None, None),
    "f.card_count_10m": ("count", ("CARD_TXN",), "card", 10, False, None, None),
    "f.card_max_120m": ("max", ("CARD_TXN",), "card", 120, True, None, "amount"),
    "f.card_max_30m": ("max", ("CARD_TXN",), "card", 30, False, None, "amount"),
    "f.card_txn_15m": ("count", ("CARD_TXN",), "card", 15, False, None, None),
    "f.cash_count_60m": ("count", ("MFS_CASHOUT",), "customer", 60, False, None, None),
    "f.cash_max_45m": ("max", ("MFS_CASHOUT",), "account", 45, False, None, "amount"),
    "f.cashouts_10m": ("count", ("MFS_CASHOUT",), "account", 10, False, None, None),
    "f.cp_senders_30m": ("distinct", ("TRANSFER",), "payee", 30, True, None, "account_id"),
    "f.cust_amt_60m": ("sum", ("TRANSFER", "LOGIN"), "customer", 60, False, None, "amount"),
    "f.dev_big_60m": ("count", ("TRANSFER", "MFS_CASHOUT"), "device", 60, False, _f_big, None),
    "f.dev_fail_30m": ("count", ("LOGIN",), "device", 30, False, _f_success_false, None),
    "f.dev_people_60m": ("distinct", ("LOGIN", "TRANSFER"), "device", 60, False, None, "customer.id"),
    "f.devices_60m": ("distinct", ("LOGIN",), "customer", 60, False, None, "device_id"),
    "f.failed_25m": ("count", ("LOGIN",), "customer", 25, False, _f_success_false, None),
    "f.last_memo": ("last", ("TRANSFER",), "account", None, False, None, "memo"),
    "f.last_out_memo": ("last", ("TRANSFER", "MFS_CASHOUT"), "account", None, False, None, "memo"),
    "f.last_reset_method": ("last", ("PASSWORD_RESET",), "customer", None, False, None, "method"),
    "f.mins_since_device_change": ("since", ("DEVICE_CHANGE",), "customer", None, False, None, None),
    "f.mins_since_fail": ("since", ("LOGIN",), "customer", None, False, _f_success_false, None),
    "f.mins_since_login": ("since", ("LOGIN",), "customer", None, False, _f_success_true, None),
    "f.mins_since_out": ("since", OUT4, "account", None, False, None, None),
    "f.mins_since_reset": ("since", ("PASSWORD_RESET",), "customer", None, False, None, None),
    "f.mins_since_sim_swap": ("since", ("SIM_SWAP",), "customer", None, False, None, None),
    "f.new_device": ("last", ("DEVICE_CHANGE",), "customer", None, False, None, "new_device_id"),
    "f.out_cnt_60m": ("count", OUT4, "account", 60, False, None, None),
    "f.out_new_sum_90m": ("sum", ("TRANSFER",), "account", 90, False, _f_cp_new, "amount"),
    "f.out_sum_30m_inc": ("sum", OUT4, "account", 30, True, None, "amount"),
    "f.payers_60m": ("distinct", ("TRANSFER",), "payee", 60, False, None, "account_id"),
    "f.senders_15m": ("distinct", ("TRANSFER",), "payee", 15, True, None, "account_id"),
    "f.senders_to_cp_60m": ("distinct", ("TRANSFER",), "payee", 60, True, None, "account_id"),
    "f.small_card_10m": ("count", ("CARD_TXN",), "card", 10, False, _f_small, None),
    "f.tr_max_60m": ("max", ("TRANSFER",), "account", 60, False, None, "amount"),
}
for _n in (20, 30, 45, 60):
    FEATURES[f"f.failed_logins_{_n}m"] = ("count", ("LOGIN",), "customer", _n, False, _f_success_false, None)
for _n in (10, 15, 20, 25, 30):
    FEATURES[f"f.out_count_{_n}m"] = ("count", OUT4, "account", _n, False, None, None)
for _n in (15, 30, 60, 90):
    FEATURES[f"f.out_sum_{_n}m"] = ("sum", OUT4, "account", _n, False, None, "amount")

KNOWN_FACTS = EVENT_FIELDS | BUILTINS | set(FEATURES)


def _vkey(v):
    return json.dumps(v, sort_keys=True)


def compute_feature(name, ev, t, history):
    """history: list of (event, ts) processed before this event, seq order."""
    kind, types, keyname, window, inc, flt, field = FEATURES[name]
    kpath = KEYS[keyname]
    kval = get_path(ev, kpath)
    if kval is MISSING:
        return MISSING
    kk = _vkey(kval)

    def qualifies(e):
        if e.get("type") not in types:
            return False
        v = get_path(e, kpath)
        if v is MISSING or _vkey(v) != kk:
            return False
        if flt is not None and not flt(e):
            return False
        return True

    if kind in ("last", "since"):
        for e, et in reversed(history):
            if qualifies(e):
                if kind == "since":
                    return (t - et) // 60
                v = get_path(e, field)
                return v
        return MISSING

    lo = t - window * 60
    items = [e for e, et in history if lo <= et <= t and qualifies(e)]
    if inc and qualifies(ev):
        items.append(ev)

    if kind == "count":
        return len(items)
    if kind == "sum":
        s = 0
        for e in items:
            a = get_path(e, field)
            if isinstance(a, (int, float)) and not isinstance(a, bool):
                s += a
        return s
    if kind == "max":
        vals = [get_path(e, field) for e in items]
        vals = [a for a in vals if isinstance(a, (int, float)) and not isinstance(a, bool)]
        return max(vals) if vals else MISSING
    if kind == "distinct":
        seen = set()
        for e in items:
            v = get_path(e, field)
            if v is not MISSING:
                seen.add(_vkey(v))
        return len(seen)
    raise ValueError(kind)


class FactContext:
    """Lazily computes facts for one event at the rule-engine step."""

    def __init__(self, ev, t, history, available_balance, fraud_payees):
        self.ev = ev
        self.t = t
        self.history = history
        self.available = available_balance
        self.fraud_payees = fraud_payees
        self.cache = {}

    def get(self, name):
        if name not in self.cache:
            self.cache[name] = self._compute(name)
        return self.cache[name]

    def _compute(self, name):
        ev = self.ev
        typ = ev.get("type")
        if name in EVENT_FIELDS:
            return get_path(ev, name[len("event."):])
        if name in FEATURES:
            return compute_feature(name, ev, self.t, self.history)
        is_out = typ in MONEY_OUT
        if name == "account.balance":
            return self.available if is_out else MISSING
        if name == "txn.hour":
            return dhaka_dt(self.t).hour if is_out else MISSING
        if name == "txn.geo_is_home":
            if not is_out:
                return MISSING
            g = get_path(ev, "geo")
            if g is MISSING:
                return MISSING
            h = get_path(ev, "customer.home_geo")
            return g == h
        if name == "txn.amount_pct_of_monthly_avg":
            if not is_out:
                return MISSING
            a = get_path(ev, "amount")
            avg = get_path(ev, "customer.avg_monthly_out")
            if a is MISSING:
                return MISSING
            if avg is MISSING or not isinstance(avg, int):
                avg = 0
            return (a * 100) // max(1, avg)
        if typ != "TRANSFER":
            return MISSING
        cp = ev.get("counterparty") or {}
        if name == "counterparty.is_new":
            return cp.get("first_seen") is None
        if name == "counterparty.first_seen_days":
            d = parse_date(cp.get("first_seen"))
            if d is None:
                return MISSING
            return (dhaka_dt(self.t).date() - d).days
        if name == "counterparty.confirmed_fraud":
            return cp.get("account_id") in self.fraud_payees
        if name == "counterparty.mins_since_beneficiary_add":
            payee = cp.get("account_id")
            cust = get_path(ev, "customer.id")
            for e, et in reversed(self.history):
                if (e.get("type") == "BENEFICIARY_ADD"
                        and get_path(e, "customer.id") == cust
                        and get_path(e, "beneficiary.account_id") == payee):
                    return (self.t - et) // 60
            return MISSING
        return MISSING
