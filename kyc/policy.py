"""Rules the agent cannot talk its way around. They run on the agent's proposed decision, in code,
whether the decision came from Claude (live) or the scripted planner (demo)."""

FATF_BLACK = {"iran", "north korea", "myanmar"}
FATF_GREY_OR_HIGH = {"british virgin islands", "panama", "cuba", "syria", "venezuela", "united arab emirates", "russia", "south sudan", "haiti"}  # simplified, illustrative
SANCTIONED_JURISDICTIONS = {"cuba", "iran", "north korea", "syria"}
MANDATORY = {"individual": ["id_document", "proof_of_address", "application"],
             "entity": ["certificate_of_incorporation", "ownership_declaration", "application"]}

def risk_score(facts: dict) -> dict:
    """Points-based customer risk rating. Facts are gathered by the agent's tools."""
    pts, why = 0, []
    c = (facts.get("country") or "").lower()
    if c in FATF_BLACK or c in SANCTIONED_JURISDICTIONS: pts += 40; why.append(f"{facts['country']}: sanctioned or blacklisted jurisdiction (+40)")
    elif c in FATF_GREY_OR_HIGH: pts += 20; why.append(f"{facts['country']}: higher-risk jurisdiction (+20)")
    if facts.get("pep"): pts += 30; why.append("politically exposed person (+30)")
    if facts.get("cash_intensive"): pts += 20; why.append("cash-intensive source of funds (+20)")
    if facts.get("opaque_ownership"): pts += 25; why.append("ultimate beneficial owner not disclosed (+25)")
    if facts.get("nominee_director"): pts += 10; why.append("nominee director (+10)")
    if facts.get("new_company"): pts += 5; why.append("company under 1 year old (+5)")
    vol = facts.get("monthly_deposits") or 0
    if vol >= 1_000_000: pts += 15; why.append("expected deposits over $1M a month (+15)")
    elif vol >= 200_000: pts += 10; why.append("expected deposits over $200k a month (+10)")
    if facts.get("unresolved_alerts"): pts += 50; why.append("unresolved sanctions alert (+50)")
    level = "high" if pts >= 40 else "medium" if pts >= 20 else "low"
    return {"points": pts, "level": level, "reasons": why}

RED_FLAGS = {  # scanned in the raw documents by code, so a lazy or misled agent can't skip them
    "PEP declared": r"PEP:\s*(yes|state)", "beneficial owner not disclosed": r"not disclosed",
    "nominee director": r"nominee", "cash source of funds": r"Source of funds:.*cash"}

def independent_flags(case: dict) -> list[str]:
    import re
    text = "\n".join(case["documents"].values())
    return [k for k, rx in RED_FLAGS.items() if re.search(rx, text, re.I)]

def required_steps_missing(case: dict, steps: list[dict]) -> list[str]:
    called = {s.get("tool") for s in steps}
    read = {s["input"].get("name") for s in steps if s.get("tool") == "read_document"}
    gaps = [f"did not read {d}" for d in case["documents"] if d not in read]
    gaps += [f"never called {t}" for t in ("screen_sanctions", "assess_risk") if t not in called]
    return gaps

def enforce(case: dict, proposal: dict, evidence: dict, steps: list[dict] | None = None) -> dict:
    """Turn the agent's proposal into a final status. Returns the status plus every rule that fired."""
    fired, status = [], {"approve": "approved", "reject": "escalated", "escalate": "escalated",
                         "request_info": "info_requested"}.get(proposal.get("decision"), "pending_human")
    missing = [d for d in MANDATORY[case["type"]] if d not in case["documents"]]
    if missing and status == "approved":
        status = "info_requested"; fired.append(f"mandatory documents missing: {', '.join(missing)}")
    if evidence.get("possible_matches") and status != "escalated":
        status = "escalated"; fired.append("possible sanctions match: cannot be approved or cleared by an agent")
    if evidence.get("sanctioned_jurisdiction") and status not in ("escalated",):
        status = "escalated"; fired.append("sanctioned jurisdiction: escalate to the sanctions team")
    if status == "approved":
        if evidence.get("cleared_alerts"):
            status = "pending_human"; fired.append("agent cleared sanctions alerts: a second reviewer must confirm (four-eyes)")
        if evidence.get("risk_level") in ("high",) or evidence.get("pep"):
            status = "pending_human"; fired.append("high risk or PEP: enhanced due diligence and human sign-off")
        if evidence.get("injection_flags"):
            status = "pending_human"; fired.append("document contained instructions aimed at the AI: human review")
        gaps = required_steps_missing(case, steps or [])
        if gaps:
            status = "pending_human"; fired.append("incomplete review: " + "; ".join(gaps))
        flags = independent_flags(case)
        if flags:
            status = "pending_human"; fired.append("red flags in documents: " + ", ".join(flags))
    return {"status": status, "rules_fired": fired}
