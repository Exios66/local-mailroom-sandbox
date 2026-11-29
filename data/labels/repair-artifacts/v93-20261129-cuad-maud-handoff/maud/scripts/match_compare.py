"""Match MAUD v1 agreements to our 152 merger docs and compare answers.

MAUD files are untrusted data: run with python3 -I, stdlib only, read-only.
usage: python3 -I match_compare.py <maud_data_dir> <ground_truth_all.jsonl> <results_dir>
"""
import csv, json, sys, os, re, hashlib, collections

csv.field_size_limit(10**9)
maud_dir, gt_path, res = sys.argv[1:4]

WS = re.compile(r"\s+")
QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-",
                        " ": " ", "‑": "-"})


def ws(t):
    return WS.sub(" ", t).strip()


def loose(t):
    return WS.sub(" ", t.translate(QUOTES)).strip().lower()


def akey(a):
    return re.sub(r"fundermental", "fundamental", loose(a))


# ---------- load ours ----------
ours = {}
with open(gt_path, encoding="utf-8") as fh:
    for line in fh:
        r = json.loads(line)
        if r.get("expected_doc_class") != "merger_agreement":
            continue
        m = re.match(r"(contract_\d+)_merger_agreement\.txt$", r["filename"])
        lab = r["expected_fields"].get("maud_clause_labels")
        lab = json.loads(lab) if isinstance(lab, str) else (lab or {})
        ours[r["id"]] = {"id": r["id"], "filename": r["filename"], "cname": m.group(1) if m else None,
                         "text": r["doc_text"], "sha": r.get("content_sha256"), "split": r.get("split"),
                         "labels": lab}
print(f"ours: {len(ours)} merger docs; filename->contract_N parsed: {sum(1 for d in ours.values() if d['cname'])}")

# ---------- load MAUD ----------
rows = []
for s in ("train", "dev", "test"):
    with open(os.path.join(maud_dir, "MAUD_v1", f"MAUD_{s}.csv"), newline="", encoding="utf-8") as fh:
        rows += [dict(r, split=s) for r in csv.DictReader(fh)]
main = [r for r in rows if r["data_type"] == "main"]
by_c = collections.defaultdict(list)
for r in main:
    by_c[r["contract_name"]].append(r)
qmeta = collections.OrderedDict()
for r in rows:
    q = qmeta.setdefault(r["question"], {"category": r["category"], "text_type": r["text_type"], "answers": set(),
                                         "multilabel": False, "subquestions": set()})
    q["answers"].add(r["answer"])
    if r["subquestion"] != "<NONE>":
        q["multilabel"] = True
        q["subquestions"].add(r["subquestion"])
tt_qs = collections.defaultdict(list)
for q, v in qmeta.items():
    tt_qs[v["text_type"]].append(q)

# HF full contract texts (subset)
cdir = os.path.join(maud_dir, "MAUD_v1", "contracts")
hf_txt = {}
for fn in os.listdir(cdir):
    with open(os.path.join(cdir, fn), "rb") as fh:
        hf_txt[fn[:-4]] = fh.read()
print(f"MAUD: {len(rows)} rows, {len(main)} main, {len(by_c)} main contracts, {len(qmeta)} questions, "
      f"{len(tt_qs)} text_types; full texts on HF: {len(hf_txt)}")

# ---------- matching ----------
def toks(t, n=5000):
    return set(re.findall(r"\w+", t.lower())[:n])

SEP = re.compile(r"<omitted>|<omitting>|\(Page \d+\)")


def segnorm(t):
    t = re.sub(r"_{3,}", " ", t.translate(QUOTES))
    return WS.sub(" ", t).strip().lower()


def segments(t):
    return [s for s in (segnorm(x) for x in SEP.split(t)) if len(s) >= 20]


def covered(s, D):
    """Greedy: chars of s covered by maximal prefixes found verbatim in D (skip 1 word on a miss)."""
    got, pos = 0, 0
    while pos < len(s):
        lo, hi = 0, len(s) - pos
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if s[pos:pos + mid] in D:
                lo = mid
            else:
                hi = mid - 1
        if lo >= 20:
            got += lo
            pos += lo
        else:
            nxt = s.find(" ", pos + 1)
            pos = len(s) if nxt < 0 else nxt + 1
    return got


name_to_doc = {d["cname"]: d for d in ours.values() if d["cname"]}
ours_seg = {i: segnorm(d["text"]) for i, d in ours.items()}
ours_tok = {i: toks(d["text"]) for i, d in ours.items()}
ours_ws = {i: ws(d["text"]) for i, d in ours.items()}
ours_loose = {i: loose(d["text"]) for i, d in ours.items()}

match = {}
for c in sorted(by_c, key=lambda x: int(x.split("_")[1])):
    d = name_to_doc.get(c)
    rec = {"maud_contract": c, "doc_id": d["id"] if d else None, "filename_match": bool(d)}
    if c in hf_txt:
        raw = hf_txt[c]
        txt = raw.decode("utf-8", "replace")
        rec["hf_text_chars"] = len(txt)
        h = hashlib.sha256(raw).hexdigest()
        if d:
            rec["sha_eq_content_sha256"] = h == d["sha"]
            rec["sha_eq_doc_text"] = h == hashlib.sha256(d["text"].encode("utf-8")).hexdigest()
            rec["ws_norm_equal"] = ws(txt) == ours_ws[d["id"]]
            rec["start2000_equal"] = ws(txt)[:2000] == ours_ws[d["id"]][:2000]
        t = toks(txt)
        sims = sorted(((len(t & ot) / max(1, len(t | ot)), i) for i, ot in ours_tok.items()), reverse=True)[:2]
        rec["best_jaccard_doc"] = sims[0][1]
        rec["best_jaccard"] = round(sims[0][0], 4)
        rec["second_jaccard"] = round(sims[1][0], 4)
        if d:
            ot = ours_tok[d["id"]]
            rec["self_jaccard"] = round(len(t & ot) / max(1, len(t | ot)), 4)
    # excerpt containment (distinct texts per text_type)
    texts = {}
    for r in by_c[c]:
        texts.setdefault(r["text_type"], r["text"])
    rec["n_excerpts"] = len(texts)
    if d:
        ok_ws = sum(1 for t in texts.values() if ws(t) in ours_ws[d["id"]])
        ok_lo = sum(1 for t in texts.values() if loose(t) in ours_loose[d["id"]])
        rec["excerpt_verbatim_ws"] = ok_ws
        rec["excerpt_verbatim_loose"] = ok_lo
        D = ours_seg[d["id"]]
        seg_n = seg_ok = 0
        cov_chars = tot_chars = 0
        all_seg_ok = 0
        for t in texts.values():
            segs = segments(t)
            good = 0
            for s in segs:
                seg_n += 1
                tot_chars += len(s)
                if s in D:
                    seg_ok += 1; good += 1; cov_chars += len(s)
                else:
                    cov_chars += covered(s, D)
            all_seg_ok += good == len(segs)
        rec["segments"] = seg_n
        rec["segments_verbatim"] = seg_ok
        rec["excerpts_all_segments_verbatim"] = all_seg_ok
        rec["char_coverage"] = round(cov_chars / max(1, tot_chars), 4)
        rec["excerpt_fail_tt"] = [tt for tt, t in texts.items() if not all(s in D for s in segments(t))]
        # Hub excerpt_chars vs MAUD text length
        rec["excerpt_len_eq"] = sum(1 for tt, t in texts.items()
                                    if tt in d["labels"] and int(d["labels"][tt].get("excerpt_chars", -1)) == len(t))
        rec["hub_tt_present"] = sum(1 for tt in texts if tt in d["labels"])
    # permutation cross-check: 6 longest segments (>=150 chars), search all docs
    segs_all = sorted({s for t in texts.values() for s in segments(t) if len(s) >= 150}, key=len, reverse=True)[:6]
    hits = collections.Counter()
    distinct_own = distinct_other = 0
    for p in segs_all:
        where = [i for i, lt in ours_seg.items() if p in lt]
        for i in where:
            hits[i] += 1
        if len(where) == 1:
            if d and where[0] == d["id"]:
                distinct_own += 1
            else:
                distinct_other += 1
    rec["probe_n"] = len(segs_all)
    rec["probe_hits"] = dict(hits)
    rec["probe_unique_own"] = distinct_own
    rec["probe_unique_other"] = distinct_other
    match[c] = rec

# classify
status = collections.Counter()
for c, r in match.items():
    own = r["doc_id"]
    others = r.get("probe_unique_other", 0)
    strong = own is not None and (r.get("sha_eq_doc_text") or r.get("ws_norm_equal")
                                  or r.get("char_coverage", 0) >= 0.9)
    if strong and not others:
        r["status"] = "matched"
    elif own is not None or r["probe_hits"]:
        r["status"] = "ambiguous"
    else:
        r["status"] = "unmatched"
    status[r["status"]] += 1
unclaimed = [d["filename"] for d in ours.values() if d["cname"] not in match]

print("\n== MATCHING ==")
print("status:", dict(status), "| our docs with no MAUD contract:", len(unclaimed), unclaimed[:5])
with_hf = [r for r in match.values() if "hf_text_chars" in r]
print(f"HF full text available: {len(with_hf)}; sha==content_sha256: {sum(bool(r.get('sha_eq_content_sha256')) for r in with_hf)}; "
      f"sha==sha(doc_text): {sum(bool(r.get('sha_eq_doc_text')) for r in with_hf)}; ws-normalized equal: {sum(bool(r.get('ws_norm_equal')) for r in with_hf)}; "
      f"first-2000 ws window equal: {sum(bool(r.get('start2000_equal')) for r in with_hf)}; "
      f"best-Jaccard doc == filename doc: {sum(r.get('best_jaccard_doc') == r['doc_id'] for r in with_hf)}")
bj = sorted(r["best_jaccard"] for r in with_hf)
sj = sorted(r["second_jaccard"] for r in with_hf)
print(f"best Jaccard min/median: {bj[0]}/{bj[len(bj)//2]}; runner-up Jaccard max/median: {sj[-1]}/{sj[len(sj)//2]}")
print("permutation probes (6 longest segments/contract): contracts with a segment unique to a DIFFERENT doc:",
      sum(1 for r in match.values() if r["probe_unique_other"]),
      "| with >=1 segment unique to own doc:", sum(1 for r in match.values() if r["probe_unique_own"]),
      "| probes total/unique-own:", sum(r["probe_n"] for r in match.values()), sum(r["probe_unique_own"] for r in match.values()))
ne = sum(r["n_excerpts"] for r in match.values())
vw = sum(r.get("excerpt_verbatim_ws", 0) for r in match.values())
vl = sum(r.get("excerpt_verbatim_loose", 0) for r in match.values())
print(f"excerpts (distinct main texts, contract x text_type): {ne}; whole excerpt verbatim after ws-norm: {vw} ({vw/ne:.1%}); "
      f"after ws+quote/dash+case norm: {vl} ({vl/ne:.1%})  [excerpts are multi-span: joined by '<omitted>' and '(Page N)' markers]")
sn = sum(r.get("segments", 0) for r in match.values()); so = sum(r.get("segments_verbatim", 0) for r in match.values())
ea = sum(r.get("excerpts_all_segments_verbatim", 0) for r in match.values())
print(f"split on markers: segments {sn}; verbatim (ws/quote/case norm, '___' rules dropped): {so} ({so/max(1,sn):.1%}); "
      f"excerpts with ALL segments verbatim: {ea}/{ne} ({ea/ne:.1%})")
cc = sorted(r.get("char_coverage", 0) for r in match.values())
print(f"per-contract char coverage min/p10/median: {cc[0]}/{cc[len(cc)//10]}/{cc[len(cc)//2]}")
per_c = sorted((r.get("char_coverage", 0), c) for c, r in match.items())
print("lowest per-contract char coverage:", [(c, f) for f, c in per_c[:6]])
fail_tt = collections.Counter(tt for r in match.values() for tt in r.get("excerpt_fail_tt", []))
print("failing excerpts by text_type (top):", fail_tt.most_common(5))
el = sum(r.get("excerpt_len_eq", 0) for r in match.values()); hp = sum(r.get("hub_tt_present", 0) for r in match.values())
print(f"Hub excerpt_chars == len(MAUD text): {el}/{hp} (contract x text_type pairs present in both)")
hub_pairs = sum(len(d["labels"]) for d in ours.values())
print(f"Hub (doc x question) labels: {hub_pairs}; MAUD main (contract x text_type) pairs: {ne}")

# ---------- Hub vs MAUD answers ----------
print("\n== HUB vs MAUD ANSWERS (matched contracts) ==")
matched = {c: r for c, r in match.items() if r["status"] == "matched"}
per_hubq = {}
chosen = collections.Counter()  # MAUD question -> n contracts where Hub answer uniquely equals it
tot = agree = ambig = 0
for hq in sorted(tt_qs):
    st = collections.Counter()
    src = collections.Counter()
    excerpt_eq = 0
    for c, r in matched.items():
        d = ours[r["doc_id"]]
        lab = d["labels"].get(hq)
        mrows = {x["question"]: x for x in by_c[c] if x["text_type"] == hq}
        if lab is None and not mrows:
            st["absent_both"] += 1; continue
        if lab is None:
            st["maud_only"] += 1; continue
        if not mrows:
            st["hub_only"] += 1; continue
        hits = [q for q, x in mrows.items() if akey(x["answer"]) == akey(lab["answer"])]
        if int(lab.get("excerpt_chars", -1)) == len(next(iter(mrows.values()))["text"]):
            excerpt_eq += 1
        if hits:
            st["agree"] += 1
            if len(hits) == 1:
                src[hits[0]] += 1; chosen[hits[0]] += 1
            else:
                st["agree_ambiguous_source"] += 1
        else:
            st["disagree"] += 1
    n = st["agree"] + st["disagree"]
    tot += n; agree += st["agree"]; ambig += st["agree_ambiguous_source"]
    per_hubq[hq] = {"maud_questions": tt_qs[hq], "counts": dict(st), "agree_rate": round(st["agree"] / n, 4) if n else None,
                    "source_question_counts": dict(src), "excerpt_chars_eq": excerpt_eq}
print(f"compared pairs: {tot}; Hub answer equals a MAUD answer of that text_type: {agree} ({agree/max(1,tot):.1%}); "
      f"of which source sub-question ambiguous (e.g. Yes/No shared): {ambig}")
for hq, v in per_hubq.items():
    print(f"  [{len(v['maud_questions']):>2}q] {hq[:52]:<52} agree {v['agree_rate']} {v['counts']}")

# examples of disagreement
ex = []
for c, r in matched.items():
    d = ours[r["doc_id"]]
    for hq, lab in d["labels"].items():
        mrows = [x for x in by_c[c] if x["text_type"] == hq]
        if mrows and not any(akey(x["answer"]) == akey(lab["answer"]) for x in mrows):
            ex.append({"contract": c, "hub_q": hq, "hub": lab["answer"], "maud": {x["question"]: x["answer"] for x in mrows}})
print("disagreement examples:", len(ex))
for e in ex[:5]:
    print("  ", e["contract"], e["hub_q"][:30], "| hub:", e["hub"][:50], "| maud:", {k[:40]: v[:40] for k, v in list(e["maud"].items())[:3]})

# ---------- MAUD questions not (fully) covered ----------
VAL = re.compile(r"\b\d+(\.\d+)?\s*(%|percent|business days?|calendar days?|days?|months?|years?)\b|\d+\s*%|\bmonths? or (longer|shorter)\b", re.I)
missing = []
for q, v in qmeta.items():
    single = len(tt_qs[v["text_type"]]) == 1
    n_ans = sum(1 for c in matched if any(x["question"] == q for x in by_c[c]))
    answers = sorted(v["answers"])
    vfrac = sum(1 for a in answers if VAL.search(a)) / max(1, len(answers))
    entry = {"question": q, "category": v["category"], "hub_key": v["text_type"], "multilabel": v["multilabel"],
             "n_answer_classes": len(answers), "answer_classes": answers if len(answers) <= 40 else answers[:40] + ["..."],
             "subquestions": sorted(v["subquestions"]), "n_matched_with_answer": n_ans,
             "hub_answer_is_this_q_for_n": chosen.get(q, 0), "value_typed": vfrac >= 0.5, "value_class_frac": round(vfrac, 2),
             "hub_coverage": "full" if single else ("partial" if chosen.get(q, 0) else "none")}
    if not single:
        missing.append(entry)
    v["entry"] = entry
print("\n== MAUD QUESTIONS NOT FULLY IN HUB ==")
print(f"MAUD questions: {len(qmeta)}; one-to-one with a Hub key: {len(qmeta)-len(missing)}; inside a collapsed Hub key: {len(missing)} "
      f"(Hub answer comes from it for >=1 contract: {sum(1 for m in missing if m['hub_coverage']=='partial')}; never: {sum(1 for m in missing if m['hub_coverage']=='none')})")
bycat = collections.defaultdict(list)
for m in missing:
    bycat[m["category"]].append(m)
for cat, ms in bycat.items():
    print(f"  {cat}: {len(ms)} questions, value-typed {sum(m['value_typed'] for m in ms)}, multilabel {sum(m['multilabel'] for m in ms)}, "
          f"median matched-with-answer {sorted(m['n_matched_with_answer'] for m in ms)[len(ms)//2]}")
print("value-typed questions:", [(m["question"][:60], m["n_matched_with_answer"]) for m in missing if m["value_typed"]])

json.dump({"match": match, "unclaimed_docs": unclaimed}, open(os.path.join(res, "match.json"), "w"), indent=1)
json.dump({"per_hub_question": per_hubq, "disagreements": ex}, open(os.path.join(res, "hub_vs_maud.json"), "w"), indent=1)
json.dump({"all_questions": [v["entry"] for v in qmeta.values()], "not_fully_covered": missing},
          open(os.path.join(res, "maud_missing_questions.json"), "w"), indent=1)
print("\nwrote", [os.path.join(res, f) for f in ("match.json", "hub_vs_maud.json", "maud_missing_questions.json")])
