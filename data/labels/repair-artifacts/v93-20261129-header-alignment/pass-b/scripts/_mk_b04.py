import json,re,sys
base="/private/tmp/claude-501/-Users-luciusjmorningstar-Downloads-local-mailroom-sandbox/7c5ce181-477e-41c1-a2f0-7d8ce3bb6f9d/scratchpad/hdr/"
docs=[json.loads(l) for l in open(base+"batches/b04.jsonl") if l.strip()]
A="AUTO"
# idx: (sender, recipient, additional, date, unsure, note)
S={
1:("Dave Delainey- Chairman & CEO","All Enron Employees North America",[],"2001-09-06",[],""),
2:("navigator@nisource.com","navigator@nisource.com",[],"2001-06-08",[],""),
3:("Anita Dupont",A,None,"2001-10-29",[],""),
4:("flyfree@milespree.com","KWARD@ECT.ENRON.COM",[],"2001-12-22",[],""),
5:("Gerald Nemec","Eric Gillaspie",[],"2000-07-07",[],""),
6:("Nikita Varma","Nikita Varma",[],"2001-06-07",[],""),
7:("Cysive","Kenneth Lay",[],"2001-12-07",[],""),
8:("Mindspring E-Mail","jeff.shankman@enron.com",[],"2000-09-29",[],""),
9:("Lana Belnoske","Nesa Members",[],"2000-11-08",[],""),
10:("Direct TV","Don Baughman Jr.",[],"2001-12-28",[],""),
11:("Lwsp1@aol.com",A,None,"2000-10-04",[],"X-To has taylor&dunham@counselconnect.com where To has dunham@; used X-To as written."),
12:("Teresa Knight",None,["Staff"],"2001-09-18",[],""),
13:("Hunter S Shively","Richard Tomaski",[],"2000-07-14",[],""),
14:("Darron C Giron","cgiron@mindspring.com",["smmayers@home.com","kwpope@pdq.net"],"2001-04-30",[],""),
15:("James_Pelland@Dell.com",A,None,"2001-10-22",[],""),
16:("David Steiner","Portland West Desk",[],"2001-05-30",[],""),
17:("Jeff Dasovich","James D Steffes",["Harry Kingerski","Paul Kaufman","Susan J Mara","Bev Hansen, Enron lobbyist","Hedy Govenar, Enron Sacto lobbyist","Scott Govenar, Enron lobbyist","Jim Steffes, Enron"],"2001-07-17",["additional_recipients"],"Quoted cc display names contain commas; duplicate Harry Kingerski dropped."),
18:("Grace Rodriguez",A,None,"2001-05-03",[],""),
19:("zombiwoman@mail.com","0889@netscape.com",[],"2002-02-05",[],""),
20:("aarbisser@kayescholer.com",A,None,"2001-08-28",[],"No To line; adanker@kayescholer.com listed twice, deduped."),
21:("Jane Wilhite",A,None,"2001-11-15",["additional_recipients"],"Parenthetical in Williams, Jason R (Credit) placed after the flipped name."),
22:("Jeff Dasovich","Paul Kaufman",[],"2001-01-09",[],""),
23:("Nikita Varma","Nikita Varma",[],"2001-05-22",[],""),
24:("The Power Marketing Association","Michelle Lokay",[],"2002-02-05",[],""),
25:("Jeffrey Keeler",A,None,"2000-03-24",[],""),
26:("bobby_ha311000@prontomail.com","102722.350@compuserve.com",A,"2002-01-23",[],"Recipients are in X-cc."),
27:("GoPBI.com Storm Warning Center","GoPBI.com Storm Warning Center",[],"2001-11-27",[],""),
28:("ravant4@excite.com","tlokey@enron.com",[],"2001-12-28",[],""),
29:("Justin Boyd","GILBERGD@sullcrom.com",["Mark Taylor"],"2000-10-24",[],"X-To reads 'GILBERGD@sullcrom.com @ ENRON'."),
30:("Mary Solmonson","Sally Beck",[],"2001-01-18",[],""),
31:("Chris Dorland","kdorland@titanelectric.com",[],"2000-04-03",[],""),
32:("qkerr","Shirley.Crenshaw@enron.com",["Vince.J.Kaminski@enron.com","Grant.Masson@enron.com","Alex.Huang@enron.com"],"2000-08-17",[],""),
33:("Susan Bailey",A,None,"2002-03-08",[],""),
34:("Exchange Information","Exchange Information",[],"2002-02-15",[],""),
35:("exchangeinfo@nymex.com","tana.jones@enron.com",[],"2000-11-20",[],""),
36:("Dawne Davis",A,None,"2001-06-06",[],""),
37:("Louis Dicarlo","Sara Shackleton",["Susan Bailey","Maria Garza"],"2002-03-12",[],""),
38:("Bill D Hare",A,None,"2001-04-24",[],""),
39:("Chris Germany","Trogg522@aol.com",[],"2000-08-08",[],""),
40:("Joseph Alamo",A,None,"2001-10-23",[],""),
41:("Tracy Ngo",A,None,"2001-09-21",["additional_recipients"],"Parentheticals in Williams, Jason R (Credit) and Ward, Kim S (Houston) placed after the flipped name."),
42:("Frank A. Wolak","vkamins@enron.com",[],"2000-11-12",[],""),
43:("Nichole Karaca",None,[],"2001-10-12",["recipient"],"X-To is only the placeholder undisclosed-recipients:;"),
44:("Dennis Ray","Vince.J.Kaminski@enron.com",[],"2001-04-16",[],""),
45:("Stanley Horton","Caron.Horton",[],"2001-05-04",[],"X-To display name is 'Caron.Horton' with address Caron.Horton@Trinity.edu."),
46:("Michael Garberding",A,None,"2001-01-15",[],""),
47:("Scott Stoness","Tamara Johnson",["Jeff Dasovich"],"2001-01-22",[],""),
48:("Jackie Gallagher",A,None,"2001-03-16",[],""),
49:("Scott Neal","sneal12@mindspring.com",[],"2000-09-14",[],""),
50:("Sue Nord",A,None,"2000-12-18",[],""),
51:("bokra2@mindspring.com","klay@enron.com",[],"2002-01-30",[],""),
52:("Sheridan Titman","Vince.J.Kaminski@enron.com",["Shirley.Crenshaw@enron.com"],"2001-03-28",[],""),
53:("Daniel Casse","skean@enron.com",["mpalmer@enron.com","rshapiro@enron.com"],"2001-01-23",[],""),
54:("Linda Kao","Jeff Skilling",["Mark Palmer"],"2001-06-20",[],""),
55:("jennifer.l.muse@us.andersen.com","donald.wayne.vinson@enron.com",["stacey.w.white@enron.com","jennifer.h.staton@us.andersen.com","mark.m.meador@us.andersen.com"],"2001-06-26",[],""),
56:("Lynn Blair","Audrey Robertson",[],"2001-09-19",[],""),
57:("Paul E. Parrish",A,None,"2001-11-27",[],""),
58:("Steven J Kean","Maureen McVicker",[],"2001-02-20",[],""),
59:("John Lavorato","Stacey White",[],"2001-02-08",["additional_recipients"],"X-To repeats Stacey White twice; second entry dropped as duplicate."),
60:("exchangeinfo@nymex.com","mark.taylor@enron.com",[],"2000-11-17",[],""),
61:("Alan Mitchell","Jeff.Skilling@enron.com",[],"2000-12-13",[],""),
62:("Delta Air Lines","Matt Motley",[],"2002-02-27",[],""),
63:("1-800 CONTACTS Information","lcampbel@enron.com",[],"2001-10-26",[],""),
64:("GISB1@aol.com","Gisb@aol.com",["GISB4@aol.com","Hoffson@aol.com","jmcostan@mwbb.com"],"2000-02-21",[],""),
65:("Rogelio Lopez Velarde",None,[],"2001-05-29",["recipient"],"X-To is an undisclosed-recipient placeholder."),
66:("Public Relations","All Enron Worldwide",[],"2001-10-16",[],""),
67:("Eric Bass","Chance Rabon",[],"2001-02-27",[],""),
68:("Luke Eleftheriou",A,None,"2001-10-14",[],"No To line."),
69:("Susan Scott","sscott5@enron.com",[],"2002-01-31",[],""),
70:("exchangeinfo@nymex.com","tana.jones@enron.com",[],"2001-03-21",[],""),
71:("Fare Watcher","Matt Smith",[],"2001-11-10",[],""),
72:("promotions@sportingbetusa.com","Craig Dean",[],"2001-12-30",[],""),
73:("Chris Cobb","kay.mann@enron.com",["Peter J. Thompson"],"2000-11-15",[],""),
74:("Sandra R McNichols",A,None,"2000-12-11",[],""),
75:("Francis X. Diebold","Vince Kaminski",[],"2000-04-11",[],""),
76:("Mary Cook","jnaughto@cwt.com",["Sara Shackleton","Mark Taylor","Travis McCullough","Lisa Mellencamp"],"2000-09-22",[],""),
77:("Vladimir Gorny",A,None,"2000-12-29",[],""),
78:("Pete Davis",A,None,"2001-12-12",["additional_recipients"],"Pete Davis (the recipient) is also in X-cc; omitted from additional."),
79:("Debra Perlingiere","Darren Vanek",[],"2001-07-30",[],""),
80:("Susan Young","dan.lyons@enron.com",["heather.kroll@enron.com","kay.mann@enron.com","W. Cleland Dade"],"2000-09-27",[],""),
81:("Kay Mann","Sheila Tweed",[],"2000-06-16",[],""),
82:("TruOrange@aol.com","TruOrange@aol.com",[],"2000-10-23",[],""),
83:("market_relations@nyiso.com","market_relations@nyiso.com",[],"2001-09-18",[],""),
84:("Esmeralda Gonzalez",A,None,"2001-05-17",[],""),
85:("Exchange Information","Exchange Information",[],"2001-11-30",[],""),
86:("Ronald Carroll",A,None,"2001-10-25",[],""),
87:("exchangeinfo@nymex.com","tana.jones",[],"2001-06-07",[],"X-To display name is the lowercase 'tana.jones'."),
88:("Kathy Spradling",None,["cmiller@rice.edu","castro@rice.edu","spradlin@rice.edu"],"2001-01-11",["recipient"],"X-To is the placeholder '(Recipient list suppressed)'."),
89:("Exchange Information","Exchange Information",[],"2001-11-28",[],""),
90:("Outlook Migration Team",A,None,"2001-05-14",[],""),
}
def clean(e):
    e=e.strip()
    addr=None
    m=re.search(r'<([^<>]*)>',e)
    e2=re.sub(r'</O=[^>]*>','',e)
    e2=re.sub(r'<[^<>]*>','',e2).strip()
    if not e2 and m: e2=m.group(1).strip()
    e2=e2.strip().strip('"').strip("'").strip('"').strip()
    e2=re.sub(r'@ENRON$','',e2).strip()
    e2=re.sub(r'\s*\(E-mail\)$','',e2).strip()
    if ',' in e2:
        last,first=e2.split(',',1); first=first.strip(); last=last.strip()
        mm=re.match(r'^(.*?)\s*(\([^)]*\))$',first)
        e2=f"{mm.group(1)} {last} {mm.group(2)}" if mm else f"{first} {last}"
    return e2
def split(line):
    v=line.split(':',1)[1].strip() if ':' in line else ''
    toks=[t.strip() for t in v.split(',')] if v else []
    out=[];i=0
    while i<len(toks):
        t=toks[i]
        if i+1<len(toks) and '<' not in t and '@' not in t and '</O=' in toks[i+1]:
            out.append(t+', '+toks[i+1]); i+=2
        else: out.append(t); i+=1
    return [clean(x) for x in out if x]
def getl(d,p):
    for l in d['header_lines']:
        if l.startswith(p): return l
    return ''
def ncount(d,p):
    l=getl(d,p); v=l.split(':',1)[1].strip() if l else ''
    return len([x for x in v.split(',') if x.strip()])
res=[]
for i,d in enumerate(docs,1):
    s,r,a,dt,u,n=S[i]
    if r==A:
        xt=split(getl(d,'X-To:')); xc=split(getl(d,'X-cc:'))
        r=xt[0] if xt else None
        a=[]
        for x in xt[1:]+xc:
            if x!=r and x not in a: a.append(x)
        raw=ncount(d,'To:')+ncount(d,'Cc:')
        if raw!=len(xt)+len(xc): print("COUNT MISMATCH",i,raw,len(xt)+len(xc),file=sys.stderr)
    elif a==A:
        xt=split(getl(d,'X-To:')); xc=split(getl(d,'X-cc:'))
        a=[x for x in xt[1:]+xc if x!=r]
    res.append({"doc_id":d['doc_id'],"sender":s,"recipient":r,"additional_recipients":a,"communication_date":dt,"unsure":u,"note":n})
with open(base+"passb/b04.jsonl","w") as f:
    for r in res:
        if not r['note']: del r['note']
        f.write(json.dumps(r,ensure_ascii=False)+"\n")
print(len(res),sum(1 for r in res if r['unsure']))
for i in (3,15,18,20,21,25,33,36,38,40,41,48,50,57,68,77,84,86,74,78,26,11):
    r=res[i-1]; print(i,r['recipient'],len(r['additional_recipients']),r['additional_recipients'][:4],r['additional_recipients'][-2:])
