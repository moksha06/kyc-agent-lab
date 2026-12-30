"""Sanctions screening against the public OFAC SDN list (names + aliases).

Matching: normalize (accents, punctuation, honorifics, company suffixes), then compare token sets with
Jaro-Winkler, best alignment of tokens regardless of order. Candidates are pre-filtered by shared
token prefixes so a screen takes milliseconds, not a full scan of 18,000+ names."""
import csv, re, unicodedata
from collections import defaultdict
from functools import lru_cache

DROP = {"mr", "mrs", "ms", "dr", "al", "el", "bin", "ibn", "abu", "de", "del", "la", "van", "von",
        "ltd", "llc", "inc", "co", "corp", "company", "limited", "sa", "gmbh", "jsc", "ooo", "the", "of", "and"}

def norm(name: str) -> list[str]:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s.replace("-", " "))
    return [t for t in s.split() if t not in DROP and len(t) > 1]

def jaro_winkler(a: str, b: str) -> float:
    if a == b: return 1.0
    la, lb = len(a), len(b)
    if not la or not lb: return 0.0
    w = max(la, lb) // 2 - 1
    ma, mb = [False] * la, [False] * lb
    m = 0
    for i, c in enumerate(a):
        for j in range(max(0, i - w), min(lb, i + w + 1)):
            if not mb[j] and b[j] == c:
                ma[i] = mb[j] = True; m += 1; break
    if not m: return 0.0
    t, k = 0, 0
    for i in range(la):
        if ma[i]:
            while not mb[k]: k += 1
            t += a[i] != b[k]; k += 1
    j = (m / la + m / lb + (m - t / 2) / m) / 3
    p = 0
    for x, y in zip(a[:4], b[:4]):
        if x != y: break
        p += 1
    return j + p * 0.1 * (1 - j)

def _cover(a: list[str], b: list[str], reuse=False) -> float:
    """How well tokens of a are explained by tokens of b, order-free. Without reuse each b token
    explains one a token; with reuse, extra tokens (a middle name) get partial credit, not zero."""
    used, tot = set(), 0.0
    for t in a:
        best, bi = 0.0, None
        for i, u in enumerate(b):
            if i in used and not reuse: continue
            s = jaro_winkler(t, u)
            if s > best: best, bi = s, i
        if bi is not None: used.add(bi)
        tot += best
    return tot / len(a)

def name_score(q: list[str], c: list[str]) -> float:
    """Every query token should be explained (weight 0.65); extra candidate tokens such as a middle
    name cost a little (0.35). One-word names can no longer match two-word queries on one token."""
    if not q or not c: return 0.0
    return 0.65 * _cover(q, c) + 0.35 * _cover(c, q, reuse=True)

def phonetic(t: str) -> str:
    """Crude sound-alike key so Viktor/Victor and Bout/But land in the same bucket."""
    t = t.replace("ph", "f").replace("ck", "k").replace("q", "k").replace("x", "ks").replace("w", "v")
    t = t.translate(str.maketrans("cz", "ks"))
    t = t[0] + re.sub(r"[aeiouyh]", "", t[1:])
    return re.sub(r"(.)\1+", r"\1", t)[:3]

class SDNList:
    def __init__(self, sdn_path="data/raw/sdn.csv", alt_path="data/raw/alt.csv"):
        self.entries = {}          # id -> dict
        self.names = []            # (id, tokens, display)
        for r in csv.reader(open(sdn_path, encoding="latin-1")):
            if len(r) < 4: continue
            uid, name, kind, prog = r[0], r[1], r[2].strip(), r[3]
            self.entries[uid] = {"id": uid, "name": name, "type": "individual" if kind == "individual" else "entity",
                                 "program": prog.strip(), "remarks": (r[11] if len(r) > 11 else "").strip()}
            self.names.append((uid, norm(name), name))
        for r in csv.reader(open(alt_path, encoding="latin-1")):
            if len(r) >= 4 and r[0] in self.entries:
                self.names.append((r[0], norm(r[3]), r[3]))
        self.index = defaultdict(set)
        for i, (_, toks, _) in enumerate(self.names):
            for t in toks:
                self.index[t[:3]].add(i); self.index["~" + phonetic(t)].add(i)

    def screen(self, name: str, kind: str | None = None, threshold=0.88, limit=5):
        q = norm(name)
        cand = set()
        for t in q: cand |= self.index.get(t[:3], set()) | self.index.get("~" + phonetic(t), set())
        best = {}
        for i in cand:
            uid, toks, disp = self.names[i]
            e = self.entries[uid]
            if kind and e["type"] != kind: continue
            s = name_score(q, toks)
            if s >= threshold and s > best.get(uid, (0,))[0]:
                best[uid] = (s, disp)
        hits = sorted(best.items(), key=lambda kv: -kv[1][0])[:limit]
        return [{"sdn_id": uid, "matched_name": disp, "score": round(s, 3), **{k: self.entries[uid][k] for k in ("name", "type", "program", "remarks")}}
                for uid, (s, disp) in hits]

@lru_cache(maxsize=1)
def default_list():
    return SDNList()

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

def identifiers(remarks: str) -> dict:
    """Pull dates of birth, birthplace and nationality out of the SDN remarks field."""
    dobs = []
    for d, m, y in re.findall(r"DOB (?:(\d{1,2}) )?(?:([A-Za-z]{3}) )?(\d{4})", remarks):
        dobs.append({"year": int(y), "month": MONTHS.get((m or "").lower()), "day": int(d) if d else None})
    pob = re.search(r"POB ([^;]+)", remarks)
    nat = re.findall(r"nationality ([A-Za-z ]+?)(?:;|$)", remarks)
    return {"dob": dobs, "pob": pob.group(1).strip() if pob else None, "nationality": [n.strip() for n in nat]}

def disambiguate(hit: dict, dob: str | None, country: str | None) -> dict:
    """Compare an alert with the customer's own identifiers. Returns a verdict a reviewer can check:
    'false_positive' needs a hard mismatch (different birth year, or a different nationality and birthplace)."""
    ids = identifiers(hit.get("remarks", ""))
    reasons, mismatch, match = [], 0, 0
    if dob and ids["dob"]:
        y, m, d = (int(x) for x in dob.split("-"))
        same = [x for x in ids["dob"] if x["year"] == y and (x["month"] in (None, m)) and (x["day"] in (None, d))]
        near = [x for x in ids["dob"] if abs(x["year"] - y) <= 1]
        if same: match += 2; reasons.append(f"date of birth matches the listed {dob[:4]}")
        elif not near: mismatch += 2; reasons.append(f"listed birth year {', '.join(str(x['year']) for x in ids['dob'])} vs customer {y}")
        else: reasons.append("birth year within one year of a listed date")
    if country:
        place = " ".join(ids["nationality"] + [ids["pob"] or ""]).lower()
        if place.strip():
            if country.lower() in place: match += 1; reasons.append(f"listed place or nationality includes {country}")
            else: mismatch += 1; reasons.append(f"listed {', '.join(ids['nationality']) or ids['pob']} vs customer {country}")
    if hit.get("type") == "entity" and not ids["dob"]:
        reasons.append("entity listing: no date of birth to compare")
    verdict = "possible_match" if match or not mismatch else ("false_positive" if mismatch >= 2 else "needs_review")
    return {"verdict": verdict, "reasons": reasons, "listed": ids}
