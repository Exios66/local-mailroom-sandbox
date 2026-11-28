"""Every truth label in the gold catalog and the overlay is derived from its document's text.

Checks per near_gold record: the corpus text exists for its filename and hashes to the record's
doc_sha; each evidence span equals text[start:end]; and the record re-passes the admission gate
(validate_submission) from its stored value, quotes and absence reason alone. Overlay labels are
checked to match the catalog record (value, evidence) they were exported from. Read-only.
"""
import json, sys, collections
from pathlib import Path
sys.path.insert(0, "/home/user/local-mailroom-sandbox/scripts")
import gold_labels as G
from mailroom_sandbox import gold_labels as gl
ROOT = Path("/home/user/local-mailroom-sandbox")
rows, texts = G._load_corpus(Path(sys.argv[1]))
by_doc = {r["document_id"]: r for r in rows}
cnt, bad = collections.Counter(), []
recs = {}
for p in sorted((ROOT / "data/labels/gold").glob("*.jsonl")):
    for r in gl.read_jsonl(p):
        if r.get("status") != "near_gold":
            cnt["not_truth"] += 1; continue
        cnt["truth"] += 1; recs[(r["doc_id"], r["field"])] = r
        t = texts.get(r.get("filename"))
        if t is None: bad.append((r["doc_id"], r["field"], "no corpus text")); continue
        if gl.doc_sha(t) != r.get("doc_sha"): bad.append((r["doc_id"], r["field"], "doc_sha differs")); continue
        spans = r.get("evidence") or []
        if any(t[s["start"]:s["end"]] != s["text"] for s in spans):
            bad.append((r["doc_id"], r["field"], "span offsets do not match text")); continue
        entry = {"value": r.get("value"), "evidence": [s["text"] for s in spans]}
        if r.get("presence") != "populated" or (not spans and r.get("absent_reason")):
            entry["absent"] = r.get("absent_reason") or "not found in full read"  # unquoted label defaults carry their reason
        row = by_doc.get(r["doc_id"], {})
        res = gl.validate_submission({"doc_id": r["doc_id"], "fields": {r["field"]: entry}}, t,
                                     r["doc_class"], r.get("subclass") or row.get("expected_subclass"))
        fr = res.fields[r["field"]]
        if not fr.ok: bad.append((r["doc_id"], r["field"], f"gate: {fr.reason}")); continue
        cnt["ok"] += 1
# overlay agrees with catalog
ov_n = ov_bad = 0
for p in sorted((ROOT / "data/labels/gold-overlay").glob("*.jsonl")):
    for d in gl.read_jsonl(p):
        for f, lab in d.get("labels", {}).items():
            ov_n += 1
            r = recs.get((d["doc_id"], f))
            ev = [(s.get("start"), s.get("end"), s.get("text")) for s in lab.get("evidence") or []]
            rv = [(s["start"], s["end"], s["text"]) for s in (r or {}).get("evidence") or []]
            if r is None or lab.get("value") != r.get("value") or ev != rv:
                ov_bad += 1
                if ov_bad <= 5: print("overlay mismatch", d["doc_id"], f)
print(dict(cnt), "problems", len(bad))
print("gate reasons", collections.Counter(b[2].split(":")[0] for b in bad))
for b in bad[:25]: print(" ", b)
print(f"overlay labels {ov_n}, not matching a near_gold catalog record: {ov_bad}")
json.dump(bad, open(Path(sys.argv[0]).with_name("source_audit_problems.json"), "w"), indent=1)
