"""Check contract_148/149 duplicate, contract_88 excerpt source, excerpt_chars origin, Hub pick rule.
python3 -I check_anomalies.py <data_dir> <gt.jsonl>"""
import csv, sys, os, json, re, collections
csv.field_size_limit(10**9)
WS = re.compile(r"\s+")
ws = lambda t: WS.sub(" ", t).strip()
rows = []
for s in ("train", "dev", "test"):
    with open(os.path.join(sys.argv[1], "MAUD_v1", f"MAUD_{s}.csv"), newline="", encoding="utf-8") as fh:
        rows += [dict(r, split=s, order=i) for i, r in enumerate(csv.DictReader(fh))]
docs = {}
with open(sys.argv[2], encoding="utf-8") as fh:
    for line in fh:
        r = json.loads(line)
        if r.get("expected_doc_class") == "merger_agreement":
            lab = r["expected_fields"]["maud_clause_labels"]
            docs[r["filename"].split("_merger")[0]] = (ws(r["doc_text"]), json.loads(lab) if isinstance(lab, str) else lab, r["id"])
print("our contract_148 == contract_149 (ws-norm):", docs["contract_148"][0] == docs["contract_149"][0])
dup = collections.defaultdict(list)
for c, (t, _, _) in docs.items():
    dup[t].append(c)
print("duplicate doc_text groups in our 152:", [v for v in dup.values() if len(v) > 1])
# contract_88 excerpts: which doc contains their longest segment?
seg = lambda t: max((ws(x) for x in re.split(r"<omitted>|\(Page \d+\)", t)), key=len)
for c in ("contract_88", "contract_149"):
    ex = [r for r in rows if r["data_type"] == "main" and r["contract_name"] == c]
    probes = sorted({seg(r["text"])[:200] for r in ex}, key=len, reverse=True)[:5]
    hits = collections.Counter(k for p in probes for k, (t, _, _) in docs.items() if p in t)
    print(c, "longest-segment probes found in our docs:", dict(hits), "| sample:", repr(probes[0][:90]))
# excerpt_chars vs lengths of main / abridged texts
main_len = collections.defaultdict(set); abr_len = collections.defaultdict(set)
for r in rows:
    if r["data_type"] == "main":
        main_len[(r["contract_name"], r["text_type"])].add(len(r["text"]))
    elif r["data_type"] == "abridged":
        abr_len[(r["contract_name"], r["text_type"])].add(len(r["text"]))
st = collections.Counter()
for c, (_, lab, _) in docs.items():
    for tt, v in lab.items():
        e = int(v["excerpt_chars"])
        k = (c, tt)
        st["main" if e in main_len.get(k, ()) else "abridged" if e in abr_len.get(k, ()) else "neither"] += 1
print("Hub excerpt_chars equals len of:", dict(st))
# Hub pick rule: is Hub answer the answer of the LAST main row (CSV order train,dev,test) for that (contract,text_type)?
last = {}; first = {}
for r in rows:
    if r["data_type"] in ("main", "abridged"):
        k = (r["data_type"], r["contract_name"], r["text_type"])
        last[k] = r["answer"]; first.setdefault(k, r["answer"])
pick = collections.Counter()
for c, (_, lab, _) in docs.items():
    for tt, v in lab.items():
        a = v["answer"]
        for dt in ("main", "abridged"):
            k = (dt, c, tt)
            if k in last:
                pick[f"{dt}_last"] += a == last[k]; pick[f"{dt}_first"] += a == first[k]
print("Hub answer equals first/last row answer:", dict(pick), "of", sum(len(l) for _, l, _ in docs.values()))
