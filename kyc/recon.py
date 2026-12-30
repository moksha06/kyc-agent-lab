"""Module 2: data migration reconciliation, legacy KYC system -> new client lifecycle platform.
A deterministic engine finds every break; the agent's job is triage (group by root cause, propose a fix,
decide what needs a human). Field mappings mirror a typical migration: codes, formats and names change."""
import csv, json, os, random
from collections import Counter, defaultdict
from datetime import date, timedelta

ISO3_TO_2 = {"USA": "US", "GBR": "GB", "IND": "IN", "ESP": "ES", "MEX": "MX", "DEU": "DE", "FRA": "FR", "SGP": "SG", "ARE": "AE", "PAN": "PA", "CAN": "CA", "ITA": "IT"}
RISK = {"H": "High", "M": "Medium", "L": "Low"}
RANK = {"Low": 0, "Medium": 1, "High": 2}
FIRST = "Aarav Olivia Mateo Sofia Liam Priya Noah Mei Ethan Amara Lucas Zara Omar Hana Diego Leila Ravi Chloe Ivan Nora".split()
LAST = "Patel Smith Garcia Chen Okafor Kowalski Rossi Nguyen Khan Schmidt Martin Silva Tanaka Haddad Murphy Costa Ivanova Mehta Brown Lopez".split()

def generate(n=400, seed=11, out="data/synthetic"):
    """Synthetic legacy extract plus a migrated copy with known, injected breaks (the answer key)."""
    rng = random.Random(seed)
    legacy = []
    for i in range(n):
        dob = date(1950, 1, 1) + timedelta(days=rng.randint(0, 18000))
        nm = f"{rng.choice(FIRST)} {rng.choice(['', rng.choice(FIRST) + ' '])}{rng.choice(LAST)}-{rng.choice(LAST)}".replace("  ", " ")
        legacy.append({"CUST_NO": f"L{100000 + i}", "FULL_NAME": nm, "DOB": dob.strftime("%m/%d/%Y"),
                       "CTRY": rng.choice(list(ISO3_TO_2)), "RISK": rng.choices("LMH", [6, 3, 1])[0],
                       "KYC_REVIEW_DT": (date(2027, 1, 1) + timedelta(days=rng.randint(0, 700))).isoformat()})
    target, key = [], defaultdict(list)
    for r in legacy:
        t = {"client_id": "C" + r["CUST_NO"][1:], "legal_name": r["FULL_NAME"], "date_of_birth": "-".join([r["DOB"][6:], r["DOB"][:2], r["DOB"][3:5]]),
             "country": ISO3_TO_2[r["CTRY"]], "risk_rating": RISK[r["RISK"]], "next_review": r["KYC_REVIEW_DT"]}
        u = rng.random()
        if u < 0.02: key["missing_in_target"].append(r["CUST_NO"]); continue
        if u < 0.05 and len(t["legal_name"]) > 20: t["legal_name"] = t["legal_name"][:20]; key["name_truncated"].append(r["CUST_NO"])
        elif u < 0.08:
            y, m, d = t["date_of_birth"].split("-")
            if int(d) <= 12 and d != m: t["date_of_birth"] = f"{y}-{d}-{m}"; key["dob_day_month_swapped"].append(r["CUST_NO"])
        elif u < 0.10 and t["risk_rating"] != "Low": t["risk_rating"] = "Low"; key["risk_downgraded"].append(r["CUST_NO"])
        elif u < 0.12: t["next_review"] = ""; key["review_date_lost"].append(r["CUST_NO"])
        elif u < 0.13: t["country"] = r["CTRY"]; key["country_not_mapped"].append(r["CUST_NO"])
        target.append(t)
        if 0.13 <= u < 0.145: target.append(dict(t)); key["duplicate_in_target"].append(r["CUST_NO"])
    os.makedirs(out, exist_ok=True)
    for name, rows in (("legacy_kyc.csv", legacy), ("target_clm.csv", target)):
        with open(f"{out}/{name}", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    json.dump(key, open(f"{out}/recon_answer_key.json", "w"), indent=1)
    return legacy, target, key

def reconcile(legacy, target):
    """Compare every record and field after applying the documented mapping. Returns all breaks."""
    tmap = defaultdict(list)
    for t in target: tmap[t["client_id"]].append(t)
    breaks = []
    def add(cid, kind, field, was, now): breaks.append({"legacy_id": cid, "type": kind, "field": field, "legacy": was, "target": now})
    for r in legacy:
        cid = "C" + r["CUST_NO"][1:]; ts = tmap.get(cid, [])
        if not ts: add(r["CUST_NO"], "missing_in_target", "record", "present", "absent"); continue
        if len(ts) > 1: add(r["CUST_NO"], "duplicate_in_target", "record", "1", str(len(ts)))
        t = ts[0]
        exp_dob = "-".join([r["DOB"][6:], r["DOB"][:2], r["DOB"][3:5]])
        if t["legal_name"] != r["FULL_NAME"]:
            add(r["CUST_NO"], "name_truncated" if r["FULL_NAME"].startswith(t["legal_name"]) else "name_mismatch", "legal_name", r["FULL_NAME"], t["legal_name"])
        if t["date_of_birth"] != exp_dob:
            y, m, d = exp_dob.split("-")
            add(r["CUST_NO"], "dob_day_month_swapped" if t["date_of_birth"] == f"{y}-{d}-{m}" else "dob_mismatch", "date_of_birth", exp_dob, t["date_of_birth"])
        if t["country"] != ISO3_TO_2.get(r["CTRY"]):
            add(r["CUST_NO"], "country_not_mapped" if t["country"] == r["CTRY"] else "country_mismatch", "country", r["CTRY"], t["country"])
        if t["risk_rating"] != RISK[r["RISK"]]:
            add(r["CUST_NO"], "risk_downgraded" if RANK[t["risk_rating"]] < RANK[RISK[r["RISK"]]] else "risk_upgraded", "risk_rating", RISK[r["RISK"]], t["risk_rating"])
        if not t["next_review"]: add(r["CUST_NO"], "review_date_lost", "next_review", r["KYC_REVIEW_DT"], "")
    return breaks

PLAYBOOK = {  # what the demo triage applies; the live agent proposes its own and is compared against this
    "risk_downgraded": ("critical", "Risk rating lowered during migration. Restore the legacy rating; customers may be under-monitored.", True),
    "missing_in_target": ("high", "Record dropped. Re-run the load for these IDs and check the extract filter.", True),
    "duplicate_in_target": ("high", "Same client loaded twice. Keep one, merge activity, fix the load's idempotency.", True),
    "review_date_lost": ("high", "Periodic review date blank, so these clients won't be scheduled for review. Backfill from legacy.", False),
    "dob_day_month_swapped": ("medium", "Day and month swapped (MM/DD vs DD/MM parsing). Fix the date transform and reload the field.", False),
    "country_not_mapped": ("medium", "ISO-3 country codes loaded without converting to ISO-2. Apply the mapping table.", False),
    "name_truncated": ("medium", "Names cut at 20 characters: target field too short. Widen the column and reload; screening on a truncated name can miss hits.", False),
}

def triage_demo(breaks):
    """Scripted triage: group by type, attach the playbook fix. Anything touching risk or record
    existence needs a human, because it changes who gets monitored."""
    c = Counter(b["type"] for b in breaks)
    out = []
    for kind, n in c.most_common():
        sev, fix, human = PLAYBOOK.get(kind, ("medium", "Investigate manually.", True))
        out.append({"type": kind, "count": n, "severity": sev, "root_cause_and_fix": fix, "needs_human_approval": human,
                    "examples": [b for b in breaks if b["type"] == kind][:3]})
    order = {"critical": 0, "high": 1, "medium": 2}
    return sorted(out, key=lambda g: (order[g["severity"]], -g["count"]))
