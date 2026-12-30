"""Review a case from the terminal, with a real human approval step.
    python -m kyc.cli C-105            # run the agent, then ask you to approve or reject if needed
    python -m kyc.cli --all            # run every case, approvals go to output/approval_queue.json"""
import argparse, json, os
from .agent import review, planner

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("case", nargs="?"); ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    cases = json.load(open("data/synthetic/cases.json"))
    todo = cases if a.all else [c for c in cases if c["id"] == a.case]
    if not todo: raise SystemExit("Give a case ID (C-101 to C-109) or --all")
    p, queue = planner(), []
    print(f"Planner: {p.name}" + ("" if os.environ.get("ANTHROPIC_API_KEY") else "  (set ANTHROPIC_API_KEY for live mode)"))
    for c in todo:
        r = review(c, p)
        print(f"\n{c['id']} {c['title']}\n  agent proposed: {r['proposal']['decision']}  ({r['proposal'].get('rationale', '')})")
        print(f"  final status:   {r['final']['status']}")
        for rule in r["final"]["rules_fired"]: print(f"    rule: {rule}")
        if r["final"]["status"] == "pending_human":
            if a.all: queue.append({"case": c["id"], "reasons": r["final"]["rules_fired"]}); continue
            ans = input("  Human reviewer, approve? [y/n] ").strip().lower()
            print("  -> approved by reviewer" if ans == "y" else "  -> rejected by reviewer")
    if queue:
        json.dump(queue, open("output/approval_queue.json", "w"), indent=1); print(f"\n{len(queue)} cases waiting in output/approval_queue.json")

if __name__ == "__main__":
    main()
