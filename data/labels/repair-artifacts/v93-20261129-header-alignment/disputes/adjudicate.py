"""Compare pass A (header rule) with pass B (independent header read); write disputes and agreed lines.

usage: python -I adjudicate.py [--reviews review.jsonl]
Prints a digest; writes disputes.jsonl, agreed.json and (with --reviews) final.json.
"""
import pathlib
import json, re, sys, collections, glob
sys.path.insert(0, ".")
from rule import derive, hdr

W = str(pathlib.Path(__file__).resolve().parents[5]) + "/"  # the repository checkout
F = ("sender", "recipient", "additional_recipients", "communication_date")
cells = json.load(open("cells.json"))
docsets = json.load(open("docsets.json"))
passb = {}
for p in sorted(glob.glob("passb/*.jsonl")):
    for line in open(p):
        if line.strip():
            r = json.loads(line)
            passb[r["doc_id"]] = r


def norm(v):
    if v is None:
        return None
    if isinstance(v, list):
        return tuple(sorted(n for n in (norm(x) for x in v) if n))
    s = re.sub(r"[\s.,\"']+", " ", str(v)).strip().casefold()
    return s or None


def empty(v):
    return v in (None, "", [], ()) or v == "[]"


def same(a, b):
    if empty(a) and empty(b):
        return True
    return norm(a) == norm(b)


# controls: pass B vs the reviewed original_header labels
reviewed = collections.defaultdict(dict)
for r in map(json.loads, open(W + "data/labels/review/interim_reviews.jsonl")):
    if r.get("basis") == "original_header":
        reviewed[r["doc_id"]][r["field"]] = r["value"]
ctrl = collections.Counter(); ctrl_ex = []
for d in docsets["control_docs"]:
    b = passb.get(d)
    for f, v in reviewed[d].items():
        if b is None:
            ctrl["missing"] += 1; continue
        ok = same(b.get(f), v)
        ctrl[(f, ok)] += 1
        if not ok and len(ctrl_ex) < 12:
            ctrl_ex.append((d, f, v, b.get(f)))

state = collections.Counter(); disputes = []; agreed = []
for c in cells:
    d, f = c["doc_id"], c["field"]
    a = derive(hdr[d])[f]
    b = passb.get(d)
    if b is None:
        state["no_pass_b"] += 1; continue
    bv = b.get(f)
    unsure = f in (b.get("unsure") or [])
    if a is not None and not unsure and same(a, bv):
        value = [] if (f == "additional_recipients" and empty(bv)) else (None if empty(bv) else bv)
        if same(value, c["truth"]):
            state["agreed_truth_already_right"] += 1
        else:
            state["agreed_change"] += 1
            agreed.append({**c, "value": value})
    else:
        state["dispute"] += 1
        disputes.append({**c, "header_lines": hdr[d], "pass_a": a, "pass_b": bv, "pass_b_unsure": unsure,
                         "pass_b_note": b.get("note")})

print("pass B docs", len(passb), "of", len(docsets["queue_docs"]) + len(docsets["control_docs"]))
print("controls (pass B vs reviewed original_header):", dict(ctrl))
for e in ctrl_ex:
    print("   ctrl differs", json.dumps(e)[:230])
print("cells", dict(state))
print("agreed changes by field/state", collections.Counter((x["field"], x["state"]) for x in agreed))
print("disputes by field", collections.Counter(x["field"] for x in disputes))
with open("disputes.jsonl", "w") as fh:
    for x in disputes:
        fh.write(json.dumps(x) + "\n")
json.dump(agreed, open("agreed.json", "w"))
