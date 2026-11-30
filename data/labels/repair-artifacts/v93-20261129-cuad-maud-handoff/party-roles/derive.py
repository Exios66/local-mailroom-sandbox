"""CUAD Parties -> party_roles label pass for eligible (non-heldout) open cells. Read-only on the repo."""
import os
import json, csv, re, sys, pathlib, collections
csv.field_size_limit(10**9)
ROOT=pathlib.Path(__file__).resolve().parents[5]  # the repository checkout
sys.path.insert(0,str(ROOT/"scripts"))
from stage_label_overlay import _ROLE_WORDS
OUT=pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
CUT=os.environ["MAILROOM_RC13_CUT"]  # .../v9.3.1-rc.13/master/mailroom_dataset_v9.3.1-rc.13
SP=ROOT/"config/splits/runbook-v2"
sets={i:s for s in ("dev","calibration","heldout","pool") for i in (SP/f"{s}.ids").read_text().split()}
rows={json.loads(l)["id"]:json.loads(l) for l in open(ROOT/"data/cache/Lucius-Morningstar__mailroom-dataset__ff4ca546d434/ground_truth_all.jsonl")}
J=lambda v: json.loads(v) if isinstance(v,str) else v
VOCAB={"licensor","licensee","supplier","customer","distributor","reseller","franchisor","franchisee","client","sponsor","agent","principal","partner","lender","borrower"}
VOC2={"service provider":"service_provider"}
prov={(p["document_id"],p["field"]):p for p in csv.DictReader(open(CUT+"_label_provenance.csv")) if p["doc_class"]=="contract" and p["field"] in ("party_roles","parties")}
labs={p["document_id"]:p for p in csv.DictReader(open(CUT+"_labels.csv")) if p["doc_class"]=="contract"}
def role_of(term):
    t=term.lower().strip().removeprefix("the ").strip()
    if t in VOC2: return VOC2[t]
    s=t.removesuffix("s")
    if t in VOCAB: return t
    if s in VOCAB: return s
    if t in _ROLE_WORDS or s in _ROLE_WORDS or t in {"consultant","contractor","vendor","company"}: return "other"
    return None   # a nickname, not a role word
subs=[]; report=[]
for did,r in sorted(rows.items()):
    if r["expected_doc_class"]!="contract" or sets.get(did) not in ("dev","calibration","pool"): continue
    if (prov.get((did,"party_roles")) or {}).get("presence") in ("populated","absent"): continue
    cu=J(r["expected_fields"].get("cuad_clause_labels")) or {}
    if not cu.get("Parties"): continue
    text=r["doc_text"]; names=J(labs[did].get("parties") or "[]") or []
    items=[]; ev=[]; problems=[]
    for n in names:
        i=text.find(n)
        if i<0: problems.append(f"name not in text: {n}"); continue
        win=text[i:i+len(n)+350]
        m=re.search(r'\(([^()]{0,250})\)', win[len(n):])
        terms=re.findall(r'["“]([^"”]{1,40})["”]', m.group(1)) if m else []
        roles=[(t,role_of(t)) for t in terms if role_of(t)]
        if roles:
            t,ro=roles[0]; end=i+len(n)+m.end()
            items.append(f"{n}: {ro}"); ev.append({"text":text[i:end]}); 
        else:
            items.append(f"{n}: other"); ev.append({"text":n})
    report.append((did,sets[did],r.get("expected_subclass"),items,[e["text"][:140] for e in ev],problems))
    if items and not problems:
        subs.append({"doc_id":did,"labeler":{"model":"deterministic-cuad-parties","role":"label","batch":"cuad-party-roles-label",
                     "basis":"CUAD Parties spans (human CUAD annotation) and each party's defined term in the preamble"},
                     "fields":{"party_roles":{"value":items,"evidence":[e["text"] for e in ev]}}})
(OUT/"label.jsonl").write_text("".join(json.dumps(s)+"\n" for s in subs))
json.dump(report, open(OUT/"report.json","w"), indent=1)
print("eligible docs", len(report), "label submissions", len(subs), "with problems", sum(1 for x in report if x[5]))
print("roles", collections.Counter(it.rpartition(": ")[2] for s in subs for it in s["fields"]["party_roles"]["value"]))
for did,st,sub,items,ev,pr in report:
    print(f"\n{did} [{st}] {sub}"); 
    for it,e in zip(items,ev): print(f"   {it:70s} <- {e!r}")
    for p in pr: print("   PROBLEM", p)
