import json, sys
sys.path.insert(0, '/home/user/nightwatch')
from app.parser import parse_rule

L = lambda f, o, v: {"fact": f, "op": o, "value": v}
CASES = [
("Hold it for the analysts as mule activity when the number of different accounts that sent transfers to the same payee account in the 15 minutes before this event, including this one, is 3 or more. Keep checking the rest.",
 L("f.senders_15m", "gte", 3), ("HOLD", "MULE_ACTIVITY", False, False)),
("If the card has been used for 3 or more card payments in the 5 minutes before this one, and the merchant's category is one of \"GAMING\", \"DIGITAL_GOODS\" or \"GIFT_CARDS\", decline it as card testing and don't check any further rules.",
 {"all": [L("f.card_cnt_5m", "gte", 3), L("event.merchant.category", "in", ["GAMING", "DIGITAL_GOODS", "GIFT_CARDS"])]}, ("DECLINE", "CARD_TESTING", False, True)),
("If the memo contains any of these, ignoring case: \"lottery\", \"prize\", \"বিকাশ\", and the customer is elderly, then hold it for the analysts as a social engineering scam, and keep checking the rest.",
 {"all": [L("event.memo", "contains_any", ["lottery", "prize", "বিকাশ"]), L("event.customer.segment", "eq", "ELDERLY")]}, ("HOLD", "SOCIAL_ENGINEERING_SCAM", False, False)),
("Decline it as a dormant reactivation and freeze the account if the customer was last active 365 days ago or more before tonight and the amount is more than 20000 Taka. Don't check any further rules.",
 {"all": [L("event.customer.last_active_days", "gte", 365), L("event.amount", "gt", 20000)]}, ("DECLINE", "DORMANT_REACTIVATION", True, True)),
("When it is not the case that the transfer is made from the customer's home city, and it's sent by RTGS, hold it as an account takeover and keep checking the rest.",
 {"all": [{"not": L("txn.geo_is_home", "eq", True)}, L("event.rail", "eq", "RTGS")]}, ("HOLD", "ACCOUNT_TAKEOVER", False, False)),
("If the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 60 minutes before this one is at least 100000 Taka, decline it as mule activity, and keep checking the rest.",
 L("f.out_sum_60m", "gte", 100000), ("DECLINE", "MULE_ACTIVITY", False, False)),
("Approve it with no fraud reason if the payee was first paid 30 days ago or more, and don't check any further rules.",
 L("counterparty.first_seen_days", "gte", 30), ("APPROVE", "NONE", False, True)),
("If the account made 2 or more MFS cash-outs in the 10 minutes before this event, and the cash-out went through 3 or more different agents in the 90 minutes before this event, counting this one, hold it for the analysts as mule activity and keep checking the rest.",
 {"all": [L("f.cashouts_10m", "gte", 2), L("f.agents_90m", "gte", 3)]}, ("HOLD", "MULE_ACTIVITY", False, False)),
("If the customer's password was reset 30 minutes ago or less and the latest password reset was done by \"CALL_CENTER\", decline it as an account takeover, freeze the account, and don't check any further rules.",
 {"all": [L("f.mins_since_reset", "lte", 30), L("f.last_reset_method", "eq", "CALL_CENTER")]}, ("DECLINE", "ACCOUNT_TAKEOVER", True, True)),
("Hold it for the analysts as an account takeover when either the customer changed their device 20 minutes ago or less or the customer's risk score is 80 or more. Keep checking the rest.",
 {"any": [L("f.mins_since_device_change", "lte", 20), L("x.unknown", "gte", 80)]}, ("HOLD", "ACCOUNT_TAKEOVER", False, False)),
("If the amount is at least 5000 Taka and the amount is 300 percent or more of the customer's average monthly outgoing amount, hold it as a social engineering scam and keep checking the rest.",
 {"all": [L("event.amount", "gte", 5000), L("txn.amount_pct_of_monthly_avg", "gte", 300)]}, ("HOLD", "SOCIAL_ENGINEERING_SCAM", False, False)),
("If the payee has been confirmed as a fraudster by the analysts, decline it as mule activity, freeze the account, and don't check any further rules.",
 L("counterparty.confirmed_fraud", "eq", True), ("DECLINE", "MULE_ACTIVITY", True, True)),
("If the memo is missing or null and the hour is 2 or less, approve it with no fraud reason and keep checking the rest.",
 {"all": [L("event.memo", "is_missing", None), L("txn.hour", "lte", 2)]}, ("APPROVE", "NONE", False, False)),
("If both the customer is aged 60 or more and the payee's bank is none of these: \"Byte City Bank\", then hold it for the analysts as a social engineering scam, and keep checking the rest.",
 {"all": [L("event.customer.age_band", "eq", "60+"), L("event.counterparty.bank", "not_in", ["Byte City Bank"])]}, ("HOLD", "SOCIAL_ENGINEERING_SCAM", False, False)),
("If the amount equals the string \"7000\", decline it as card testing and keep checking the rest.",
 L("event.amount", "eq", "7000"), ("DECLINE", "CARD_TESTING", False, False)),
("Decline it as card testing when all of these are true: the card was used for 1 or more card payments of 100 Taka or less in the 10 minutes before this one, the payment is made online, and the merchant's country is not equal to \"BD\". Don't check any further rules.",
 {"all": [L("f.small_card_10m", "gte", 1), L("event.entry_mode", "eq", "ONLINE"), L("event.merchant.country", "neq", "BD")]}, ("DECLINE", "CARD_TESTING", False, True)),
("If the customer added this payee as a beneficiary 10 minutes ago or less, and the available balance is 50000 Taka or more, hold it for the analysts as an account takeover, and keep checking the rest.",
 {"all": [L("counterparty.mins_since_beneficiary_add", "lte", 10), L("account.balance", "gte", 50000)]}, ("HOLD", "ACCOUNT_TAKEOVER", False, False)),
("If any one of these is true: the largest card payment on the same card in the 120 minutes before this one, including this one, is 20000 Taka or more; the account has made 3 or more bill payments in the 20 minutes before this one; or the customer's segment is one of STUDENT or GENERAL, then hold it as card testing and keep checking the rest.",
 {"any": [L("f.card_max_120m", "gte", 20000), L("f.bills_20m", "gte", 3), L("event.customer.segment", "in", ["STUDENT", "GENERAL"])]}, ("HOLD", "CARD_TESTING", False, False)),
("If the account's latest earlier transfer or MFS cash-out memo contains any of these, ignoring case: \"urgent\", decline it as a social engineering scam and keep checking the rest.",
 L("f.last_out_memo", "contains_any", ["urgent"]), ("DECLINE", "SOCIAL_ENGINEERING_SCAM", False, False)),
("If the account has had its account open for less than 30 days and it's a transfer to a payee they have paid before, approve it with no fraud reason, and keep checking the rest.",
 {"all": [L("event.customer.account_age_days", "lt", 30), L("counterparty.is_new", "eq", False)]}, ("APPROVE", "NONE", False, False)),
]
ok = 0
for text, when, (d, r, fz, stop) in CASES:
    try:
        got = parse_rule(text)
    except Exception as e:
        print("ERR ", text[:90], "->", e); continue
    exp = {"when": when, "then": {"decision": d, "reason": r, "freeze": fz}, "stop": stop}
    if got == exp:
        ok += 1
    else:
        print("DIFF", text[:90]); print("   got", json.dumps(got)); print("   exp", json.dumps(exp))
print(f"{ok}/{len(CASES)}")
