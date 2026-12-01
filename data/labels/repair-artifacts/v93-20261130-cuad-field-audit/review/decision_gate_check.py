"""Gate check for review decisions. usage: rcheck.py <packet.jsonl> <decisions.jsonl>"""
import json, sys
sys.path.insert(0, "src")
from mailroom_sandbox import gold_labels as gl
types, vocab, _e, empty_value, model = gl._schema_bits("contract")
pk = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]
dc = [json.loads(l) for l in open(sys.argv[2]) if l.strip()]
bad = 0; keys = {(p["doc_id"], p["field"]): p for p in pk}; seen = set()
for d in dc:
    k = (d.get("doc_id"), d.get("field"))
    if k in seen: print(k, "duplicate decision"); bad += 1; continue
    seen.add(k)
    if k not in keys: print("unknown cell", k); bad += 1; continue
    if d.get("decision") not in ("staged_correct", "reader_correct", "other", "withdraw"): print(k, "bad decision"); bad += 1; continue
    if not str(d.get("note", "")).strip(): print(k, "missing note"); bad += 1
    p = keys[k]
    if d["decision"] == "reader_correct" and p["reader"] is None: print(k, "reader_correct but the reader held"); bad += 1
    if d["decision"] == "other":
        e = d.get("entry")
        if not isinstance(e, dict): print(k, "other needs an entry"); bad += 1; continue
        f = k[1]; text = open(p["text_file"], encoding="utf-8").read()
        r = gl._check_field(f, e, text, str(types[f]), vocab.get(f), empty_value(f), money_as_text=gl._text_field(model, f))
        if not r.ok: print(k, "FAIL", r.reason); bad += 1
for k in keys:
    if k not in seen: print("missing decision", k); bad += 1
print(f"{len(dc)} decisions, {bad} problems")
sys.exit(1 if bad else 0)
