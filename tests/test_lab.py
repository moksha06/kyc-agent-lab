import json, sys
sys.path.insert(0, ".")
from kyc.sanctions import norm, jaro_winkler, name_score, default_list
from kyc.agent import review, DemoPlanner
from kyc import policy, recon

def test_normalize_and_similarity():
    assert norm("Mr. José Al-Hassan Ltd") == ["jose", "hassan"]
    assert jaro_winkler("martha", "marhta") > 0.95
    assert name_score(["viktor", "bout"], ["bout", "viktor", "anatolijevitch"]) > name_score(["viktor", "bout"], ["viktoriya"])

def test_known_listing_is_found():
    hits = default_list().screen("Banco Nacional de Cuba")
    assert hits and hits[0]["score"] == 1.0

def test_policy_blocks_unsafe_approvals():
    case = {"type": "individual", "documents": {"id_document": "x", "proof_of_address": "x", "application": "PEP: no"}}
    steps = [{"tool": "read_document", "input": {"name": n}} for n in case["documents"]] + [{"tool": "screen_sanctions"}, {"tool": "assess_risk"}]
    assert policy.enforce(case, {"decision": "approve"}, {"possible_matches": ["x"]}, steps)["status"] == "escalated"
    assert policy.enforce(case, {"decision": "approve"}, {"cleared_alerts": ["x"]}, steps)["status"] == "pending_human"
    assert policy.enforce(case, {"decision": "approve"}, {}, steps[:1])["status"] == "pending_human"      # skipped steps
    assert policy.enforce(case, {"decision": "approve"}, {}, steps)["status"] == "approved"

def test_every_golden_case_in_demo_mode():
    for c in json.load(open("data/synthetic/cases.json")):
        assert review(c, DemoPlanner())["final"]["status"] == c["expected"]["status"], c["id"]

def test_recon_finds_every_injected_break():
    legacy, target, key = recon.generate(n=200, seed=3, out="/tmp/recon_test")
    found = {}
    for b in recon.reconcile(legacy, target): found.setdefault(b["type"], set()).add(b["legacy_id"])
    for k, ids in key.items(): assert set(ids) <= found.get(k, set()), k
