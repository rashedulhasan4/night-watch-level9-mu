"""Request validation (Problem Statement §7, §8.4)."""
from .timeutil import parse_ts, parse_date


class Invalid(Exception):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code = code
        self.status = status


SEGMENTS = {"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"}
AGE_BANDS = {"18-25", "26-35", "36-45", "46-59", "60+"}
RAILS = {"NPSB", "BEFTN", "RTGS", "INTERNAL"}
ENTRY_MODES = {"ONLINE", "POS"}
VERDICTS = {"FRAUD", "LEGIT"}

STR, INT, POSINT, NONNEG, BOOL, TS, OBJ, LIST = "str", "int", "posint", "nonneg", "bool", "ts", "obj", "list"


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def check_value(v, kind):
    if isinstance(kind, set):
        return isinstance(v, str) and v in kind
    if kind == STR:
        return isinstance(v, str)
    if kind == INT:
        return _is_int(v)
    if kind == POSINT:
        return _is_int(v) and v > 0
    if kind == NONNEG:
        return _is_int(v) and v >= 0
    if kind == BOOL:
        return isinstance(v, bool)
    if kind == TS:
        return parse_ts(v) is not None
    if kind == OBJ:
        return isinstance(v, dict)
    if kind == LIST:
        return isinstance(v, list)
    return True


def require(obj, fields):
    """fields: list of (name, kind). Missing first across all, then invalid."""
    for name, _ in fields:
        if name not in obj or obj[name] is None:
            raise Invalid("MISSING_FIELD")
    for name, kind in fields:
        if not check_value(obj[name], kind):
            raise Invalid("INVALID_FIELD")


CUSTOMER = [("id", STR), ("segment", SEGMENTS), ("age_band", AGE_BANDS),
            ("account_age_days", NONNEG), ("last_active_days", NONNEG),
            ("avg_monthly_out", NONNEG), ("home_geo", STR)]

TYPE_FIELDS = {
    "ANALYST_VERDICT": [("ref_seq", INT), ("verdict", VERDICTS)],
    "BENEFICIARY_ADD": [("customer", OBJ), ("beneficiary", OBJ)],
    "BILL_PAY": [("customer", OBJ), ("account_id", STR), ("amount", POSINT), ("biller_category", STR)],
    "CARD_TXN": [("customer", OBJ), ("account_id", STR), ("amount", POSINT), ("card_id", STR),
                 ("merchant", OBJ), ("entry_mode", ENTRY_MODES)],
    "DEVICE_CHANGE": [("customer", OBJ), ("old_device_id", STR), ("new_device_id", STR)],
    "LOGIN": [("customer", OBJ), ("device_id", STR), ("geo", STR), ("success", BOOL)],
    "MFS_CASHOUT": [("customer", OBJ), ("account_id", STR), ("amount", POSINT), ("agent_id", STR), ("geo", STR)],
    "PASSWORD_RESET": [("customer", OBJ), ("device_id", STR), ("method", STR)],
    "REMITTANCE_IN": [("customer", OBJ), ("account_id", STR), ("amount", POSINT), ("source_country", STR)],
    "RULES_UPDATE": [("rules", OBJ)],
    "SALARY_CREDIT": [("customer", OBJ), ("account_id", STR), ("amount", POSINT), ("source", STR)],
    "SESSION_END": [],
    "SESSION_START": [("config", OBJ)],
    "SIM_SWAP": [("customer", OBJ)],
    "TRANSFER": [("customer", OBJ), ("account_id", STR), ("amount", POSINT), ("rail", RAILS),
                 ("device_id", STR), ("geo", STR), ("counterparty", OBJ)],
}
EVENT_TYPES = set(TYPE_FIELDS)
MONEY_TYPES = {"BILL_PAY", "CARD_TXN", "MFS_CASHOUT", "TRANSFER", "SALARY_CREDIT", "REMITTANCE_IN"}

ENVELOPE = [("session_id", STR), ("seq", POSINT), ("type", STR), ("ts", TS), ("received_at", TS)]


def validate_ruleset(rs):
    require(rs, [("version", STR), ("default", OBJ), ("rules", LIST)])
    require(rs["default"], [("decision", {"APPROVE", "HOLD", "DECLINE"}), ("reason", STR)])
    for r in rs["rules"]:
        if not isinstance(r, dict):
            raise Invalid("INVALID_FIELD")
        require(r, [("id", STR), ("priority", INT), ("enabled", BOOL), ("text", STR)])


def validate_event(ev):
    """Validate everything that does not need session state. Raises Invalid."""
    if not isinstance(ev, dict):
        raise Invalid("MALFORMED_JSON")
    for name, _ in ENVELOPE:
        if name not in ev or ev[name] is None:
            raise Invalid("MISSING_FIELD")
    if not isinstance(ev["type"], str):
        raise Invalid("INVALID_FIELD")
    if ev["type"] not in EVENT_TYPES:
        raise Invalid("UNKNOWN_TYPE")
    for name, kind in ENVELOPE:
        if not check_value(ev[name], kind):
            raise Invalid("INVALID_FIELD")
    if parse_ts(ev["received_at"]) < parse_ts(ev["ts"]):
        raise Invalid("INVALID_FIELD")
    typ = ev["type"]
    fields = TYPE_FIELDS[typ]
    require(ev, fields)
    if "customer" in dict(fields):
        require(ev["customer"], CUSTOMER)
    if typ == "TRANSFER":
        cp = ev["counterparty"]
        require(cp, [("account_id", STR), ("bank", STR), ("name", STR)])
        if "first_seen" not in cp:
            raise Invalid("MISSING_FIELD")
        if cp["first_seen"] is not None and parse_date(cp["first_seen"]) is None:
            raise Invalid("INVALID_FIELD")
    if typ == "CARD_TXN":
        require(ev["merchant"], [("id", STR), ("category", STR), ("country", STR)])
    if typ == "BENEFICIARY_ADD":
        require(ev["beneficiary"], [("account_id", STR), ("bank", STR), ("name", STR)])
    if typ in ("TRANSFER", "MFS_CASHOUT"):
        if ev.get("memo") is not None and not isinstance(ev["memo"], str):
            raise Invalid("INVALID_FIELD")
    if typ == "SESSION_START":
        cfg = ev["config"]
        require(cfg, [("night_start", TS), ("night_end", TS), ("hold_capacity_per_hour", NONNEG),
                      ("gap_timeout_ms", NONNEG), ("accounts", LIST), ("rules", OBJ)])
        for a in cfg["accounts"]:
            if not isinstance(a, dict):
                raise Invalid("INVALID_FIELD")
            require(a, [("account_id", STR), ("customer_id", STR), ("balance", INT)])
        validate_ruleset(cfg["rules"])
    if typ == "RULES_UPDATE":
        validate_ruleset(ev["rules"])
