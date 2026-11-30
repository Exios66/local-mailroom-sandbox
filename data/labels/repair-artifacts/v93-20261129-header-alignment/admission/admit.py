"""Turn agreed and reviewed header cells into original_header review lines.

usage: PYTHONPATH=<worktree>/src python admit.py [--write]
Dry run prints a digest; --write appends the lines to data/labels/review/interim_reviews.jsonl.
"""
import pathlib
import os
import glob, json, sys, collections
sys.path.insert(0, ".")
from rule import hdr
from adjudicate import same, empty  # noqa: E402 (re-runs the digest; harmless)

from mailroom_sandbox import interim_labels as il

W = str(pathlib.Path(__file__).resolve().parents[5]) + "/"  # the repository checkout
REV = W + "data/labels/review/interim_reviews.jsonl"
fn = {json.loads(l)["document_id"]: json.loads(l)["filename"]
      for l in open(os.environ["MAILROOM_CORPUS_EDA_DATA"] + "/v9_3_headers_stage/header_restoration.jsonl")}
lineage = {json.loads(l)["document_id"]: json.loads(l)
           for l in open(W + "src/mailroom_sandbox/lineage/correspondence-headers-v9.3.jsonl")}
interim = {r["doc_id"]: r for r in map(json.loads, open(W + "data/labels/interim/correspondence.jsonl"))}
ng = {r["doc_id"]: r for r in map(json.loads, open(W + "data/labels/gold-overlay/correspondence.jsonl"))}
cells = {(c["doc_id"], c["field"]): c for c in json.load(open("cells.json"))}
agreed = json.load(open("agreed.json"))
reviews = {}
for p in sorted(glob.glob("review_*.jsonl")):
    for line in open(p):
        if line.strip():
            r = json.loads(line)
            reviews[(r["doc_id"], r["field"])] = r
disputes = [json.loads(l) for l in open("disputes.jsonl")]
missing = [(d["doc_id"], d["field"]) for d in disputes if (d["doc_id"], d["field"]) not in reviews]


def evidence(doc, field):
    names = il.HEADER_LINES[field]
    return [{"file": fn[doc], "header": h, "source": il.HEADER_SOURCE}
            for name in names for h in hdr[doc] if h.split(":", 1)[0] == name]


def fmt(v):
    return json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else repr(v)


def line(doc, field, value, reviewer, why):
    c = cells[(doc, field)]
    rec = interim.get(doc) or ng.get(doc)
    sha = (interim.get(doc) or {}).get("doc_sha256") or ng[doc]["doc_sha256"]
    assert sha == lineage[doc]["from_content_sha256"][:16], doc
    src = {"near_gold": "near-gold", "none": "unlabeled"}.get(c["truth_source"], c["truth_source"].replace("interim:", "interim "))
    was = "no value" if empty(c["truth"]) else f"the value {fmt(c['truth'])}"
    if field == "additional_recipients" and value is None:
        value = []
    note = (f"Header restored (Hub branch correspondence-headers-v9.3): the top message's header decides "
            f"{field}. It replaces the {src} label ({was}), read from the body. {why}")
    return {"doc_id": doc, "doc_class": "correspondence", "doc_subclass": rec.get("doc_subclass"),
            "doc_sha256": sha, "field": field, "status": "gap_fill", "basis": "original_header",
            "value": value, "evidence": evidence(doc, field), "reviewer": reviewer, "note": note}


out, unchanged = [], collections.Counter()
for a in agreed:
    out.append(line(a["doc_id"], a["field"], a["value"], {"model": "claude-sonnet", "role": "label",
                    "check": "header_rule"}, "A header rule and an independent read agree."))
for d in disputes:
    r = reviews.get((d["doc_id"], d["field"]))
    if r is None:
        continue
    v = r["value"]
    if same(v, d["truth"]) or (empty(v) and empty(d["truth"])):
        unchanged[d["field"]] += 1
        continue
    out.append(line(d["doc_id"], d["field"], v, {"model": "claude-opus", "role": "review"},
                    f"Disputed between the header rule and an independent read; reviewer: {r['note']}"))
existing, problems = il.read_reviews(il.Path(REV))
keys = {(x["doc_id"], x["field"]) for x in existing}
clash = [(x["doc_id"], x["field"]) for x in out if (x["doc_id"], x["field"]) in keys]
bad = [(x["doc_id"], x["field"], il.review_line_problem(x)) for x in out if il.review_line_problem(x)]
held = bad
out = [x for x in out if not il.review_line_problem(x)]
json.dump([{"doc_id": d, "field": f, "why": w} for d, f, w in held], open("held.json", "w"), indent=1)
bad = []
print("lines", len(out), "by field", collections.Counter(x["field"] for x in out),
      "by reviewer", collections.Counter(x["reviewer"]["model"] for x in out))
print("disputes unreviewed", len(missing), "reviewed but truth already right", dict(unchanged))
print("existing file problems", len(problems), "clashes", clash[:5], "invalid", bad[:5])
for x in out[:3]:
    print(json.dumps(x, ensure_ascii=False)[:400])
if "--write" in sys.argv and not bad and not clash and not missing and not problems and len(existing) == 1894:
    allrows = sorted([*existing, *out], key=lambda x: (x["doc_id"], x["field"]))
    with open(REV, "w", encoding="utf-8") as fh:
        for x in allrows:
            fh.write(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n")
    print("appended", len(out), "to", REV)
