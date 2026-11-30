import json, re, sys
base = "/private/tmp/claude-501/-Users-luciusjmorningstar-Downloads-local-mailroom-sandbox/7c5ce181-477e-41c1-a2f0-7d8ce3bb6f9d/scratchpad/hdr/"
rows = [json.loads(l) for l in open(base + "batches/b02.jsonl") if l.strip()]

def split0(s):
    out, cur, depth, q = [], "", 0, None
    for ch in s:
        if q:
            cur += ch
            if ch == q: q = None
            continue
        if ch == '"':
            q = ch; cur += ch; continue
        if ch in "(<": depth += 1
        if ch in ")>": depth -= 1
        if ch == "," and depth == 0:
            out.append(cur); cur = ""
        else:
            cur += ch
    if cur.strip(): out.append(cur)
    return out

def clean(tok, convert=True):
    t = tok.strip()
    m = re.search(r"<([^>]*@[^>]*)>", t)
    addr = m.group(1) if m else None
    t = t.strip().strip("'").strip()
    t = re.sub(r"<[^>]*>", "", t)
    prev = None
    while prev != t:
        prev = t
        t = t.strip().strip("\"'").strip()
        if t.endswith("@ENRON"): t = t[:-6]
        if t.endswith(" (E-mail)"): t = t[:-9]
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return addr
    if convert and "," in t and "@" not in t:
        m2 = re.match(r"^([^,]+), ([^,]+?)(\s*\([^)]*\))?$", t)
        if m2:
            t = f"{m2.group(2)} {m2.group(1)}" + (m2.group(3) or "")
            t = re.sub(r"\s+", " ", t).strip()
    return t

def parse(line, convert=True):
    if not line.strip(): return []
    toks = split0(line)
    merged, i = [], 0
    while i < len(toks):
        a = toks[i]
        if i + 1 < len(toks) and "@" not in a and "<" not in a and "</O=" in toks[i+1]:
            merged.append(a + "," + toks[i+1]); i += 2
        else:
            merged.append(a); i += 1
    return [c for c in (clean(m, convert) for m in merged) if c]

def hv(r, key):
    for l in r["header_lines"]:
        if l.startswith(key + ":"):
            return l[len(key)+1:].strip()
    return ""

# decided sender / date per 1-based index; overrides for recipient list
S = {}
def s(n, sender, date, **kw): S[n] = dict(sender=sender, date=date, **kw)
s(1,"1-800 CONTACTS Information","2001-10-17")
s(2,"Paul Bristow","2000-08-03")
s(3,"Ronald Carroll","2001-03-16")
s(4,"Exchange Information","2002-03-13")
s(5,"J. Miguel Villas-Boas","2000-02-11")
s(6,"Don Schultz","2001-06-06")
s(7,"Chris Stokley","2001-06-14")
s(8,"Jeff Dasovich","2001-09-17")
s(9,"SCS_2","2002-01-31",unsure=["recipient"],note="X-To is only an undisclosed-recipient placeholder and there is no To line.")
s(10,"Jeff Dasovich","2001-04-17")
s(11,"VKaminski@aol.com","2001-06-07",unsure=["recipient"],note="X-To is garbled ('kamins@enron.com <v>').")
s(12,"Lisa Gang","2002-04-05")
s(13,"Rick Dietz","2002-02-15")
s(14,"Dan J Hyvl","2001-05-07")
s(15,"Colin Tonks","2001-06-06")
s(16,"Jim Schwieger","2001-11-15")
s(17,"John Arnold","2001-11-29")
s(18,"Mark Taylor","2001-01-31")
s(19,"market_relations@nyiso.com","2001-11-21")
s(20,"Doctor Dictionary","2002-03-27")
s(21,"no.address@enron.com","2001-06-27",unsure=["sender"],note="X-From is empty ('@ENRON'); used the From address; no recipient anywhere.")
s(22,"Breaking News","2001-11-20")
s(23,"Tracy Cummins","2002-02-06")
s(24,"MIR_ir-news","2002-01-29")
s(25,"Barbara Hanlon","2001-02-15")
s(26,"Stanley Horton","2001-11-07")
s(27,"Louis Dicarlo","2002-02-26")
s(28,"Mark - ECT Legal Taylor","1999-09-16",unsure=["sender"],note="X-From is a garbled display name ('Mark - ECT Legal Taylor').")
s(29,"The Power Marketing Association","2002-01-24")
s(30,"Tana Jones","2000-09-07")
s(31,"Drew Fossum","2000-11-28")
s(32,"Debra Perlingiere","2000-04-25")
s(33,"soblander@carrfut.com","2001-10-22")
s(34,"Exchange System Administrator","2002-03-04")
s(35,"Ariel.Sandin@mpa01.bus.utexas.edu","2001-10-17")
s(36,"Luke Eleftheriou","2001-09-25")
s(37,"Equity Alert Center","2002-01-17")
s(38,"Debra Perlingiere","2001-09-24")
s(39,"CGoering@nyiso.com","2001-07-23")
s(40,"Vince J Kaminski","2001-10-25")
s(41,"Sarita K Jain","2001-11-19")
s(42,"Kay Mann","2001-03-29")
s(43,"navigator@nisource.com","2001-10-08")
s(44,"Rosalee Fleming","2001-02-28")
s(45,"The Power Marketing Association","2001-04-04")
s(46,"Tom Skilling","2001-04-18")
s(47,"GISB1@aol.com","2000-12-12")
s(48,"Sara Shackleton","2002-03-04")
s(49,"navigator@nisource.com","2001-10-15")
s(50,"Palm Inc. Team","2001-11-14")
s(51,"Kay Mann","2001-05-16")
s(52,"Commissioner.COM","2001-11-24")
s(53,"Carol St Clair","2000-06-01")
s(54,"emaildelivery@businesswire.com","2002-01-28")
s(55,"Amit Walia","2000-03-13",unsure=["recipient"],note="X-To is 'Steven J Kean@EES' with no To line; dropped the @EES suffix.",rec_override="Steven J Kean")
s(56,"Sara Shackleton","1999-07-12")
s(57,"Betty Tauzier","2001-11-27")
s(58,"Dee Svatos","2001-09-20")
s(59,"Enron Announcements","2000-11-17")
s(60,"owner-nyiso_tech_exchange@lists.thebiz.net","2001-04-18")
s(61,"Customer Service10","2001-12-13")
s(62,"Rob Walls Jr.","2001-06-07")
s(63,"navigator@nisource.com","2001-10-05")
s(64,"Janice R Moore","2000-12-05")
s(65,"Chonawee Supatgiat","2002-01-08")
s(66,"V. John White","2001-07-16")
s(67,"Pedro Martinez","2001-04-16")
s(68,"exchangeinfo@nymex.com","2000-10-12")
s(69,"Kase & Co.","2002-03-05")
s(70,"Aretha A Hyman - KC-7","2002-01-24",unsure=["sender"],note="X-From 'Hyman, Aretha A - KC-7' has a suffix after the first name; Business Fax and E-mail entries kept distinct.")
s(71,"Hunter S Shively","2000-08-08")
s(72,"Tina Rode","2001-11-15")
s(73,"Sandra F Brawner","2001-03-29")
s(74,"Louis Dicarlo","2002-03-01")
s(75,"Mike Gunn","2001-11-16")
s(76,"Pete Davis","2002-01-09")
s(77,"Jeff Dasovich","2000-11-20")
s(78,"Exchange System Administrator","2002-01-22")
s(79,"BROWN_MARY_JO@LILLY.COM","2001-10-24")
s(80,"exchangeinfo@nymex.com","2000-10-04")
s(81,"Richard Costigan","2001-05-23")
s(82,"Dennis Vegas","2001-11-26")
s(83,"MDay","2001-03-26",unsure=["additional_recipients"],note="Quoted display names contain commas and role text (e.g. 'Jim Steffes, Enron'); kept as written.",noconv=True)
s(84,"more","2000-07-10")
s(85,"AWagner@kayescholer.COM","2001-11-27")
s(86,"Election Integrity 2000","2000-11-21")
s(87,"Karen Denne","2001-10-26")
s(88,"Susan M. Scott","2002-02-04")
s(89,"navigator@nisource.com","2001-10-26")
s(90,"Diana Scholtes","2001-08-22")

out, nunsure = [], 0
for i, r in enumerate(rows, 1):
    d = S[i]
    conv = not d.get("noconv")
    to = parse(hv(r, "X-To"), conv)
    cc = parse(hv(r, "X-cc"), conv)
    if "rec_override" in d: to = [d["rec_override"]]
    rec = to[0] if to else None
    seen, add = set(), []
    if rec: seen.add(rec)
    for n in to[1:] + cc:
        if n not in seen:
            seen.add(n); add.append(n)
    u = d.get("unsure", [])
    nunsure += bool(u)
    o = {"doc_id": r["doc_id"], "sender": d["sender"], "recipient": rec,
         "additional_recipients": add, "communication_date": d["date"], "unsure": u}
    if d.get("note"): o["note"] = d["note"]
    out.append(o)
with open(base + "passb/b02.jsonl", "w") as f:
    for o in out: f.write(json.dumps(o, ensure_ascii=False) + "\n")
print(len(out), nunsure)
for i, o in enumerate(out, 1):
    a = o["additional_recipients"]
    print(i, o["sender"], "|", o["recipient"], "|", len(a), a[:4], a[-2:] if len(a) > 4 else "", o["communication_date"])
