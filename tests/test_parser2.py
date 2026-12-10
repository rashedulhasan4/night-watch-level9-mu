import json, sys
sys.path.insert(0, '/home/user/nightwatch')
from app.parser import parse_rule
L = lambda f, o, v: {"fact": f, "op": o, "value": v}
CASES = [
("Watch for transfers where the customer's SIM was swapped 30 minutes ago or less and the payee is new to them. When you see that, decline it as an account takeover. Don't check any further rules.",
 {"all": [L("f.mins_since_sim_swap","lte",30), L("counterparty.is_new","eq",True)]}, ("DECLINE","ACCOUNT_TAKEOVER",False,True)),
("Decline it as mule activity if it is not the case that either the payee's name is \"Rahim\" or the rail is INTERNAL, and keep checking the rest.",
 {"not": {"any": [L("event.counterparty.name","eq","Rahim"), L("event.rail","eq","INTERNAL")]}}, ("DECLINE","MULE_ACTIVITY",False,False)),
("If two things are true: the account sent more than 3 outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 60 minutes before this one, and the largest transfer from the account in the 60 minutes before this one was 40000 Taka or more, then hold it for the analysts as mule activity and keep checking the rest.",
 {"all": [L("f.out_cnt_60m","gt",3), L("f.tr_max_60m","gte",40000)]}, ("HOLD","MULE_ACTIVITY",False,False)),
("If the customer failed to log in at least 3 times in the 25 minutes before this event, decline it as an account takeover and freeze the account, and don't check any further rules.",
 L("f.failed_25m","gte",3), ("DECLINE","ACCOUNT_TAKEOVER",True,True)),
("Hold it for the analysts with no fraud reason when the customer logged in from 2 or more different devices in the 60 minutes before this event. Keep checking the rest.",
 L("f.devices_60m","gte",2), ("HOLD","NONE",False,False)),
("If the same device was used by 2 or more different customers for logins or transfers in the 60 minutes before this event, decline it as mule activity, and don't check any further rules.",
 L("f.dev_people_60m","gte",2), ("DECLINE","MULE_ACTIVITY",False,True)),
("If the total amount the customer sent in transfers to payees they had never paid before in the 90 minutes before this one is 60000 Taka or more, hold it as an account takeover, and keep checking the rest.",
 L("f.out_new_sum_90m","gte",60000), ("HOLD","ACCOUNT_TAKEOVER",False,False)),
("If the total of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the account in the 30 minutes before this one, including this one, is at least 80000 Taka, decline it as mule activity, and keep checking the rest.",
 L("f.out_sum_30m_inc","gte",80000), ("DECLINE","MULE_ACTIVITY",False,False)),
("If all of an empty list of conditions are met, which is always true, approve it with no fraud reason and keep checking the rest.",
 {"all": []}, ("APPROVE","NONE",False,False)),
("If the rail is one of an empty list of values, which is never true, decline it as card testing and keep checking the rest.",
 L("event.rail","in",[]), ("DECLINE","CARD_TESTING",False,False)),
("If the customer last logged in successfully 5 minutes ago or less and the transfer was not made in the customer's home city, hold it for the analysts as an account takeover and keep checking the rest.",
 {"all": [L("f.mins_since_login","lte",5), L("txn.geo_is_home","eq",False)]}, ("HOLD","ACCOUNT_TAKEOVER",False,False)),
("If the account's last outgoing payment (a transfer, MFS cash-out, card payment or bill payment) was 2 minutes ago or less, hold it as mule activity and keep checking the rest.",
 L("f.mins_since_out","lte",2), ("HOLD","MULE_ACTIVITY",False,False)),
("If the number of different accounts that sent transfers to the payee account in the 60 minutes before this one, not counting this one, is 4 or more, hold it as mule activity and keep checking the rest.",
 L("f.payers_60m","gte",4), ("HOLD","MULE_ACTIVITY",False,False)),
("If the device made 2 or more transfers or MFS cash-outs of at least 10000 Taka each in the 60 minutes before this one, decline it as mule activity, and keep checking the rest.",
 L("f.dev_big_60m","gte",2), ("DECLINE","MULE_ACTIVITY",False,False)),
("If the customer's segment is EXPAT_FAMILY and the amount is less than 1000, approve it with no fraud reason, and don't check any further rules.",
 {"all": [L("event.customer.segment","eq","EXPAT_FAMILY"), L("event.amount","lt",1000)]}, ("APPROVE","NONE",False,True)),
("Decline it as card testing and keep checking the rest if the card made 5 or more card payments in the 30 minutes before this one and the largest card payment on that card in the 30 minutes before this one is 500 Taka or less.",
 {"all": [L("f.card_30m","gte",5), L("f.card_max_30m","lte",500)]}, ("DECLINE","CARD_TESTING",False,False)),
("If the customer made 3 or more MFS cash-outs in the 60 minutes before this one and the largest MFS cash-out from the account in the 45 minutes before this one is 25000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.",
 {"all": [L("f.cash_count_60m","gte",3), L("f.cash_max_45m","gte",25000)]}, ("HOLD","MULE_ACTIVITY",False,False)),
("If the customer's average monthly outgoing amount is 0 and the bill is for \"ELECTRICITY\", approve it with no fraud reason and keep checking the rest.",
 {"all": [L("event.customer.avg_monthly_out","eq",0), L("event.biller_category","eq","ELECTRICITY")]}, ("APPROVE","NONE",False,False)),
]
ok = 0
for text, when, (d, r, fz, stop) in CASES:
    try:
        got = parse_rule(text)
    except Exception as e:
        print("ERR ", text[:100], "->", e); continue
    exp = {"when": when, "then": {"decision": d, "reason": r, "freeze": fz}, "stop": stop}
    if got == exp: ok += 1
    else:
        print("DIFF", text[:100]); print("   got", json.dumps(got["when"]), got["then"], got["stop"]); print("   exp", json.dumps(exp["when"]))
print(f"{ok}/{len(CASES)}")
