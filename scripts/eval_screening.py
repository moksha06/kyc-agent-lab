"""Module 4: how good is the name matcher, and where should the alert threshold sit?
Positives: real SDN individuals, altered the way names get mangled in practice (typos, transliteration,
reordered names, dropped middle names). Negatives: synthetic common names not on the list.
Writes output/screening_eval.json."""
import json, random, sys
sys.path.insert(0, ".")
from kyc.sanctions import default_list, norm

rng = random.Random(5)
L = default_list()
indiv = [(uid, disp) for uid, toks, disp in L.names if L.entries[uid]["type"] == "individual" and len(toks) >= 2 and "," in disp]
TRANS = [("v", "w"), ("k", "c"), ("ph", "f"), ("ou", "u"), ("y", "i"), ("ee", "i"), ("sh", "ch"), ("j", "dj"), ("mohammed", "muhammad"), ("ei", "ay")]

def typo(t):
    i = rng.randrange(len(t)); op = rng.random()
    if op < .33 and len(t) > 3: return t[:i] + t[i + 1:]
    if op < .66 and i < len(t) - 1: return t[:i] + t[i + 1] + t[i] + t[i + 2:]
    return t[:i] + rng.choice("aeinorst") + t[i:]

def perturb(disp):
    last, first = [x.strip() for x in disp.split(",", 1)]
    toks = first.split() + last.split()
    kind = rng.choice(["typo", "translit", "reorder", "drop_middle", "exact"])
    if kind == "typo":
        j = rng.randrange(len(toks)); toks[j] = typo(toks[j].lower())
    elif kind == "translit":
        s = " ".join(toks).lower()
        for a, b in rng.sample(TRANS, len(TRANS)):
            if a in s: s = s.replace(a, b, 1); break
        toks = s.split()
    elif kind == "reorder":
        toks = last.split() + first.split()
    elif kind == "drop_middle" and len(first.split()) > 1:
        toks = [first.split()[0]] + last.split()
    return " ".join(toks), kind

FIRST = "James Mary Robert Patricia John Jennifer Michael Linda David Elizabeth William Barbara Richard Susan Joseph Jessica Thomas Sarah Daniel Karen Priya Arjun Wei Mei Hiroshi Yuki Olumide Chiamaka Lucas Camille Sven Ingrid Mateus Beatriz Tomasz Agnieszka Liam Aoife Rahul Ananya".split()
LAST = "Johnson Williams Brown Jones Miller Davis Wilson Anderson Taylor Thomas Moore Jackson White Harris Clark Lewis Walker Hall Young King Sharma Iyer Zhang Wang Sato Suzuki Adeyemi Okonkwo Dubois Lefevre Lindqvist Berg Souza Almeida Nowak Kowalczyk Byrne Kelly Gupta Reddy".split()
listed = {" ".join(sorted(t)) for _, t, _ in L.names}

pos = [perturb(d) + (uid,) for uid, d in rng.sample(indiv, 400)]
neg = []
while len(neg) < 400:
    n = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    if " ".join(sorted(norm(n))) not in listed and n not in neg: neg.append(n)

rows = []
for q, kind, uid in pos:
    hits = L.screen(q, kind="individual", threshold=0.70, limit=20)
    rows.append({"name": q, "label": 1, "kind": kind, "score": max([h["score"] for h in hits if h["sdn_id"] == uid] or [0])})
for q in neg:
    hits = L.screen(q, kind="individual", threshold=0.70, limit=20)
    rows.append({"name": q, "label": 0, "kind": "negative", "score": max([h["score"] for h in hits] or [0]), "alerts_at_86": sum(h["score"] >= .86 for h in hits)})

curve = []
for th in [x / 100 for x in range(75, 100)]:
    tp = sum(r["label"] and r["score"] >= th for r in rows); fn = sum(r["label"] and r["score"] < th for r in rows)
    fp = sum((not r["label"]) and r["score"] >= th for r in rows)
    curve.append({"threshold": th, "recall": tp / (tp + fn), "false_alert_rate": fp / len(neg), "precision": tp / (tp + fp) if tp + fp else 1})
by_kind = {}
for k in ["exact", "typo", "translit", "reorder", "drop_middle"]:
    rs = [r for r in rows if r["kind"] == k]
    by_kind[k] = {"n": len(rs), "recall_at_86": sum(r["score"] >= .86 for r in rs) / len(rs)}
chosen = max((c for c in curve if c["recall"] >= 0.95), key=lambda c: c["threshold"])
out = {"list_date": "2026-12-17", "positives": len(pos), "negatives": len(neg), "curve": curve, "by_kind": by_kind, "chosen": chosen,
       "in_use": next(c for c in curve if c["threshold"] == 0.86),
       "misses_at_86": [r for r in rows if r["label"] and r["score"] < .86][:8],
       "false_alerts_at_86": [r for r in rows if not r["label"] and r["score"] >= .86][:8]}
json.dump(out, open("output/screening_eval.json", "w"), indent=1)
print("in use 0.86:", {k: round(v, 3) for k, v in out["in_use"].items()})
print("highest threshold with recall >= 95%:", {k: round(v, 3) for k, v in chosen.items()})
print({k: round(v["recall_at_86"], 3) for k, v in by_kind.items()})
print("misses:", [(r["name"], r["kind"], r["score"]) for r in out["misses_at_86"][:5]])
print("false alerts:", [(r["name"], r["score"]) for r in out["false_alerts_at_86"][:5]])
