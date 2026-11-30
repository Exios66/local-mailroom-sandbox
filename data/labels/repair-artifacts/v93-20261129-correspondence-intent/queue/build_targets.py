"""Targets and blind batches for the correspondence intent round (dev + calibration only)."""
import json, random, sys, statistics
from pathlib import Path
import pyarrow.parquet as pq
from mailroom_sandbox.interim_labels import doc_sha
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
base = "data/cache/hf/hub/datasets--Lucius-Morningstar--mailroom-dataset/snapshots/"
V93, HDR = "ff4ca546d4346991628c2616ae014afc15e9fe04", "cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea"
def load(rev):
    rows, text = {}, {}
    for sp in ("train", "test"):
        for r in pq.read_table(f"{base}{rev}/parquet/ground_truth/{sp}/{sp}-00000-of-00001.parquet",
                               columns=["document_id", "filename", "expected", "expected_subclass", "gt_fields"]).to_pylist():
            rows[r["document_id"]] = r
        for r in pq.read_table(f"{base}{rev}/parquet/default/{sp}/{sp}-00000-of-00001.parquet", columns=["filename", "doc_text"]).to_pylist():
            text[r["filename"]] = r["doc_text"]
    return rows, text
r93, t93 = load(V93); rh, th = load(HDR)
asg = {json.loads(l)["id"]: json.loads(l) for l in open("config/splits/runbook-v2/assignments.jsonl")}
reviewed = {}
for l in open("data/labels/review/interim_reviews.jsonl"):
    x = json.loads(l)
    if x.get("field") == "intent" and x.get("doc_class") == "correspondence": reviewed[x["doc_id"]] = x
targets = []
for i, a in asg.items():
    if a["doc_class"] != "correspondence" or a["set"] not in ("dev", "calibration"): continue
    r = r93[i]; gt = json.loads(r["gt_fields"]) if isinstance(r["gt_fields"], str) else (r["gt_fields"] or {})
    txt93 = t93[r["filename"]]; txth = th[rh[i]["filename"]]
    targets.append({"doc_id": i, "split": a["set"], "subclass": r["expected_subclass"], "doc_sha256": doc_sha(txt93),
                    "hub_value": gt.get("intent"), "intent_source": gt.get("intent_source"),
                    "reviewed_value": (reviewed.get(i) or {}).get("value"), "chars": len(txth), "_text": txth})
sha_ok = sum(1 for t in targets if t["doc_id"] in reviewed and reviewed[t["doc_id"]]["doc_sha256"] == t["doc_sha256"])
print(f"targets {len(targets)} (dev {sum(t['split']=='dev' for t in targets)}, calibration {sum(t['split']=='calibration' for t in targets)}); "
      f"controls (already reviewed) {sum(t['reviewed_value'] is not None for t in targets)}, their doc_sha match v9.3 text: {sha_ok}")
c = [t["chars"] for t in targets]; print(f"chars median {statistics.median(c):.0f}, p90 {sorted(c)[int(.9*len(c))]}, max {max(c)}, total {sum(c)}, over 40k: {sum(x>40000 for x in c)}")
# blind batches: id + text only; label and check passes get different orders and groupings
def groups(seed, n_groups):
    ts = sorted(targets, key=lambda t: t["doc_id"]); random.Random(seed).shuffle(ts)
    long_ = [t for t in ts if t["chars"] > 40000]; short = [t for t in ts if t["chars"] <= 40000]
    gs = [[] for _ in range(n_groups)]
    for k, t in enumerate(short): gs[k % n_groups].append(t)
    return gs, long_
for role, seed in (("label", 11), ("check", 29)):
    gs, long_ = groups(seed, 5)
    for k, g in enumerate(gs + [long_]):
        name = f"corr-intent-g{k+1:02d}-{role}" if k < len(gs) else f"corr-intent-long-{role}"
        d = OUT / role; d.mkdir(exist_ok=True)
        with open(d / f"{name}.jsonl", "w") as fh:
            for t in g: fh.write(json.dumps({"doc_id": t["doc_id"], "doc_text": t["_text"]}) + "\n")
        print(role, name, len(g), "docs", sum(t["chars"] for t in g), "chars")
with open(OUT / "targets.jsonl", "w") as fh:
    for t in targets: fh.write(json.dumps({k: v for k, v in t.items() if k != "_text"}) + "\n")
