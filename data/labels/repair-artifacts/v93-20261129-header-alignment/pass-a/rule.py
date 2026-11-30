import os
import json, re, collections, sys
from email.utils import parsedate_to_datetime
B=os.environ["MAILROOM_CORPUS_EDA_DATA"] + "/"  # Mailroom-Corpus-EDA/data
hdr={json.loads(l)["document_id"]:json.loads(l)["header_lines"] for l in open(B+"v9_3_headers_stage/header_restoration.jsonl")}
def H(lines,name):
    for l in lines:
        k,_,v=l.partition(":")
        if k==name: return v.strip()
    return ""
def clean(n):
    n=n.strip()
    n=re.sub(r"@ENRON$","",n).strip()
    if re.fullmatch(r"[^\s<>\"]+@[^\s<>\"]+",n): return n
    n=re.sub(r"\s*<[^>]*>\s*$","",n).strip()
    n=re.sub(r"\s*\(E-mail\)$","",n).strip().strip('"').strip("'").strip()
    m=re.fullmatch(r"([^,]+),\s*([^,]+)",n)
    if m: n=f"{m.group(2).strip()} {m.group(1).strip()}"
    return re.sub(r"\s+"," ",n)
def names(xv, emails):
    xv=xv.strip()
    if not xv: return list(emails)
    if "</O=" in xv or ">," in xv:
        parts=[p for p in re.split(r"(?<=>)\s*,\s*", xv) if p.strip()]
    else:
        parts=[p for p in (s.strip() for s in xv.split(",")) if p]
        n=len(emails)
        if n and len(parts)!=n:
            if len(parts)==2*n: parts=[parts[i]+", "+parts[i+1] for i in range(0,len(parts),2)]
            else: return None
    out=[clean(p) for p in parts]
    return out if all(out) else None
def emails(v): return [e.strip() for e in v.split(",") if e.strip()] if v else []
def derive(lines):
    out={}
    xf=H(lines,"X-From"); f=H(lines,"From")
    s=names(xf,[f] if f else [])
    out["sender"]=s[0] if s and len(s)==1 else (clean(f) if not xf and f else None)
    to=names(H(lines,"X-To"),emails(H(lines,"To"))); cc=names(H(lines,"X-cc"),emails(H(lines,"Cc")))
    if to is None or cc is None: out["recipient"]=out["additional_recipients"]=None
    else:
        out["recipient"]=to[0] if to else ""
        out["additional_recipients"]=to[1:]+cc
    d=H(lines,"Date")
    try: out["communication_date"]=parsedate_to_datetime(d).date().isoformat()
    except Exception: out["communication_date"]=None
    return out
