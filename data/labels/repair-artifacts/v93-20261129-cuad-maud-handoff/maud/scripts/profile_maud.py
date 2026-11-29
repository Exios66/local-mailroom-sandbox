"""Profile the MAUD v1 CSVs (untrusted data; run with python3 -I).

usage: python3 -I profile_maud.py <data_dir> <results_dir>
"""
import csv, json, sys, collections, os

csv.field_size_limit(10**9)
data, res = sys.argv[1], sys.argv[2]
rows = []
for split in ("train", "dev", "test"):
    with open(os.path.join(data, "MAUD_v1", f"MAUD_{split}.csv"), newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            r["split"] = split
            rows.append(r)
print("rows", len(rows), "columns", list(rows[0].keys()))
print("by data_type x split", collections.Counter((r["data_type"], r["split"]) for r in rows))
main = [r for r in rows if r["data_type"] == "main"]
contracts = sorted({r["contract_name"] for r in rows if r["contract_name"] != "<COUNTERFACTUAL>"})
print("contracts (non-CF)", len(contracts), "main contracts", len({r["contract_name"] for r in main}))
# contract -> split(s)
csplit = collections.defaultdict(set)
for r in rows:
    if r["contract_name"] != "<COUNTERFACTUAL>":
        csplit[r["contract_name"]].add(r["split"])
print("contract split sets", collections.Counter(tuple(sorted(v)) for v in csplit.values()))
qs = collections.OrderedDict()
for r in rows:
    q = qs.setdefault(r["question"], {"category": r["category"], "text_types": collections.Counter(),
                                      "subquestions": collections.Counter(), "answers": collections.Counter(),
                                      "main_contracts": set()})
    q["text_types"][r["text_type"]] += 1
    q["subquestions"][r["subquestion"]] += 1
    q["answers"][r["answer"]] += 1
    if r["data_type"] == "main":
        q["main_contracts"].add(r["contract_name"])
print("distinct questions", len(qs), "distinct (question,subquestion)", len({(r["question"], r["subquestion"]) for r in rows}))
print("distinct text_types", len({r["text_type"] for r in rows}))
multi = [k for k, v in qs.items() if set(v["subquestions"]) != {"<NONE>"}]
print("multilabel questions", len(multi))
# per (contract, question) rows in main: how many rows / distinct texts
per = collections.Counter((r["contract_name"], r["question"], r["subquestion"]) for r in main)
print("main (contract,q,subq) multiplicity", collections.Counter(per.values()).most_common(5))
out = {}
for k, v in qs.items():
    out[k] = {"category": v["category"], "text_types": dict(v["text_types"]),
              "multilabel": set(v["subquestions"]) != {"<NONE>"},
              "subquestions": sorted(v["subquestions"]),
              "answers": dict(v["answers"]), "n_main_contracts": len(v["main_contracts"])}
json.dump(out, open(os.path.join(res, "maud_questions.json"), "w"), indent=1)
json.dump({c: sorted(s) for c, s in csplit.items()}, open(os.path.join(res, "maud_contract_splits.json"), "w"))
print("by category", collections.Counter(v["category"] for v in out.values()))
print("text_type -> questions:")
tt = collections.defaultdict(set)
for k, v in out.items():
    for t in v["text_types"]:
        tt[t].add(k)
for t, s in sorted(tt.items()):
    print(f"  {t!r}: {len(s)}")
for k in list(out)[:6]:
    v = out[k]
    print("EX", k, "|", v["category"], "| multi" if v["multilabel"] else "", "| sub", v["subquestions"][:4], "| ans", list(v["answers"])[:5])
