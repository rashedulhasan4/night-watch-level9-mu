"""Deterministic English -> rule compiler following Rule Language §1.7 conventions.

parse_rule(text) -> {"when":..., "then":{...}, "stop": bool} or raises ParseError.
"""
import re


class ParseError(Exception):
    pass


REASONS = [
    (r"account takeover", "ACCOUNT_TAKEOVER"),
    (r"mule activity", "MULE_ACTIVITY"),
    (r"social engineering scam", "SOCIAL_ENGINEERING_SCAM"),
    (r"card testing", "CARD_TESTING"),
    (r"dormant reactivation", "DORMANT_REACTIVATION"),
    (r"no fraud reason", "NONE"),
]

STOP_RE = re.compile(
    r"(?:,?\s*(?:and|then)\s+)?(?:once (?:that|this|it) (?:matches|happens)[,]?\s*)?"
    r"(?:don'?t|do not|never)\s+check\s+any\s+(?:further|more|other|later)\s+rules?", re.I)
CONT_RE = re.compile(r"(?:,?\s*(?:and|then)\s+)?(?:(?:once|if) (?:that|this|it) (?:matches|happens)[,]?\s*)?"
                     r"keep\s+checking\s+the\s+rest(?:\s+of\s+the\s+rules)?", re.I)
DEC_RE = re.compile(r"\b(decline|hold|approve)(?:s|d)?\b(?:\s+it\b)?(?:\s+for\s+(?:the\s+)?analysts?(?:\s+to\s+review)?)?", re.I)
REASON_RE = re.compile(r"\b(?:as|with|for)\s+(?:an?\s+)?(?:likely\s+)?(account takeover|mule activity|social engineering scam|card testing|dormant reactivation|no fraud reason)\b", re.I)
FREEZE_RE = re.compile(r"(?:,?\s*(?:and|then)\s+)?(?:also\s+)?freeze\s+the\s+account", re.I)

SEGMENTS = {"student": "STUDENT", "students": "STUDENT", "salaried": "SALARIED",
            "business": "BUSINESS", "elderly": "ELDERLY", "expat family": "EXPAT_FAMILY",
            "expat_family": "EXPAT_FAMILY", "expat-family": "EXPAT_FAMILY", "general": "GENERAL"}
RAILS = ["NPSB", "BEFTN", "RTGS", "INTERNAL"]
TYPES_WORDS = [
    (r"mfs cash[- ]?outs?|cash[- ]?outs?", "MFS_CASHOUT"),
    (r"card payments?", "CARD_TXN"),
    (r"bill payments?", "BILL_PAY"),
    (r"salary credits?", "SALARY_CREDIT"),
    (r"incoming remittances?", "REMITTANCE_IN"),
    (r"transfers?", "TRANSFER"),
    (r"sim swaps?", "SIM_SWAP"),
    (r"device changes?", "DEVICE_CHANGE"),
    (r"password resets?", "PASSWORD_RESET"),
    (r"beneficiary adds?", "BENEFICIARY_ADD"),
    (r"logins?", "LOGIN"),
    (r"analyst verdicts?", "ANALYST_VERDICT"),
]


# ---------------------------------------------------------------- protection
class Prot:
    def __init__(self):
        self.q = []  # quoted strings

    def protect(self, text):
        def qsub(m):
            self.q.append(m.group(1))
            return f" QQ{len(self.q) - 1}QQ "
        text = re.sub(r'"([^"]*)"', qsub, text)
        return text


def normalize(text):
    text = (text.replace("“", '"').replace("”", '"').replace("‘", "'")
            .replace("’", "'").replace("–", "-").replace("—", " - "))
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------- outcome
def extract_outcome(text):
    """Returns (cond_text, then, stop)."""
    stop = None
    m = STOP_RE.search(text)
    if m:
        stop = True
        text = text[:m.start()] + " " + text[m.end():]
    else:
        m = CONT_RE.search(text)
        if m:
            stop = False
            text = text[:m.start()] + " " + text[m.end():]
    if stop is None:
        raise ParseError("stop not said")
    freeze = False
    m = FREEZE_RE.search(text)
    if m:
        freeze = True
        text = text[:m.start()] + " " + text[m.end():]
    decs = list(DEC_RE.finditer(text))
    if not decs:
        raise ParseError("no decision")
    d = decs[-1] if len(decs) > 1 else decs[0]
    decision = d.group(1).upper()
    text = text[:d.start()] + " @@OUT@@ " + text[d.end():]
    reason = None
    m = REASON_RE.search(text)
    if m:
        for pat, code in REASONS:
            if re.fullmatch(pat, m.group(1).lower()):
                reason = code
        text = text[:m.start()] + " " + text[m.end():]
    if reason is None:
        raise ParseError("no reason")
    # condition = everything except the outcome marker, minus glue
    text = re.sub(r"\s+", " ", text)
    return text, {"decision": decision, "reason": reason, "freeze": freeze and decision == "DECLINE"}, stop


def condition_text(text):
    """Strip glue around the outcome marker; return the condition part."""
    text = re.sub(r"^\s*(?:here'?s|here is|this is) (?:the|a|our|one) (?:rule|check)\s*:?|\b(?:after|once|then|so) you\b|\b,?\s*which you (?:should )?do\b|\byou should\b|\bplease\b|\bthe desk wants you to\b", " ", text, flags=re.I)
    text = re.sub(r"\b(?:when|if|once) (?:you see (?:that|this)|that happens|so|that is the case|all that is true)\b\s*,?|\bin (?:that|this|which) case\b\s*,?", " ", text, flags=re.I)
    parts = [p for p in re.split(r"@@OUT@@", text)]
    before = parts[0]
    after = parts[1] if len(parts) > 1 else ""
    # outcome first: "Decline it ... when/if COND"
    b = before.strip(" ,.;:")
    b = re.sub(r"^(?:then|so|and)\s+", "", b, flags=re.I)
    b = re.sub(r"(?:,|\.)?\s*(?:then|so)$", "", b.strip(" ,.;:"), flags=re.I)
    a = after.strip(" ,.;:")
    cands = []
    if b and re.search(r"[a-z]", b, re.I):
        cands.append(b)
    if a and re.search(r"[a-z]", a, re.I):
        cands.append(a)
    if not cands:
        return ""
    cond = " . ".join(cands)
    cond = cond.strip(" ,.;:")
    cond = re.sub(r"^(?:if|when|whenever|in case|where|in the case that)\s+", "", cond, flags=re.I)
    cond = re.sub(r"^(?:and\s+)?(?:only\s+)?(?:if|when|whenever)\s+", "", cond, flags=re.I)
    cond = re.sub(r"\s*,?\s*(?:then|in that case|in which case)$", "", cond, flags=re.I)
    return cond.strip(" ,.;:")


# ---------------------------------------------------------------- structure
OUT4_RE = re.compile(
    r"(?:an?\s+)?(?:outgoing\s+payments?\s*)?\(?\s*(?:an?\s+)?transfers?,\s*(?:mfs\s+)?cash[- ]?outs?,\s*card\s+payments?,?\s*(?:or|and)\s+bill\s+payments?\s*\)?",
    re.I)


def tokenize_structure(cond):
    """Split condition into a token list of structure words and leaf clauses."""
    s = cond
    s = OUT4_RE.sub(" OUTFOUR ", s)
    s = re.sub(r",?\s*\b(?:not counting|excluding|without counting|leaving out)\s+(?:this|the current)\s*(?:one|event|transfer|payment|cash[- ]?out)?(?:\s+itself)?\s*,?", " EXCLTHIS ", s, flags=re.I)
    s = re.sub(r",?\s*\b(?:including|counting|plus|together with)\s+(?:this|the current|the present)\s*(?:one|event|transfer|payment|cash[- ]?out|card payment)?(?:\s+itself)?(?:\s+too)?\s*,?", " INCLTHIS ", s, flags=re.I)
    s = re.sub(r",?\s*\b(?:this|the current)\s+(?:one|event|transfer|payment|cash[- ]?out)\s+included\s*,?", " INCLTHIS ", s, flags=re.I)
    # protect comparator 'or' forms
    s = re.sub(r"\bor\s+more\b", "ORMORE", s, flags=re.I)
    s = re.sub(r"\bor\s+less\b", "ORLESS", s, flags=re.I)
    s = re.sub(r"\bor\s+fewer\b", "ORLESS", s, flags=re.I)
    s = re.sub(r"\bmissing\s+or\s+null\b", "MISSINGNULL", s, flags=re.I)
    s = re.sub(r"\btransfers?\s+(?:or|and)\s+logins?\b|\blogins?\s+(?:or|and)\s+transfers?\b", "TRORLOGIN", s, flags=re.I)
    s = re.sub(r"\btransfers?\s+(?:or|and)\s+(?:mfs\s+)?cash[- ]?outs?\b|\b(?:mfs\s+)?cash[- ]?outs?\s+(?:or|and)\s+transfers?\b", "TRORCASH", s, flags=re.I)
    # protect value lists after one of / none of / any of these
    elem = r"(?:QQ\d+QQ|-?\d+|true|false|null|[A-Z][A-Z0-9_+\-]*|\d+-\d+|60\+)"
    sep = r"(?:\s*,\s*(?:or\s+|and\s+)?|\s+or\s+|\s+and\s+)"
    lst = re.compile(r"((?:is\s+)?(?:one|none|any)\s+of(?:\s+these)?(?:\s+values)?(?:,\s*ignoring\s+case)?\s*:?\s*)(" + elem + r"(?:" + sep + elem + r")*)")

    def lsub(m):
        items = re.findall(elem, m.group(2))
        return re.sub(r"[,:]", " ", m.group(1)) + " LIST[" + "|".join(items) + "] "
    s = lst.sub(lsub, s)
    s = re.sub(r"\b(one|none) of an empty list(?: of values)?\s*,?\s*which is (?:never|always) true", r"\1 of LIST[] ", s, flags=re.I)
    # empty-group phrasing
    s = re.sub(r"all of an empty list of conditions (?:are|is) (?:met|true)\s*,?\s*which is always true", " ⟪EMPTYALL⟫ ", s, flags=re.I)
    s = re.sub(r"any (?:one )?of an empty list of conditions (?:are|is) (?:met|true)\s*,?\s*which is never true", " ⟪EMPTYANY⟫ ", s, flags=re.I)

    # structure markers
    reps = [
        (r"\bit\s+is\s+not\s+the\s+case\s+that\b|\bit's\s+not\s+the\s+case\s+that\b", " ⟪NOT⟫ "),
        (r"\b(?:and\s+)?on\s+top\s+of\s+(?:both|all|each)\s+of\s+(?:those|these|them)\s*,?", " ⟪AND⟫ "),
        (r"\b(?:when\s+)?(?:two|three|four|five|six|\d+)\s+things\s+(?:all\s+)?(?:come\s+together|are\s+(?:all\s+)?true|all\s+hold|hold|happen(?:\s+together)?|are\s+met)\s*:", " ⟪ALL⟫ "),
        (r"\b(?:all|each)\s+of\s+(?:these|the\s+following)(?:\s+\w+)?\s*(?:are\s+(?:true|met)|hold)?\s*:", " ⟪ALL⟫ "),
        (r"\b(?:any|at\s+least)\s+one\s+of\s+(?:these|the\s+following)(?:\s+\w+)?\s*(?:is\s+(?:true|met)|holds)?\s*:", " ⟪ANY⟫ "),
        (r"\bany\s+of\s+(?:these|the\s+following)(?:\s+\w+)?\s*(?:is\s+(?:true|met)|holds)?\s*:", " ⟪ANY⟫ "),
        (r"\bboth\b", " ⟪BOTH⟫ "),
        (r"\beither\b", " ⟪EITHER⟫ "),
    ]
    for pat, rep in reps:
        s = re.sub(pat, rep, s, flags=re.I)
    s = re.sub(r"\s*[;.,:]\s*", " ⟪,⟫ ", s)
    s = re.sub(r"(?<!⟪)\band\b(?!⟫)", " ⟪and⟫ ", s, flags=re.I)
    s = re.sub(r"(?<!⟪)\bor\b(?!⟫)", " ⟪or⟫ ", s, flags=re.I)
    toks = []
    for part in re.split(r"(⟪[^⟫]+⟫)", s):
        part = part.strip()
        if not part:
            continue
        if part.startswith("⟪"):
            toks.append(part[1:-1])
        else:
            toks.append(("LEAF", part))
    return toks


class StructParser:
    def __init__(self, toks, leaf_fn):
        self.t = toks
        self.i = 0
        self.leaf_fn = leaf_fn

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def skip_seps(self):
        while self.peek() in (",",):
            self.i += 1

    def parse(self):
        node = self.parse_list(top=True)
        if self.i < len(self.t):
            raise ParseError("trailing tokens")
        return node

    def parse_list(self, top=False, stop_at_end=True):
        items = []
        conns = set()
        self.skip_seps()
        items.append(self.parse_item())
        while True:
            p = self.peek()
            if p is None:
                break
            if p in (",", "and", "or", "AND"):
                # consume separators
                while self.peek() in (",", "and", "or", "AND"):
                    tok = self.t[self.i]
                    if tok in ("and", "AND"):
                        conns.add("and")
                    elif tok == "or":
                        conns.add("or")
                    self.i += 1
                if self.peek() is None:
                    break
                items.append(self.parse_item())
            else:
                raise ParseError(f"unexpected {p}")
        if len(items) == 1:
            return items[0]
        if conns == {"or"}:
            return {"any": items}
        if "or" in conns:
            raise ParseError("mixed and/or")
        return {"all": items}

    def parse_item(self):
        self.skip_seps()
        p = self.peek()
        if p is None:
            raise ParseError("empty item")
        if isinstance(p, tuple):
            self.i += 1
            return self.leaf_fn(p[1])
        self.i += 1
        if p == "NOT":
            return {"not": self.parse_item()}
        if p == "BOTH":
            a = self.parse_item()
            self.skip_seps()
            if self.peek() != "and":
                raise ParseError("both without and")
            self.i += 1
            b = self.parse_item()
            return {"all": [a, b]}
        if p == "EITHER":
            items = [self.parse_item()]
            while True:
                q = self.peek()
                if q == ",":
                    # comma inside an either-list only if an 'or' follows later before end of group
                    j = self.i
                    while j < len(self.t) and self.t[j] == ",":
                        j += 1
                    if j < len(self.t) and self.t[j] == "or":
                        self.i = j
                        q = "or"
                    elif j < len(self.t) and isinstance(self.t[j], tuple) and self._or_ahead(j):
                        self.i = j
                        items.append(self.parse_item())
                        continue
                    else:
                        break
                if q == "or":
                    self.i += 1
                    items.append(self.parse_item())
                    break
                break
            if len(items) < 2:
                raise ParseError("either without or")
            return {"any": items}
        if p in ("ALL", "ANY"):
            items = []
            conns = set()
            self.skip_seps()
            items.append(self.parse_item())
            while self.peek() in (",", "and", "or"):
                while self.peek() in (",", "and", "or"):
                    if self.t[self.i] in ("and", "or"):
                        conns.add(self.t[self.i])
                    self.i += 1
                if self.peek() is None:
                    break
                items.append(self.parse_item())
            return {"all": items} if p == "ALL" else {"any": items}
        if p == "EMPTYALL":
            return {"all": []}
        if p == "EMPTYANY":
            return {"any": []}
        raise ParseError(f"bad token {p}")

    def _or_ahead(self, j):
        # look for 'or' before the next top-level 'and'
        k = j
        while k < len(self.t):
            if self.t[k] == "or":
                return True
            if self.t[k] in ("and", "AND"):
                return False
            k += 1
        return False


# ---------------------------------------------------------------- leaves
NUM = r"(-?\d+)"


def _window(s):
    m = re.search(r"(?:in|within|during|over)?\s*the\s+(?:last\s+|past\s+|previous\s+)?(\d+)\s+minutes?\s+(?:before|leading up to|prior to|up to|ending (?:at|with))", s, re.I)
    if m:
        return int(m.group(1)), s[:m.start()] + " " + s[m.end():]
    m = re.search(r"(?:in|within|during|over)\s+the\s+(?:last|past|previous)\s+(\d+)\s+minutes?", s, re.I)
    if m:
        return int(m.group(1)), s[:m.start()] + " " + s[m.end():]
    return None, s


class Leaf:
    def __init__(self, prot):
        self.prot = prot

    def value_of(self, tok):
        tok = tok.strip()
        m = re.fullmatch(r"QQ(\d+)QQ", tok)
        if m:
            return self.prot.q[int(m.group(1))]
        if re.fullmatch(r"-?\d+", tok):
            return int(tok)
        if tok.lower() == "true":
            return True
        if tok.lower() == "false":
            return False
        if tok.lower() == "null":
            return None
        return tok

    def list_values(self, s):
        m = re.search(r"LIST\[([^\]]*)\]", s)
        if not m:
            return None
        if m.group(1) == "":
            return []
        return [self.value_of(x) for x in m.group(1).split("|")]

    def __call__(self, raw):
        s = raw.strip(" ,.;:")
        low = s.lower()
        if "empty list of values" in low:
            # "is one of an empty list of values, which is never true"
            fact = self.fact_of(low, s, None)
            op = "not_in" if re.search(r"\bnone of\b", low) else "in"
            return {"fact": fact, "op": op, "value": []}
        window, rest = _window(s)
        fact = self.fact_of(rest.lower(), rest, window)
        if fact is None:
            raise ParseError(f"unknown fact: {raw}")
        if fact == "UNKNOWN":
            fact = "x.unknown"
        return self.compare(fact, rest)

    # ---- comparison
    def compare(self, fact, s):
        low = s.lower()
        # strip feature filters that carry numbers
        if fact == "f.dev_big_60m":
            low = re.sub(r"(?:of|for|worth)?\s*(?:at least\s+10000|10000\s*ORMORE|10000 or more)(?:\s+taka)?(?:\s+each)?", " ", low, flags=re.I)
        if fact == "f.small_card_10m":
            low = re.sub(r"(?:of|for|worth)?\s*(?:at most\s+100|no more than\s+100|100\s*ORLESS|100 or less)(?:\s+taka)?(?:\s+each)?", " ", low, flags=re.I)
        orig = s
        if fact in ("event.customer.age_band", "event.customer.segment", "event.rail", "event.entry_mode", "event.type") and self.list_values(orig) is None:
            ev = self.enum_value(fact, low)
            if ev is not None:
                vals, eneg = ev
                if len(vals) == 1:
                    return {"fact": fact, "op": "neq" if eneg else "eq", "value": vals[0]}
                return {"fact": fact, "op": "not_in" if eneg else "in", "value": vals}
        if "missingnull" in low or re.search(r"\bis missing\b", low):
            if re.search(r"\bnot\b", low.split("missingnull")[0][-25:]) and False:
                pass
            return {"fact": fact, "op": "is_missing", "value": None}
        lv = self.list_values(orig)
        if lv is not None:
            if re.search(r"contains? any", low):
                return {"fact": fact, "op": "contains_any", "value": lv}
            if re.search(r"\bnone of\b|\bnot one of\b", low):
                return {"fact": fact, "op": "not_in", "value": lv}
            return {"fact": fact, "op": "in", "value": lv}
        if re.search(r"contains? any", low):
            vals = [self.prot.q[int(x)] for x in re.findall(r"qq(\d+)qq", low)]
            return {"fact": fact, "op": "contains_any", "value": vals}
        # typed value phrases
        typed = None
        m = re.search(r"the number\s+" + NUM, low)
        if m:
            typed = int(m.group(1))
        m2 = re.search(r"the string\s+qq(\d+)qq", low)
        if m2:
            typed = self.prot.q[int(m2.group(1))]
        neg = bool(re.search(r"\bis not equal to\b|\bnot equal to\b|\bsomething other than\b|\bis not\b|\bisn't\b|\bdoes not equal\b|\bdoesn't equal\b|\bother than\b", low))
        # numeric comparisons
        for pat, op in ((NUM + r"(?:\s+[a-z'%]+){0,3}?\s*ormore", "gte"),
                        (r"at least\s+" + NUM, "gte"),
                        (NUM + r"(?:\s+[a-z'%]+){0,3}?\s*orless", "lte"),
                        (r"no more than\s+" + NUM, "lte"),
                        (r"at most\s+" + NUM, "lte"),
                        (r"more than\s+" + NUM, "gt"),
                        (r"greater than\s+" + NUM, "gt"),
                        (r"(?:less|fewer) than\s+" + NUM, "lt")):
            m = re.search(pat, low)
            if m and typed is None:
                v = int(m.group(1))
                # "N minutes ago or less" etc already captured by ORLESS
                return {"fact": fact, "op": op, "value": v}
        if typed is not None:
            return {"fact": fact, "op": "neq" if neg else "eq", "value": typed}
        # explicit boolean/null literal
        m = re.search(r"\b(true|false|null)\b", low)
        if m and not re.search(r"qq\d+qq", low):
            v = {"true": True, "false": False, "null": None}[m.group(1)]
            return {"fact": fact, "op": "neq" if neg else "eq", "value": v}
        # quoted value
        qs = re.findall(r"qq(\d+)qq", low)
        if qs:
            return {"fact": fact, "op": "neq" if neg else "eq", "value": self.prot.q[int(qs[-1])]}
        # enum values in plain words
        ev = self.enum_value(fact, low)
        if ev is not None:
            vals, eneg = ev
            neg = neg or eneg
            if len(vals) == 1:
                return {"fact": fact, "op": "neq" if neg else "eq", "value": vals[0]}
            return {"fact": fact, "op": "not_in" if neg else "in", "value": vals}
        # implicit booleans
        if fact in BOOL_FACTS:
            val = BOOL_FACTS[fact](low)
            return {"fact": fact, "op": "eq", "value": val}
        # bare number equality: "equals 5", "is 5"
        m = re.search(r"(?:equals?|equal to|is|exactly|of)\s+" + NUM + r"\b", low)
        if m:
            return {"fact": fact, "op": "neq" if neg else "eq", "value": int(m.group(1))}
        raise ParseError(f"no comparison: {s}")

    def enum_value(self, fact, low):
        vals = []
        if fact == "event.rail":
            vals = [r for r in RAILS if re.search(r"\b" + r.lower() + r"\b", low)]
        elif fact == "event.customer.segment":
            for w, v in SEGMENTS.items():
                if re.search(r"\b" + w + r"\b", low) and v not in vals:
                    vals.append(v)
        elif fact == "event.customer.age_band":
            m = re.search(r"(\d+)\s*(?:-|to)\s*(\d+)", low)
            if m:
                vals = [f"{m.group(1)}-{m.group(2)}"]
            elif re.search(r"60\s*(?:ormore|\+|and over|and above|or older)|at least 60|60 or more", low):
                vals = ["60+"]
        elif fact == "event.entry_mode":
            if re.search(r"\bonline\b", low):
                vals.append("ONLINE")
            if re.search(r"\bpos\b|point of sale|in person|in a shop|at a (?:shop|store|terminal)", low):
                vals.append("POS")
        elif fact == "event.verdict":
            vals = [v for v in ("FRAUD", "LEGIT") if v.lower() in low]
        elif fact == "event.type":
            for pat, code in TYPES_WORDS:
                if re.search(r"\b(?:" + pat + r")\b", low):
                    vals.append(code)
                    low = re.sub(r"\b(?:" + pat + r")\b", " ", low)
        if not vals:
            return None
        neg = bool(re.search(r"\bnot\b|\bother than\b|\bisn't\b", low))
        return vals, neg

    # ---- fact classification
    def fact_of(self, low, s, w):
        has = lambda p: re.search(p, low) is not None  # noqa: E731
        OUT4 = has(r"outfour") or has(r"outgoing payments?")
        since = has(r"\bago\b|\bsince\b|minutes? (?:have|has) passed|minutes? (?:after|before) this|how long")
        ago_only = since and w is None
        count = has(r"\bnumber of\b|\btimes?\b|\bhow many\b|\bcount\b|\d+\s*(?:ormore|orless)?\s*(?:outgoing|earlier|previous|other|separate)?\s*(?:payments?|transfers?|cash[- ]?outs?|logins?|card payments?|bill payments?|outfour)|\b(?:payments?|transfers?|cash[- ]?outs?|bill payments?)\b")
        largest = has(r"\blargest\b|\bbiggest\b|\bhighest\b|\bmaximum\b|\bmax\b|\blargest single\b")
        total = has(r"\btotal\b|\bsum\b|\badded up\b|\bcombined\b|\baltogether\b|\bin all\b|\bput together\b")
        distinct = has(r"\bdifferent\b|\bdistinct\b|\bseparate\b|\bunique\b")
        inc = has(r"inclthis|includ|counting this|this one counts|as well as this|this (?:one|transfer|payment|cash[- ]?out|event) too|plus this")
        device_key = has(r"same device|this device|that device|the device\b|from the device|on the device|this phone")
        card_key = has(r"same card|this card|that card|the card")
        payee_key = has(r"same payee|this payee|that payee|the payee(?:'s)? account|payee account|to the payee|into the payee|to this account|the receiving account|the same receiving")

        # ---- minutes since
        if ago_only or (since and not count):
            if has(r"\bsim\b"):
                return "f.mins_since_sim_swap"
            if has(r"beneficiar|saved .*payee|added .*payee|payee .*(?:saved|added)"):
                return "counterparty.mins_since_beneficiary_add"
            if has(r"device change|changed (?:their |the |his |her )?device|moved .* (?:to )?(?:a )?new device|switched device"):
                return "f.mins_since_device_change"
            if has(r"password"):
                return "f.mins_since_reset"
            if has(r"log ?in|logged in|log-in|sign ?in|signed in"):
                if has(r"fail|unsuccessful|wrong|did ?n[o']t (?:work|succeed)|bad"):
                    return "f.mins_since_fail"
                return "f.mins_since_login"
            if OUT4:
                return "f.mins_since_out"
            if has(r"first paid|first sent|first payment"):
                return "counterparty.first_seen_days"
        if has(r"first paid|first sent|first payment to|first time .* paid") and has(r"\bdays?\b"):
            return "counterparty.first_seen_days"
        if has(r"date .* first paid|first[- ]seen date|date (?:on which|when) .* first"):
            return "event.counterparty.first_seen"
        # ---- last values
        if has(r"\bmemo\b|\bnote\b|\breference text\b|\bmessage\b") and has(r"\blast\b|\blatest\b|\bprevious\b|\bearlier\b|\bmost recent\b|\bbefore this\b"):
            if has(r"cash[- ]?out|trorcash"):
                return "f.last_out_memo"
            return "f.last_memo"
        if has(r"password") and has(r"method|\bby\b|\bvia\b|\bthrough\b|how"):
            return "f.last_reset_method"
        if has(r"new device") and has(r"latest|last|most recent") and not since:
            return "f.new_device"
        # ---- window features
        if w is not None or distinct or largest or total:
            if has(r"log ?ins?|logged in|log-ins?|sign ?ins?|to log in|tried to log"):
                if distinct and has(r"devices?") and not device_key:
                    return "f.devices_60m"
                if device_key and (distinct and has(r"customers?|people|users|persons")):
                    return "f.dev_people_60m"
                if has(r"fail|unsuccessful|wrong|did ?n[o']t (?:work|succeed)|bad"):
                    if device_key:
                        return "f.dev_fail_30m"
                    if w == 25:
                        return "f.failed_25m"
                    if w in (20, 30, 45, 60):
                        return f"f.failed_logins_{w}m"
                    return "UNKNOWN"
            if has(r"trorlogin") or (has(r"logins?") and has(r"transfers?") and not OUT4):
                if distinct and device_key:
                    return "f.dev_people_60m"
                if total:
                    return "f.cust_amt_60m"
            if device_key and distinct and has(r"customers?|people|users|persons"):
                return "f.dev_people_60m"
            if device_key and (has(r"trorcash") or (has(r"transfers?") and has(r"cash[- ]?outs?"))):
                return "f.dev_big_60m"
            if distinct and has(r"\bagents?\b"):
                return "f.agents_90m"
            if distinct and (payee_key or has(r"payee|receiv|recipient")) and has(r"accounts?|senders?|payers?|people|customers?"):
                if w == 15:
                    return "f.senders_15m"
                if w == 30:
                    return "f.cp_senders_30m"
                if w == 60:
                    return "f.senders_to_cp_60m" if inc else "f.payers_60m"
                return "UNKNOWN"
            if has(r"card payments?|card transactions?|payments? (?:on|with|made with) (?:the same|this) card|charges? on"):
                if largest:
                    if w == 120:
                        return "f.card_max_120m"
                    if w == 30:
                        return "f.card_max_30m"
                    return "UNKNOWN"
                if has(r"\b100\b") and w == 10:
                    return "f.small_card_10m"
                return {5: "f.card_cnt_5m", 10: "f.card_count_10m", 15: "f.card_txn_15m", 30: "f.card_30m"}.get(w, "UNKNOWN")
            if OUT4:
                if total:
                    if w == 30 and inc:
                        return "f.out_sum_30m_inc"
                    if w in (15, 30, 60, 90):
                        return f"f.out_sum_{w}m"
                    return "UNKNOWN"
                if w == 60:
                    return "f.out_cnt_60m"
                if w in (10, 15, 20, 25, 30):
                    return f"f.out_count_{w}m"
                return "UNKNOWN"
            if has(r"cash[- ]?outs?"):
                if largest:
                    return "f.cash_max_45m" if w == 45 else "UNKNOWN"
                if w == 10:
                    return "f.cashouts_10m"
                if w == 60:
                    return "f.cash_count_60m"
                return "UNKNOWN"
            if has(r"bill payments?|bills?\b"):
                return "f.bills_20m" if w == 20 else "UNKNOWN"
            if has(r"transfers?"):
                if largest:
                    return "f.tr_max_60m" if w == 60 else "UNKNOWN"
                if total and has(r"never paid|new payees?|not paid before|first time|payees? .*never|haven't paid|has not paid|had never"):
                    return "f.out_new_sum_90m" if w == 90 else "UNKNOWN"
            if w is not None:
                return "UNKNOWN"
        # ---- built-ins
        if has(r"confirmed|fraudster|known fraud"):
            return "counterparty.confirmed_fraud"
        if has(r"payee (?:is|was) new|new to (?:them|the customer|this customer)|never paid|new payee|not paid .* before|has(?:n't| not) paid|first time .*pa(?:y|id)|never sent|never (?:been )?paid|paid before|payee .* is new|is a new payee"):
            return "counterparty.is_new"
        if has(r"balance|could still spend|available"):
            return "account.balance"
        if has(r"\bhour\b|o'clock"):
            return "txn.hour"
        if has(r"percent|%|per cent") and has(r"month"):
            return "txn.amount_pct_of_monthly_avg"
        if has(r"average monthly|monthly average|usual monthly|avg monthly"):
            return "event.customer.avg_monthly_out"
        if has(r"\bhome\b") and not has(r"qq\d+qq|list\["):
            return "txn.geo_is_home"
        # ---- event fields
        if has(r"payee'?s? name|name of the payee|payee is named|payee called|payee's name"):
            return "event.counterparty.name"
        if has(r"payee'?s? bank|bank of the payee|payee banks? with|payee is at|payee's bank"):
            return "event.counterparty.bank"
        if has(r"payee'?s? account|payee account"):
            return "event.counterparty.account_id"
        if has(r"beneficiary'?s? (?:bank)|saved payee'?s? bank"):
            return "event.beneficiary.bank"
        if has(r"beneficiary'?s? (?:name)|saved payee'?s? name"):
            return "event.beneficiary.name"
        if has(r"beneficiary'?s? account|saved .*account"):
            return "event.beneficiary.account_id"
        if has(r"merchant'?s? category|kind of merchant|merchant (?:sells|category)|what the merchant sells|merchant is in the"):
            return "event.merchant.category"
        if has(r"merchant'?s? country|merchant (?:is )?(?:based |located )?in|country of the merchant|merchant country"):
            return "event.merchant.country"
        if has(r"merchant"):
            return "event.merchant.id"
        if has(r"biller|kind of bill|bill category|type of bill|bill is"):
            return "event.biller_category"
        if has(r"source country|remittance came from|came from|sent from abroad|country"):
            return "event.source_country"
        if has(r"salary|who paid|paid by|source"):
            return "event.source"
        if has(r"\bmemo\b|\bnote\b|\bmessage\b|\bwrote\b"):
            return "event.memo"
        if has(r"\brail\b|sent (?:by|over|via|through|on|using)|\bnpsb\b|\bbeftn\b|\brtgs\b|\binternal\b"):
            return "event.rail"
        if has(r"segment|elderly|students?\b|salaried|business customers?|expat|general customers?"):
            return "event.customer.segment"
        if has(r"\baged?\b|age band"):
            return "event.customer.age_band"
        if has(r"account (?:was )?opened|account (?:has been )?open|its account open|account age|account is .*days old|opened .* days"):
            return "event.customer.account_age_days"
        if has(r"last active|inactive|active .* days|days since .* active|dormant"):
            return "event.customer.last_active_days"
        if has(r"home (?:city|district|area|town|geo|location)|usual (?:city|district|place)"):
            return "event.customer.home_geo"
        if has(r"\bonline\b|point of sale|\bpos\b|entry mode|in person"):
            return "event.entry_mode"
        if has(r"\bagent\b"):
            return "event.agent_id"
        if has(r"card(?:'s)? (?:id|number)|the card used|card used"):
            return "event.card_id"
        if has(r"\bdevice\b"):
            return "event.device_id"
        if has(r"\bverdict\b"):
            return "event.verdict"
        if has(r"customer(?:'s)? id|customer is qq|customer identifier"):
            return "event.customer.id"
        if has(r"made (?:from|in)|\bplace\b|\bcity\b|\bdistrict\b|location|\bgeo\b|\bwhere\b"):
            return "event.geo"
        if has(r"\bamount\b|\btaka\b|\bfor\s+-?\d+|\bworth\b"):
            return "event.amount"
        if has(r"\btype\b|\bkind of event\b|\bit'?s an? |\bthis is an? |\bthe event is\b|\bis an? (?:transfer|card payment|bill payment|mfs cash-out)"):
            return "event.type"
        if has(r"risk score|score|velocity|rating"):
            return "UNKNOWN"
        return None


def _bool_neg(low):
    return bool(re.search(r"\bnot\b|\bisn't\b|\bwasn't\b|\bno\b|\bnever\b", low))


BOOL_FACTS = {
    "counterparty.is_new": lambda low: not bool(re.search(r"(?:has|have|had)\s+(?:already\s+)?paid\b(?!.*never)|\bnot (?:a )?new\b|\balready paid\b|\bpaid (?:them|this payee|it) before\b(?<!never paid them before)", low)) or bool(re.search(r"never", low)),
    "counterparty.confirmed_fraud": lambda low: not bool(re.search(r"\bnot\b|\bisn't\b|\bhasn't\b|\bhas not\b|\bnever\b", low)),
    "txn.geo_is_home": lambda low: not bool(re.search(r"\bnot\b|\boutside\b|\baway from\b|\bisn't\b|\bother than\b|\bdifferent\b", low)),
    "event.success": lambda low: not bool(re.search(r"fail|unsuccessful|not", low)),
}


def parse_rule(text):
    text = normalize(text)
    prot = Prot()
    ptext = prot.protect(text)
    rest, then, stop = extract_outcome(ptext)
    cond = condition_text(rest)
    if not cond:
        raise ParseError("no condition")
    toks = tokenize_structure(cond)
    leaf = Leaf(prot)
    when = StructParser(toks, leaf).parse()
    return {"when": when, "then": then, "stop": stop}
