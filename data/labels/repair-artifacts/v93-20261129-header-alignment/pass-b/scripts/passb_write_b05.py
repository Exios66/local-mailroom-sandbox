import json
OUT="/private/tmp/claude-501/-Users-luciusjmorningstar-Downloads-local-mailroom-sandbox/7c5ce181-477e-41c1-a2f0-7d8ce3bb6f9d/scratchpad/hdr/passb/b05.jsonl"
def L(s): return [x.strip() for x in s.split("|") if x.strip()]
R=[]
def add(i,s,r,a,d,u=None,n=""):
    R.append(dict(doc_id="DOC-"+i,sender=s,recipient=r,additional_recipients=a,communication_date=d,unsure=u or [],**({"note":n} if n else {})))

add("58b23ffd74bbc3c8","The Power Marketing Association","vkamins@enron.com",[],"2002-01-27")
add("b8e709c7c2688310","Luiz Maurer","Richard Shapiro",["James D. Steffes"],"2001-09-26")
add("88a5fa438f9c5385","GISB1@aol.com","isb@aol.com",["ISB4@aol.com"],"2001-06-06")
add("19f8e92b0b64146f","Peter Keohane","Justin Boyd",L("Lara Fields|Rob Milnthorp|William S Bradford|Mark Taylor"),"2000-09-25")
add("ba999ba34c85dd61","Rhonda Russell",None,[],"2000-12-13")
add("03a0ffeaeea17327","David Shine","Scott Neal (ENE)",[],"2001-11-19")
add("906df7a74b0dbd7e","Masayuki Fujita","vkamins@enron.com",["Eugenio Perez"],"2000-03-31")
add("5cef7d1205cc37d5","Amazon.com","lavorato@enron.com",[],"2001-11-12")
add("b65d0428ce4fbd10","Michael Bridges","Susan Bailey",["Louis Dicarlo"],"2002-03-08")
add("4ab9849c81c7cdda","WChiume@nyiso.com","market_relations@nyiso.com",L("mfazio@keyspanenergy.com|gbfreeland@nyseg.com|giulica@selectenergy.com|grifoj@coned.com|johnsonn@rge.com|Anping_liu@dps.state.ny.us|ljp@nyserda.org|esachs@keyspanenergy.com|jsawberg@mta.org|Jim.smithIII@nypa.gov|Maria.zazzera@nypa.gov|Gary.Keevill@enron.com|Carl.Liggio@orionpower.com|wjackson@lipa.state.ny.us|john_little@rmiinc.com|Mark.Petro@Mirant.Com|Bill_Fenerty@fpl.com|jsadowski@sel.com|bayankerj@NiagaraMohawk.com|patrick_callahan@rge.com|dalyb@coned.com|deaka@coned.com|Chris.DeGraffenried@nypa.gov|bkhawley@nyseg.com|birrgang@keyspanenergy.com|cjk@nyserda.org|mlewis@cenhud.com|smcdowell@cenhud.com|mjpurtell@nyseg.com|bnolan@nerc.com|ko2@nyserda.org|david.shaffer@bcnys.org|tom.schirling@nypa.gov|dspy@keyspanenergy.com|jmt@mailgate.nyserda.org|UrbanoL@coned.com|pvelcenbach@keyspanenergy.com"),"2001-09-05")
add("95a872ee4ff237d5","Audrey Robertson","Kimberly Watson",[],"2002-03-01")
add("41a1bfb174ee54fd","market_relations@nyiso.com","Benjamin Rogers",[],"2002-02-27")
add("edbb5091cf93e3e5","Laurence E Stuart","Michelle Cash",["ksulliv@enron.com","Sharon Butcher","Robert C. Williams","J Richard Hammett"],"2001-10-18")
add("a6ad59839a776448","jwillis@wafs.com","klay@enron.com",["jwillis@wafs.com"],"2002-01-30")
add("843f0392e55ad6f8","Tina Leavy","rda2c@unix.mail.virginia.edu",L("Bandrews257@aol.com|MBock@kgo.csc.com|maanbr@hotmail.com|KCARRLCSW@AOL.COM|sweetie05291983@msn.com|Kravenoriole5610@msn.com|MDOCKENS79@MSN.COM|NNCYMorgan@msn.com|M011602@YAHOO.COM|apdiving@aol.com|resqdisp@yahoo.com|cardiac696@aol.com|jhyatt@msn.com|Kevin Hyatt|ntisti95@aol.com|ellen@pwarc.org|Leavylaw@aol.com|Leavys@msn.com|tammy_Leavy@msn.com|Jsay251425@aol.com|medic_99us@yahoo.com|belmontrm2@juno.com|QuackEMT621@aol.com|MMurray538@aol.com|Ts671@aol.com|gprial@yahoo.com"),"2002-02-04",[],"No To line; recipients taken from X-To.")
add("6b05c4897ed9cf27","Nia Mansell","vkamins@enron.com",[],"2000-11-03")
add("8ad725236890083e","Victor Lamadrid","Robert Superty",L("Chuck Ames|Sandra F. Brawner|Chris Germany|Scott Goodell|John Hodge|Peter F. Keavey|Brad Mckay|Jonathan Mckay|Scott Neal|Susan W. Pereira|Vladi Pimenov|Andrea Ring|Leonidas Savvas|Maureen Smith|Craig Taylor|Judy Townsend|Victoria Versen|Frank Vickers"),"2001-12-13")
add("d835602ca19b37cb","wsx@wsex.com","lcampbel@enron.com",[],"2001-09-03")
add("0a33b71f6c78cd48","emaildelivery@businesswire.com","TX-INDUSTRIAL-INFO-RES@businesswire.com",[],"2002-01-08")
add("a9547bf1b17f686d","Shirley Crenshaw","nfo@iaccgh.com",[],"2001-06-06")
add("4e56f772d524639c","Enron Announcements","All XMS Users",[],"2001-07-01")
add("f49b5cc25d9cb557","owner-nyiso_tech_exchange@lists.thebiz.net","marketrelations@nyiso.com",[],"2001-05-08")
add("d3d85dc1b1514bec","Marcus Nettelton","David Portz",["Marie Heard","Doug Gilbert-smith","Mike Curry","Carol St. Clair","Elizabeth Sager"],"2001-11-30")
add("0bc37278e748e894","George Delcanto","Jeffrey A. Shankman",["Larry Lawyer","George Del Canto","Ray Carter"],"2001-08-24")
add("12fe0e363cf56ade","Robert Benningfield","Lynn Blair",["Robert Benningfield"],"2001-10-16")
dasov="Angela Schwarz|Beverly Aden|Bill Votaw|Brenda Barreda|Carol Moffett|Cathy Corbin|Chris H Foster|Christina Liscano|Christopher F Calger|Craig H Sutter|Dan Leff|Debora Whitehead|Dennis Benevides|Don Black|Dorothy Youngblood|Douglas Huth|Edward Sacks|Eric Melvin|Erika Dupre|Evan Hughes|Fran Deltoro|Frank W Vickers|Gayle W Muench|Ginger Dernehl|Gordon Savage|Harold G Buchanan|Harry Kingerski|Iris Waser|James D Steffes|James W Lewis|James Wright|Jeff Messina|Jeremy Blachman|Jess Hewitt|Joe Hartsoe|Karen Denne|Kathy Bass|Kathy Dodgen|Ken Gustafson|Kevin Hughes|Leasa Lopez|Leticia Botello|Mark S Muller|Marsha Suggs|Marty Sunde|Meredith M Eggleston|Michael Etringer|Michael Mann|Michelle D Cisneros|%s|mpalmer@enron.com|Neil Bresnan|Neil Hong|Paul Kaufman|Paula Warren|Richard L Zdunkewicz|Richard Leibert|Richard Shapiro|Rita Hennessy|Robert Badeer|Roger Yang|Rosalinda Tijerina|Sandra McCubbin|Sarah Novosel|Scott Gahn|Scott Stoness|Sharon Dick|skean@enron.com|Susan J Mara|Tanya Leslie|Tasha Lair|Ted Murphy|Terri Greenlee|Tim Belden|Tony Spruiell|Vicki Sharp|Vladimir Gorny|Wanda Curry|William S Bradford|Kathryn Corbally|Jubran Whalan|triley@enron.com|Richard B Sanders|Robert C Williams|Greg Wolfe|Dirk vanUlden|Steve Walker"
# doc 26: Mike M Smith placed before mpalmer; doc 54 lacks him and adds tail
d26=L(dasov%"Mike M Smith"); d26.remove("mpalmer@enron.com"); d26.insert(d26.index("Mike M Smith")+1,"mpalmer@enron.com")
add("1540302bc036f714","Jeff Dasovich","Alan Comnes",d26,"2001-01-31",[],"James Wright listed twice in X-To; kept once.")
d54=L(dasov.replace("|%s","")); 
d54+= ["Jennifer Rudolph","Martin Wenzel","Douglas Condon","wgang@enron.com","Scott Govenar","Hedy Govenar","jklauber@llgm.com"]
add("8c312283e2533866","Jeff Dasovich","Alan Comnes",d54,"2001-02-21",[],"James Wright listed twice in X-To; kept once.")
add("99ace2ff576c3063","Kevin M. Presto","Tamara Jae Black",[],"2002-01-02")
add("eaabf08bbd6514eb","Chris Broussard","Clint Carlin",["Hunter S. Shively"],"2001-11-27")
add("065e1dae8e5c5b86","Amazon.com","lcampbel@enron.com",[],"2001-05-21")
add("aff14c55ba2c4d16","Chris Walker","Timothy Coffing",["Holden Salisbury"],"2001-10-25")
add("31ffa4f7f79eb5de","fatimapr@softcom.ca","Your Solution Against Terrorism",[],"2001-10-26")
add("b7c74eb61837f4ac","Cheryl Nelson","Aneela Charania",["Sara Shackleton","Sheila Glover","Theresa T Brogan","Selena Gonzalez"],"2001-03-22")
add("aceaa7d2be804c51","Muriel McFarling","alan.quaintance@enron.com",L("angela.davis@enron.com|annmarie.tiller@enron.com|aroberts@wilmingtontrust.com|Bill.bowes@enron.com|brenda.l.funk@enron.com|brent.vasconcellos@enron.com|charles.delacey@enron.com|gareth.bahlmann@enron.com|gina.karathanos@enron.com|Jlawler@wilmingtontrust.com|kenton@rlf.com|lkao@mayerbrown.com|mark.wolf@us.cibc.com|Mercedes.arango@us.cibc.com|mniebruegge@mayerbrown.com|sara.shackleton@enron.com|schottla@us.cibc.com|Tamullen@prickett.com|tellwood@mayerbrown.com|trushar.patel@enron.com|David Barbour|Tom Popplewell|Muriel McFarling"),"2000-11-19")
add("cf33df0934b38188","Fare Watcher","Matt Smith",[],"2001-11-17")
add("b8d90997f6f4d17a","Performance Evaluation Process (PEP)","Andy Zipper",[],"2001-05-25")
add("86a73d5624150dc3","Reagan Rorschach","Kay Mann",[],"2001-05-16")
add("794636f91fbdb589","Jeff Dasovich","9069876@skytel.com",[],"2001-04-24")
add("a7d76cec54e46f1f","Charry and Steve","Leng Wang",["Jeff_Dasovich@enron.com","Joel Lising"],"2001-02-08")
add("0cd50778765b2ffc","Angel Esguerra","Miguel Gaffud",["James Derrick Jr.","Wilma Mendiola","cmiswcc@hoi.com.ph","pyu@hoi.com.ph","Mariella Mahan","Steve Jernigan","Frank Wilson","jmgc3@hoi.com.ph","Mario Macam"],"2001-10-29")
k="""A. Benoit|A. D. Koen|Alastair J. Muir-Taylor|Allen A. Wicke|Amir Arif|Andrew Oram|Arun Jayaram|Babak Somekh|Barbara Kyse|Barry Kupferberg|Barry L. Morris|Blake Wright|Bob Henderson|Bob Zorich|Bobby Poirrier|Brad Cink|Bruce E. Schwartz|Bryan Bulawa|cdar - mcgriff|Chad Weiss|Charles D. Mitchell|Charles H. Prioleau|Charles Wyman|Chet Kapoor|Chiun Ng|Chris Meng|Chris Sorrells|Christian Getz|Christine C. Collins|Christine M. Macan|Chuck Orrico|Chuck Smyth|Clint Smith|D. Brad Dunn|D. Stephen Slack|Dan Simkowitz|Daniel M. Houser|David C. Bradshaw|David Duong|David Garcia|David L. Bole|David Lumpkins|David Nordin|David Smoot|David W. Silverstein|Dean Graves|Dennis Dowden|Edward N. Henderson|Ellen Fowler|Eric Johnson|Eric Thode - Enron|Erik Dybesland|Frank Pici|Frank Stabler|Gary Roush|Giffen Weinmann|Gregg Smalley|Gregory Bopp|Gregory L. Miner|Hank Still|Harva Dockery|Helen Calvelli|J. Robert Chambers|James Grace Jr.|James H. Guild|James Mercurio|James R. Allred|James Sherrill|James V. Ducote|Jamie Chumchal|Janice Herndon - Abraxas|Jaymie Moran|Jeff K.|Jeff M. Montag|JEFF MOBLEY|Jeffrey B. Sherrick|Jeffrey W. Hamilton|Jennifer Shi|Jennifer Stephenson|Jere C. Overdyke Jr.|Jerome R. Baier|Jesus G. Melendrez|Jill E. Unferth|Jim Fitzpatrick|Jim Gregory - Spraberry|Jim Hansen|Jim Parkman|Jim Westerman|Jim Westmoreland|Jo A. Tamalis|John F. Addeo|John J. Dougherty|John M. Selser|John M. White|John Myers|John R. House|John Roberts|John S. Herold|John Warner|Joseph D. Fashano|Joseph Henry|Joseph L. Morea|Joseph P. Lattanzi|Journal of Petroleum Technology|JUNE GIROUX|Kate Skol|Katherine Rice|Kathryn L. Payne|Keith Petersen|Kelly Krenger|Ken Kresch|Kenneth H. Beer|Kenneth O. Miller|Kent Graham|Kevin S. McCarthy|Kris Grosshans|Lance W. Schuler|Lannessa Randall|Larry Benedetto|Larry R. Baldwin|Letti Prieto|Lon McCain|LORI ANN PRICE|LuAnn Austin|Lue Gates|Marion Leman|Mark E. Haedicke|Mark Kellstrom|Martin T. Snyder|mhar - mcgriff|Michael Isakov|Michael J. Laskowski|Michael Janson|MICHAEL P. AMES|Michael P. Friezo|Michael P. Irvin|Michael R. Jamieson|Mickey Appel|Mike Bock|Mildred Massey|Nate Kehm|NEWTON W. WILSON III (TREY)|Oscar K. Brown|Osmar Abib|Pamela Guardo|Patrick McGeever|Patrick Seale|Paul Leibman|Paul R. Ferretti|Paul Tice|Phil Pace|Philip J. Kehl|Randall & Dewey, Inc.|Randy Hale|Raymond Kennedy|Raymond M. Bowen Jr.|Rebecca Prothro|Revell Horsey|Richard B. Buy|Richard D. Griffis|Richard Kauffman|Richard Lewis|Rinaldo Zangirolami|Robert A. Odd|ROBERT J. CUNNINGHAM|Robert Morris|Robin Starrett - Bridge|Rodney D. Kubicek|Ron Ormand|Ronald L. Dierker|Rosie Castillo|Ross Payne|Sean Mitchell|Shannon L. Nome|soh@sunamerica.com|Stephen Kuntz|Steve Croxson|STEVE HORN|Steve Shapiro|Steven M. Trauber|Steven Schweitzer|Steven Tholen|T. Frank Murphy|Talbot Theiss|Thomas E. Hassen|Thomas W. Regan|Tim Hutfilz|Tim Proffitt|Tom Hughes|Tom Petrie|Tom Whayne|Townes G. Pressler Jr.|Tracy A. Todaro|Tracy D. Locke|Tyler Dann|Vince Cubbage|W. J. van de Wiel|Walter Mooney|Walter Stuart III|William A. Featherston"""
add("b0f883d644eef7d8","Kimm Cashiola","A. Benoit",L(k)[1:],"2001-03-09",["additional_recipients"],"Barry Kupferberg appears twice, as '(E-mail 2)' and '(E-mail)'; stripped and kept once.")
add("c41e2ef14e1d64d3","Debra Perlingiere","Russell Diamond",[],"2000-10-31")
add("f7af031d61f7d7f5","rrdvl@hotbot.com","mekoq@aol.com",[],"2001-05-24")
add("e09e1d8060578606","navigator@nisource.com","navigator@nisource.com",[],"2001-10-04")
add("9bd47f702666c967","emaildelivery@businesswire.com","TX-INDUSTRIAL-INFO-RES@businesswire.com",[],"2002-01-09")
add("1cafe9cdf8aeecc0","Marcie Milner","Paul Kaufman",["Mary Hain","Bob Hansen","Roger Yang","Mona L Petrochko","Jeff Dasovich","Bruno Gaillard","Susan_J_Mara@enron.com","Kim Ward","Chris H Foster","Paul Choi"],"2000-09-01")
add("2cde0c6d0c70b02b","David Portz","Elizabeth Sager",[],"2000-12-06")
add("616cf38cbd9e228b","Rebecca Watkins","Nate Alvord",L("Ben Erwin|Finney Attasseril|Corbin Barnes|Frank Bay|Bradford Brooks|Katherine Chisley|Sebastian Corbacho|Zeina El-Azzi|Suzette Emmons|Shelly Friesenhahn|Alok Garg|Katherine Harper|Charles Harris|Michael Harris|Marc Hensel|Sheila Kahanek|Brian Kinsey|Melanie King|Micha Makowsky|Zachary McCarroll|Jennifer McClain|Mark McConnell|Samuel Pak|Alli Parent|Martin Sacchi|Brett Schulick|Ed Smida|Rockey Storie|Frank Vela|Rebecca Watkins|Brian Wood|Mark Solana|Randall Hicks|Elizabeth Peters|Crissy Collett|Kitty Dalio|Neel Broker"),"2001-07-18")
add("85895af90d6caf5e","Mary Fischer","Rebecca Rush (HOUSTONAS AS 582)",[],"2001-10-04",["recipient"],"To line is garbled; X-To has one person with a parenthetical.")
add("1cfafa390da877bc","ARSystem@mailman.enron.com","randall.l.gay@enron.com",[],"2000-12-13")
add("3ab61766974251fd","Diamond Surplus","alewis@ECT.ENRON.COM",[],"2002-01-15")
add("db203ac15614f83e","Steven Harris","TKS",["Kimberly Watson","Lorraine Lindberg","Michelle Lokay","Paul Y'barbo","Mark McConnell"],"2001-12-14")
add("ac40ab0b7d3320cc","Paul Goddard","Justin Rostant",["Justin Boyd","Mark Taylor","Rahil Jafry","Kal Shah"],"2001-04-06")
add("b06c9d4b11d98237","Emmye","Gerald.Nemec@enron.com",[],"2000-09-14")
add("8c312283e2533866x",None,None,[],None)  # placeholder removed below
R.pop()
# 54 was added earlier out of order; fix ordering by input order below
add("93afa20dfa469fec","Monika Causholli","James Bryja",["Karen E. Carter","Andrew R. Conner"],"2001-07-16")
add("dd9156cbd0759a07","Michelle Blaine","Richard B. Sanders",["Coralina Rivera"],"2001-10-27")
add("3a9d97e668c604df","Mary Cook","Sara Shackleton",["Maricela Trevino","Gordon McKillop","Joel Ephross"],"2001-05-11")
add("3c28a30ea1c2ef9b","Michael Reddy","Carin Nersesian",["Charles Yeung","clong@enron.com","John Shelk","Linda Robertson","Richard Shapiro","Sarah Novosel","Tom Briggs"],"2001-09-18")
add("a5d0bb1928413c7d","Wilson Montjoy","Kay.Mann@enron.com",[],"2001-05-15")
add("eee2fa2877a89187","Kathleen Carnahan","Kay Mann",[],"2001-05-25")
add("9377332c0bc5cd0c","Alumni List Manager","Anderson Alumni List - Alumni News",[],"2001-09-13")
add("fadf064c93036f68","Lance Schuler (Legal)","Lance Schuler (Legal)",["Richard B. Sanders","Andrew Edison","Twanda Sweet","Stephanie Truss"],"2001-10-24")
add("26bb8d178765865a","Gary A Hanks","Daren J Farmer",["Ami Chokshi"],"2000-04-28")
add("fba238a661fceff7","custserv@800-flowers.net","Tori Kuykendall",[],"2001-11-16")
# reorder to input order
inp=[json.loads(l)["doc_id"] for l in open("/private/tmp/claude-501/-Users-luciusjmorningstar-Downloads-local-mailroom-sandbox/7c5ce181-477e-41c1-a2f0-7d8ce3bb6f9d/scratchpad/hdr/batches/b05.jsonl")]
m={r["doc_id"]:r for r in R}
assert set(m)==set(inp) and len(m)==len(R)==len(inp), (len(R),len(inp),set(inp)-set(m),set(m)-set(inp))
with open(OUT,"w") as f:
    for d in inp:
        r=m[d]; r["additional_recipients"]=list(dict.fromkeys(r["additional_recipients"]))
        f.write(json.dumps(r,ensure_ascii=False)+"\n")
print(len(inp), sum(1 for r in R if r["unsure"]), len(m["DOC-b0f883d644eef7d8"]["additional_recipients"]))
