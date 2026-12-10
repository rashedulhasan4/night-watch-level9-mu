import json, sys
sys.path.insert(0, '/home/user/nightwatch')
from app.parser import parse_rule
L = lambda f, o, v: {"fact": f, "op": o, "value": v}
CASES = [
("Keep checking the rest after you hold it for the analysts as mule activity, which you do if the payee account received transfers from 5 or more different accounts in the 30 minutes before this one, including this one.",
 L("f.cp_senders_30m","gte",5), ("HOLD","MULE_ACTIVITY",False,False)),
("Here's the rule: when the customer is a student and either the merchant's category is \"CRYPTO\" or the payment is made online, decline it as card testing. Don't check any further rules.",
 {"all":[L("event.customer.segment","eq","STUDENT"),{"any":[L("event.merchant.category","eq","CRYPTO"),L("event.entry_mode","eq","ONLINE")]}]}, ("DECLINE","CARD_TESTING",False,True)),
("If it is not the case that both the customer's home city is \"Dhaka\" and the transfer is sent by NPSB, approve it with no fraud reason and keep checking the rest.",
 {"not":{"all":[L("event.customer.home_geo","eq","Dhaka"),L("event.rail","eq","NPSB")]}}, ("APPROVE","NONE",False,False)),
("Decline it as a dormant reactivation, freeze the account, and don't check any further rules if all of these are true: the customer was last active 180 or more days before tonight, the account is at least 1000 days old, and the amount is 90 percent or more of the customer's average monthly outgoing amount.",
 {"all":[L("event.customer.last_active_days","gte",180),L("event.customer.account_age_days","gte",1000),L("txn.amount_pct_of_monthly_avg","gte",90)]}, ("DECLINE","DORMANT_REACTIVATION",True,True)),
("If the customer's latest earlier device change was 15 minutes ago or less and the device used for this transfer is \"D-new\", hold it as an account takeover and keep checking the rest.",
 {"all":[L("f.mins_since_device_change","lte",15),L("event.device_id","eq","D-new")]}, ("HOLD","ACCOUNT_TAKEOVER",False,False)),
("If the memo contains any of these, ignoring case: \"টাকা পাঠান\", \"jaldi\", \"OTP\", hold it for the analysts as a social engineering scam and keep checking the rest.",
 L("event.memo","contains_any",["টাকা পাঠান","jaldi","OTP"]), ("HOLD","SOCIAL_ENGINEERING_SCAM",False,False)),
("If the amount is -5 or more, approve it with no fraud reason, and keep checking the rest.",
 L("event.amount","gte",-5), ("APPROVE","NONE",False,False)),
("If the transfer is happening at an hour of 1 or more and it is less than 5, hold it for the analysts with no fraud reason and keep checking the rest.",
 {"all":[L("txn.hour","gte",1),L("txn.hour","lt",5)]}, ("HOLD","NONE",False,False)),
("If any one of these is true: the payee's bank is one of \"Bank A\", \"Bank B\"; the payee's name is \"Mr X\"; or the merchant's country is none of these: \"BD\", \"IN\", then decline it as mule activity and keep checking the rest.",
 {"any":[L("event.counterparty.bank","in",["Bank A","Bank B"]),L("event.counterparty.name","eq","Mr X"),L("event.merchant.country","not_in",["BD","IN"])]}, ("DECLINE","MULE_ACTIVITY",False,False)),
("If the customer's password was reset in the past and the latest reset method was \"CALL_CENTER\", hold it as an account takeover and keep checking the rest.",
 None, None),
("Hold it for the analysts as mule activity if the account sent 3 or more MFS cash-outs in the 10 minutes before this one, or the customer made 5 or more MFS cash-outs in the 60 minutes before this one, and keep checking the rest.",
 {"any":[L("f.cashouts_10m","gte",3),L("f.cash_count_60m","gte",5)]}, ("HOLD","MULE_ACTIVITY",False,False)),
("If the total amount of transfers and logins from this customer in the 60 minutes before this event is more than 70000 Taka, decline it as an account takeover and keep checking the rest.",
 L("f.cust_amt_60m","gt",70000), ("DECLINE","ACCOUNT_TAKEOVER",False,False)),
("If whether the payee is new equals the number 1, decline it as mule activity and keep checking the rest.",
 L("counterparty.is_new","eq",1), ("DECLINE","MULE_ACTIVITY",False,False)),
("If the account balance before this payment is less than 2000 Taka, hold it with no fraud reason and keep checking the rest.",
 L("account.balance","lt",2000), ("HOLD","NONE",False,False)),
("If the card made 2 or more card payments in the 15 minutes before this one and 4 or more card payments in the 10 minutes before this one, decline it as card testing and keep checking the rest.",
 {"all":[L("f.card_txn_15m","gte",2),L("f.card_count_10m","gte",4)]}, ("DECLINE","CARD_TESTING",False,False)),
("If the customer failed to log in 3 or more times in the 15 minutes before this event, decline it as an account takeover and keep checking the rest.",
 L("x.unknown","gte",3), ("DECLINE","ACCOUNT_TAKEOVER",False,False)),
]
ok = 0; n = 0
for text, when, exp_then in CASES:
    try:
        got = parse_rule(text)
    except Exception as e:
        got = None; err = e
    if when is None:
        print("info", text[:70], "->", json.dumps(got) if got else f"ParseError {err}"); continue
    n += 1
    if got is None:
        print("ERR ", text[:100], "->", err); continue
    d, r, fz, stop = exp_then
    exp = {"when": when, "then": {"decision": d, "reason": r, "freeze": fz}, "stop": stop}
    if got == exp: ok += 1
    else:
        print("DIFF", text[:100]); print("   got", json.dumps(got["when"]), got["then"], got["stop"]); print("   exp", json.dumps(exp["when"]), exp["then"], exp["stop"])
print(f"{ok}/{n}")
