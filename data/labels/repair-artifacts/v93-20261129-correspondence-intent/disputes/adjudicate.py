"""Validate both passes, measure agreement and controls, write disputes (read-only on the repo)."""
import json, sys, glob
from collections import Counter
from pathlib import Path
from mailroom_sandbox.gold_labels import locate
G = Path(sys.argv[1]); LABELS = {"payment_demand","notice","request","update","analysis","meeting_invite","press_communication","other"}
T = {json.loads(l)["doc_id"]: json.loads(l) for l in open(G/"targets.jsonl")}
text = {p.stem: p.read_text() for p in G.glob("batches/label/*/DOC-*.txt")}
def load(role):
    out, bad = {}, []
    for f in sorted(glob.glob(str(G/f"out/{role}/g*.jsonl"))):
        for n, l in enumerate(open(f), 1):
            x = json.loads(l); i = x["doc_id"]
            if i in out: bad.append((role, i, "duplicate")); continue
            if x.get("intent") not in LABELS: bad.append((role, i, f"label {x.get('intent')}"))
            if not locate(x.get("quote") or "", text[i]): bad.append((role, i, "quote not found"))
            out[i] = x
    return out, bad
A, ba = load("label"); B, bb = load("check")
print("label", len(A), "check", len(B), "missing", len(set(T) - set(A)), len(set(T) - set(B)))
print("validation problems:", ba + bb)
agree = [i for i in T if A[i]["intent"] == B[i]["intent"]]
print(f"pass agreement {len(agree)}/{len(T)} = {len(agree)/len(T):.1%}")
ctrl = [i for i in T if T[i]["reviewed_value"]]
print(f"controls {len(ctrl)}: label pass = reviewed {sum(A[i]['intent']==T[i]['reviewed_value'] for i in ctrl)}, "
      f"check = reviewed {sum(B[i]['intent']==T[i]['reviewed_value'] for i in ctrl)}, "
      f"both agree and = reviewed {sum(A[i]['intent']==B[i]['intent']==T[i]['reviewed_value'] for i in ctrl)}, "
      f"both agree but != reviewed {sum(A[i]['intent']==B[i]['intent']!=T[i]['reviewed_value'] for i in ctrl)}")
nonctrl = [i for i in T if not T[i]["reviewed_value"]]
ag = [i for i in nonctrl if A[i]["intent"] == B[i]["intent"]]
diff_hub = [i for i in ag if A[i]["intent"] != T[i]["hub_value"]]
print(f"non-control {len(nonctrl)}: passes agree {len(ag)}; of those differ from Hub {len(diff_hub)} ({len(diff_hub)/max(1,len(ag)):.0%})")
print("  agreed-vs-Hub moves:", Counter((T[i]['hub_value'], A[i]['intent']) for i in diff_hub).most_common(12))
print("  by Hub source:", Counter(T[i]['intent_source'] for i in diff_hub).most_common(), "| all agreed by source:", Counter(T[i]['intent_source'] for i in ag).most_common())
disp = [i for i in T if A[i]["intent"] != B[i]["intent"]]
print("disputes", len(disp), "pairs:", Counter(tuple(sorted((A[i]['intent'], B[i]['intent']))) for i in disp).most_common(10))
print("disputes where one pass = Hub:", sum(T[i]['hub_value'] in (A[i]['intent'], B[i]['intent']) for i in disp))
with open(G/"disputes.jsonl", "w") as fh:
    for i in sorted(disp):
        fh.write(json.dumps({"doc_id": i, "a": {k: A[i].get(k) for k in ("intent","quote","alternative","note")},
                             "b": {k: B[i].get(k) for k in ("intent","quote","alternative","note")}}) + "\n")
json.dump({"agreed": {i: A[i]["intent"] for i in agree}}, open(G/"agreed.json", "w"))
