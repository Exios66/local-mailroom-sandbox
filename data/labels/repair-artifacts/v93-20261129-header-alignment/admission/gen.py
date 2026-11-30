"""Write near-gold review lines that adopt the reviewed original_header value (dry: files in this dir)."""
import pathlib
import json, collections, os, re
from mailroom_sandbox import gold_labels as gl
CAP = {"additional_recipients": gl.MAX_LIST_QUOTE_CHARS}


def ok(field, v, quotes):
    cap = CAP.get(field, gl.MAX_QUOTE_CHARS)
    return all(len(re.sub(r"\s+", " ", q).strip()) <= cap for q in quotes) and gl.evidence_support("correspondence", field, v, quotes)[0]


def fit(field, v, heads):
    """The header lines, or verbatim pieces of them, that pass the gate's length and support rules."""
    if ok(field, v, heads):
        return heads
    cap = CAP.get(field, gl.MAX_QUOTE_CHARS)
    if field != "additional_recipients":  # one name: the shortest prefix of one header line that supports it
        for h in heads:
            for k in sorted({m.end() for m in re.finditer(r"[,>;]|$|(?<=[A-Za-z]) |(?<=[a-z])(?=[A-Z])", h)} | {len(h)}):
                if k <= cap and ok(field, v, [h[:k]]):
                    return [h[:k]]
        return None
    pieces = []  # a list: each line cut into verbatim pieces at ", " under the cap
    for h in heads:
        cur = ""
        for part in re.split(r"(?<=,) ", h):
            if cur and len(cur) + 1 + len(part) > cap:
                pieces.append(cur); cur = part
            else:
                cur = f"{cur} {part}" if cur else part
        if cur:
            pieces.append(cur)
    pieces = [p.rstrip(",") for p in pieces if p.strip().rstrip(",").split(":", 1)[-1].strip()]
    return pieces if ok(field, v, pieces) else None
W = str(pathlib.Path(__file__).resolve().parents[5]) + "/"  # the repository checkout
J = lambda p: [json.loads(l) for l in open(W + p) if l.strip()]
hdr = {(r["doc_id"], r["field"]): r for r in J("data/labels/review/interim_reviews.jsonl") if r.get("basis") == "original_header"}
cat = {(r["doc_id"], r["field"]): r for r in J("data/labels/gold/correspondence.jsonl")}
rows = json.load(open("differs.json"))
consensus = {(r["doc_id"], r["field"]) for r in J("data/labels/review/consensus_votes.jsonl")}
os.makedirs("dec", exist_ok=True)
out = {"dec/decisions_supersede.jsonl": [], "header_alignment_near_gold.jsonl": []}
held = []
for r in rows:
    k = tuple(r["key"]); h = hdr[k]; rec = cat[k]
    if r["kind"] == "in_supersede":
        held.append({"doc_id": k[0], "field": k[1], "kind": "held", "near_gold": rec.get("value"), "header": h["value"],
                     "why": "the near-gold value rests on a superseding consensus review (decisions_supersede.jsonl); "
                            "a second supersede of that line is left to the owner"})
        continue
    if k in consensus:
        held.append({"doc_id": k[0], "field": k[1], "kind": "held", "near_gold": rec.get("value"), "header": h["value"],
                     "why": "the near-gold value is the 2026-11-18 consensus vote's (consensus_votes.jsonl); as in the "
                            "earlier header round, the catalog keeps the vote and the interim overlay carries the header value"})
        continue
    if len(h["value"] or []) > 200:
        held.append({"doc_id": k[0], "field": k[1], "kind": "held", "near_gold": rec.get("value"), "header": f"{len(h['value'])} names",
                     "why": "a mailing list of more than 200 names: in both overlays its evidence would pass the 131,072-character "
                            "CSV field limit of the release provenance file; the interim overlay alone carries it"})
        continue
    v = h["value"]
    if k[1] == "additional_recipients" and not v:
        v = []
    heads = [e["header"] for e in h["evidence"]]
    if v in (None, []):
        entry = {"value": v, "absent": "the restored email header names no " + k[1].replace("_", " ") + ": " + "; ".join(heads)}
    else:
        quotes = fit(k[1], v, heads)
        if quotes is None:
            held.append({"doc_id": k[0], "field": k[1], "kind": "held", "near_gold": rec.get("value"), "header": v,
                         "why": "no verbatim piece of the header lines passes the near-gold gate for this value"})
            continue
        entry = {"value": v, "evidence": quotes}
    line = {"doc_id": k[0], "field": k[1], "verdict": "correct", "entry": entry, "reviewer": h["reviewer"],
            "note": ("corrected: the restored email header (Hub branch correspondence-headers-v9.3, revision cb1e8c98) "
                     f"decides the top message's {k[1]}; the earlier label was read from text without that header. "
                     "Same value as the reviewed original_header interim label.")}
    if rec.get("review"):
        line["supersedes"] = {"verdict": rec["review"]["verdict"], "value": rec.get("value")}
    out["dec/decisions_supersede.jsonl" if r["kind"] == "decisions" else "header_alignment_near_gold.jsonl"].append(line)
for p, ls in out.items():
    with open(p, "w", encoding="utf-8") as fh:
        for x in sorted(ls, key=lambda x: (x["doc_id"], x["field"])):
            fh.write(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n")
    print(p, len(ls), collections.Counter(("supersedes" in x, x["field"]) for x in ls))
json.dump(held, open("held.json", "w"), indent=1, ensure_ascii=False)
print("held", len(held))
