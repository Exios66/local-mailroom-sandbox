import os
import json, csv, re, collections, pathlib
csv.field_size_limit(10**9)
ROOT=pathlib.Path(__file__).resolve().parents[5]  # the repository checkout
CUT=os.environ["MAILROOM_RC13_CUT"]  # .../v9.3.1-rc.13/master/mailroom_dataset_v9.3.1-rc.13
SP=ROOT/"config/splits/runbook-v2"
sets={}
for s in ("dev","calibration","heldout","pool"):
    for i in (SP/f"{s}.ids").read_text().split():
        sets[i]=s
rows={}
for l in open(ROOT/"data/cache/Lucius-Morningstar__mailroom-dataset__ff4ca546d434/ground_truth_all.jsonl"):
    r=json.loads(l); rows[r["id"]]=r
J=lambda v: json.loads(v) if isinstance(v,str) else v
VOCAB="licensor licensee supplier customer distributor reseller franchisor franchisee service_provider client sponsor agent principal partner lender borrower other".split()
# empirical defined-term -> role from catalog near_gold party_roles
emp=collections.defaultdict(collections.Counter)
for l in open(ROOT/"data/labels/gold/contract.jsonl"):
    r=json.loads(l)
    if r["field"]!="party_roles" or r["status"]!="near_gold": continue
    ev=" ".join(e["text"] for e in r.get("evidence") or [])
    for item in r["value"]:
        name,_,role=item.rpartition(": ")
        for t in re.findall(r'["“]([A-Z][A-Za-z ]{1,30})["”]', ev):
            emp[t.lower().strip()][role]+=1
syn={}
for t,c in emp.items():
    role,n=c.most_common(1)[0]
    if role!="other" and n>=2 and n/sum(c.values())>=0.9: syn[t]=role
for v in VOCAB:
    if v!="other": syn.setdefault(v.replace("_"," "),v); syn.setdefault(v.replace("_"," ")+"s",v)
print("synonyms learned:", len(syn)); print(sorted(syn.items())[:60])
prov={}
for p in csv.DictReader(open(CUT+"_label_provenance.csv")):
    if p["doc_class"]=="contract" and p["field"] in ("party_roles","parties"): prov[(p["document_id"],p["field"])]=p
lab={}
for p in csv.DictReader(open(CUT+"_labels.csv")):
    if p["doc_class"]=="contract": lab[p["document_id"]]=p
stats=collections.Counter(); bysets=collections.Counter(); ex=[]; out=[]
for did,r in rows.items():
    if r["expected_doc_class"]!="contract": continue
    if (prov.get((did,"party_roles")) or {}).get("presence") in ("populated","absent"): continue
    cu=J(r["expected_fields"].get("cuad_clause_labels")) or {}
    spans=cu.get("Parties") or []
    if not spans: continue
    stats["open_with_parties_span"]+=1; st=sets.get(did,"?"); bysets[st]+=1
    if st=="heldout": stats["skip_heldout"]+=1; continue
    text=r["doc_text"]
    # role-word spans in CUAD Parties
    roles=[s for s in spans if s.get("text","").strip().strip('"“”').lower().removeprefix("the ") in syn]
    names=[s for s in spans if s not in roles]
    stats["docs_with_role_span"]+= bool(roles)
    ex.append((did, st, [s.get("text","")[:60] for s in spans][:8]))
print(dict(stats)); print("by set", dict(bysets))
for e in ex[:15]: print(e)
print()
for t in ["consultant","vendor","company","contractor","provider","service provider","manufacturer","supplier","buyer","seller","purchaser","owner","developer","partner","party","sponsor","reseller","distributor","agent","licensee","licensor","customer","client"]:
    print(f"{t:18s}", dict(emp.get(t,{})))
