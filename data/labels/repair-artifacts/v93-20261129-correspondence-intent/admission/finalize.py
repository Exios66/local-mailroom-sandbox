"""Combine passes + review into admitted correction lines, control replacements and held cells (read-only on repo)."""
import json, sys, glob
from collections import Counter
from pathlib import Path
from mailroom_sandbox.gold_labels import locate
G = Path(sys.argv[1]); REPO = Path(sys.argv[2])
LABELS = {"payment_demand","notice","request","update","analysis","meeting_invite","press_communication","other"}
T = {json.loads(l)["doc_id"]: json.loads(l) for l in open(G/"targets.jsonl")}
text = {p.stem: p.read_text() for p in G.glob("batches/label/*/DOC-*.txt")}
def passes(role):
    return {json.loads(l)["doc_id"]: json.loads(l) for f in sorted(glob.glob(str(G/f"out/{role}/g*.jsonl"))) for l in open(f)}
A, B = passes("label"), passes("check")
reasons = json.load(open(G/"review_reasons.json"))
idx = {}
for r in ("r1", "r2", "r3"):
    for l in open(G/f"review/{r}/index.jsonl"): idx[json.loads(l)["doc_id"]] = r
R, bad = {}, []
for r in ("r1", "r2", "r3"):
    ids = [json.loads(l)["doc_id"] for l in open(G/f"review/{r}/index.jsonl")]
    got = [json.loads(l) for l in open(G/f"out/review/{r}.jsonl")]
    if [x["doc_id"] for x in got] != ids: bad.append((r, "order/ids differ"))
    for x in got:
        if x.get("intent") not in LABELS: bad.append((x["doc_id"], "label"))
        if x.get("confidence") not in ("high", "low"): bad.append((x["doc_id"], "confidence"))
        if not locate(x.get("quote") or "", text[x["doc_id"]]): bad.append((x["doc_id"], "quote not found"))
        R[x["doc_id"]] = x
print("review lines", len(R), "reasons", len(reasons), "missing", sorted(set(reasons) - set(R))[:5], "validation problems", bad)
existing = {}
for l in open(REPO/"data/labels/review/interim_reviews.jsonl"):
    x = json.loads(l)
    if x.get("field") == "intent" and x.get("doc_class") == "correspondence": existing[x["doc_id"]] = x
admit, held, drop, outcome = [], [], [], Counter()
for i, why in sorted(reasons.items()):
    t, rv = T[i], R[i]; a, b = A[i]["intent"], B[i]["intent"]; fin, conf = rv["intent"], rv["confidence"]
    hub = t["hub_value"]; votes = [a, b, fin].count(fin)
    def hold(reason): held.append({"doc_id": i, "why": why, "reason": reason, "hub": hub, "a": a, "b": b,
                                   "review": fin, "confidence": conf, "split": t["split"], "intent_source": t["intent_source"]})
    if why == "control_conflict":
        old = existing[i]["value"]
        if fin == old: outcome["control kept (review = earlier review)"] += 1; continue
        if not (conf == "high" or votes == 3): hold("control overturn at low confidence"); outcome["control held"] += 1; continue
        drop.append(i); outcome[f"control overturned -> {'Hub' if fin == hub else 'new value'}"] += 1
        if fin == hub: continue
    elif fin == hub:
        outcome[f"{why}: review keeps Hub"] += 1; continue
    elif votes < 2:
        hold("single reader (review is a third label)"); outcome[f"{why}: held, third label"] += 1; continue
    elif not (conf == "high" or votes == 3):
        hold("low confidence without agreement of all three"); outcome[f"{why}: held, low confidence"] += 1; continue
    elif t["intent_source"] == "manual":
        hold("Hub value is a manual label"); outcome[f"{why}: held, manual Hub"] += 1; continue
    else:
        outcome[f"{why}: admitted ({votes}/3)"] += 1
    agree = "all three readers agree" if votes == 3 else "2 of 3 readers agree"
    admit.append({"basis": "review_read_message", "doc_class": "correspondence", "doc_id": i, "doc_sha256": t["doc_sha256"],
                  "doc_subclass": t["subclass"], "evidence": [], "field": "intent", "hub_value": hub,
                  "note": f"Two-pass intent round 2026-11-29 ({agree}, review {conf}): {rv['note']} Hub {hub!r} ({t['intent_source']}).",
                  "reviewer": {"model": "claude-opus", "role": "review"}, "status": "correction", "value": fin})
for k, v in sorted(outcome.items()): print(f"  {v:4d}  {k}")
print("admit", len(admit), "drop existing", len(drop), "held", len(held))
print("admitted by split", Counter(T[x['doc_id']]['split'] for x in admit), "| by source", Counter(T[x['doc_id']]['intent_source'] for x in admit))
print("admitted moves", Counter((x['hub_value'], x['value']) for x in admit).most_common(10))
print("held reasons", Counter(h['reason'] for h in held))
sha_mismatch = [i for i in drop if existing[i].get("doc_sha256") != T[i]["doc_sha256"]]
print("control lines with a different doc_sha256 than the target:", sha_mismatch)
for name, rows in (("admit.jsonl", admit), ("held.jsonl", held)):
    (G/name).write_text("".join(json.dumps(x, sort_keys=True, ensure_ascii=False) + "\n" for x in rows))
(G/"drop_existing.json").write_text(json.dumps(sorted(drop)))
