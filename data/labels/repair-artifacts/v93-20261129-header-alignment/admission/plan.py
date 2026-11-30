"""Near-gold records that disagree with the reviewed original_header label: classify for supersede."""
import pathlib
import json, sys, collections
import re
def norm(v):
    if v is None: return None
    if isinstance(v, list): return tuple(sorted(n for n in (norm(x) for x in v) if n))
    s = re.sub(r"[\s.,\"']+", " ", str(v)).strip().casefold()
    return s or None
def empty(v): return v in (None, "", [], ()) or v == "[]"
def same(a, b): return (empty(a) and empty(b)) or norm(a) == norm(b)
W = str(pathlib.Path(__file__).resolve().parents[5]) + "/"  # the repository checkout
J = lambda p: [json.loads(l) for l in open(W + p) if l.strip()]
hdr = {(r["doc_id"], r["field"]): r for r in J("data/labels/review/interim_reviews.jsonl") if r.get("basis") == "original_header"}
cat = {(r["doc_id"], r["field"]): r for r in J("data/labels/gold/correspondence.jsonl")}
dec = {(r["doc_id"], r["field"]) for r in J("data/labels/review/decisions.jsonl")}
sup = {(r["doc_id"], r["field"]) for r in J("data/labels/review/decisions_supersede.jsonl")}
human = {(r["doc_id"], r["field"]): r for r in J("data/labels/review/human_reviews.jsonl") if r.get("catalog") == "correspondence"}
st = collections.Counter(); rows = []
for k, h in hdr.items():
    rec = cat.get(k)
    if rec is None:
        st["no_catalog_record"] += 1; continue
    if rec.get("status") != "near_gold":
        st["catalog_not_near_gold:" + str(rec.get("status"))] += 1
    if same(rec.get("value"), h["value"]):
        st["agrees"] += 1; continue
    kind = "human" if k in human else "in_supersede" if k in sup else "decisions" if k in dec else "other_review" if rec.get("review") else "unreviewed"
    st["differs:" + kind] += 1
    rows.append({"key": k, "kind": kind, "status": rec.get("status"), "ng": rec.get("value"), "hdr": h["value"],
                 "human": human.get(k, {}).get("value")})
print(dict(st))
for r in [r for r in rows if r["kind"] in ("human", "in_supersede")][:20]: print(json.dumps(r, ensure_ascii=False)[:300])
json.dump(rows, open("differs.json", "w"), ensure_ascii=False)
