"""Find internships. Sources: two public GitHub lists (Simplify, vanshb03) for company names, then each
company's own public job-board API (Greenhouse, Ashby, Lever). Sends no personal data.
What it keeps comes from me/search.yaml.
python finder.py                    look for new roles now
python finder.py lookup "Figma"     which job board a company uses, for dream_companies in search.yaml
python finder.py posting <job id>   print a posting's text"""
import collections, concurrent.futures as cf, html, json, re, sys, time, urllib.error, urllib.request
from urllib.parse import urlparse
import yaml
import db
from answers import load
FEEDS = ["https://raw.githubusercontent.com/SimplifyJobs/Summer%s-Internships/dev/.github/scripts/listings.json",
         "https://raw.githubusercontent.com/vanshb03/Summer%s-Internships/dev/.github/scripts/listings.json"]
API = {"gh": "https://boards-api.greenhouse.io/v1/boards/%s/jobs", "ashby": "https://api.ashbyhq.com/posting-api/job-board/%s",
       "lever": "https://api.lever.co/v0/postings/%s?mode=json"}
STATES = "Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming"
ABBR = "AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC"
US = re.compile(rf"\b({STATES}|United States|USA|U\.S\.|NYC|San Francisco|Bay Area|Los Angeles|Boston|Chicago|Seattle|Austin|Denver|Atlanta|Miami|Philadelphia|Palo Alto|Mountain View|Menlo Park|Brooklyn|San Jose|San Diego|Dallas|Houston|Pittsburgh)\b|\b(US|SF|NY)\b|[,\s]({ABBR})\b")
FOREIGN = re.compile(r"\b(canada|toronto|vancouver|montreal|ontario|uk|united kingdom|london|edinburgh|ireland|dublin|germany|berlin|munich|france|paris|netherlands|amsterdam|spain|madrid|portugal|lisbon|poland|israel|india|bangalore|bengaluru|japan|tokyo|singapore|china|taiwan|korea|australia|new zealand|brazil|mexico|chile|peru|colombia|argentina|europe|emea|apac)\b", re.I)
INTERN = re.compile(r"\b(intern|interns|internship|internships|co-?op|summer analyst)\b", re.I)
GRADONLY = re.compile(r"\b(ph\.?d|mba|masters?|doctoral|postdoc|j\.?d\.?|graduate intern)\b", re.I)
ALWAYS_NO = re.compile(r"\b(high school|technician|skillbridge|therap\w*|driver|culinary|kitchen)\b", re.I)
W = lambda x: re.compile(rf"\b({x})\b", re.I)

def rules():
    """me/search.yaml plus data/paths.yaml, compiled. paths: a list of names from data/paths.yaml, or your own with match/core/not."""
    F = load(); S = F["search"]; lib = yaml.safe_load((db.HERE / "data" / "paths.yaml").read_text(encoding="utf-8")); mine = []
    for i, p in enumerate(S["paths"]):
        d = {**lib.get(p["name"], {}), **p}
        if not d.get("match"): sys.exit(f"search.yaml: '{p['name']}' is not in data/paths.yaml, so it needs its own match")
        mine.append(dict(name=p["name"], resume=p["resume"], points=max(4, 22 - 3 * i), match=W(d["match"]), core=W(d["core"]) if d.get("core") else None, no=W(d["not"]) if d.get("not") else None))
    chosen = {p["name"] for p in mine}
    return dict(F=F, S=S, D=F["d"], alt=F.get("alt"), paths=mine, others=[W(d["core"]) for n, d in lib.items() if n not in chosen and d.get("core")],
                exclude=W(S["exclude"]) if S.get("exclude") else None, cities=[re.compile(c.get("match") or r"\b" + re.escape(c["name"]) + r"\b", re.I) for c in F["d"]["cities"]],
                dream={(d["ats"], d["board"].lower()) for d in S.get("dream_companies") or []})

NAME = {"sonymusicentertainment": "Sony Music", "wmg": "Warner Music Group", "buckmason": "Buck Mason", "t2earlycareers": "Take-Two"}   # boards whose own name reads badly in a letter

def fetch(u, t=25):
    return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "internship-finder/0.1"}), timeout=t))
def text(h): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(h or ""))))[:9000]

def boards(R):
    b = {(d["ats"], d["board"]) for d in R["S"].get("dream_companies") or []} | {tuple(x) for x in json.loads((db.HERE / "data" / "extra_boards.json").read_text())}   # startups and studios not on the lists
    for f in FEEDS:
        try: rows = fetch(f % R["D"]["IY"], 90)
        except Exception as e: print("list not available:", f % R["D"]["IY"], e); continue
        for x in rows:
            p = urlparse(x["url"]); s = [i for i in p.path.split("/") if i]
            if "greenhouse.io" in p.netloc and s:
                m = re.search(r"[?&]for=([\w-]+)", x["url"]); g = m.group(1) if m else s[0]
                if re.fullmatch(r"[\w-]+", g) and g != "embed": b.add(("gh", g.lower()))
            elif p.netloc == "jobs.ashbyhq.com" and s and re.fullmatch(r"[\w.%-]+", s[0]): b.add(("ashby", s[0]))
            elif p.netloc == "jobs.lever.co" and s and re.fullmatch(r"[\w.-]+", s[0]): b.add(("lever", s[0]))
    return b

def listing(t):
    k, s = t
    for i in (0, 3):   # one retry: under load some boards time out
        time.sleep(i)
        try: d = fetch(API[k] % s); break
        except urllib.error.HTTPError as x:
            if x.code == 404: return None
        except Exception: pass
    else: return None
    if k == "gh": return [dict(ats=k, board=s, id=f"gh:{s}:{j['id']}", title=j["title"], loc=(j.get("location") or {}).get("name") or "", company=j.get("company_name") or s,
                               url=f"https://job-boards.greenhouse.io/embed/job_app?for={s}&token={j['id']}", posted=(j.get("first_published") or j.get("updated_at") or "")[:10], raw=str(j["id"])) for j in d["jobs"]]
    if k == "ashby": return [dict(ats=k, board=s, id=f"ashby:{s}:{j['id']}", title=j["title"], loc="; ".join([j.get("location") or ""] + [x.get("location", "") for x in j.get("secondaryLocations") or []]) + (" Remote" if j.get("isRemote") else ""),
                                  company=s.replace("-", " ").replace("%20", " ").title(), url=j["jobUrl"], posted=(j.get("publishedAt") or "")[:10], desc=j.get("descriptionPlain") or text(j.get("descriptionHtml"))) for j in d["jobs"]]
    return [dict(ats=k, board=s, id=f"lever:{s}:{j['id']}", title=j["text"], loc=(j.get("categories") or {}).get("location") or "", company=s.replace("-", " ").title(), url=j["hostedUrl"],
                 posted=time.strftime("%Y-%m-%d", time.gmtime((j.get("createdAt") or 0) / 1000)), desc=(j.get("descriptionPlain") or "") + " " + " ".join(text(x.get("content")) for x in j.get("lists") or [])) for j in d]

def title_ok(j, R):
    t, l = j["title"], j["loc"]; IY = str(R["D"]["IY"])
    if not INTERN.search(t): return "not an internship"
    if re.search(r"\b20[23]\d\b", t) and IY not in t: return "another year"
    if re.search(r"\b(spring|winter|fall|autumn|january|part[- ]time|off-?season)\b", t, re.I) and not re.search("summer", t, re.I): return "not summer"
    if FOREIGN.search(l + " " + t) and not re.search(rf"\b({STATES}|United States|USA|US)\b", l): return "outside the US"
    if ALWAYS_NO.search(t) or (R["D"]["undergrad"] and GRADONLY.search(t)) or (R["exclude"] and R["exclude"].search(t)): return "not a fit"
    if not US.search(l) and not re.search("remote", l, re.I): return "location unclear"
    hits = [p for p in R["paths"] if p["match"].search(t) and not (p["no"] and p["no"].search(t))]
    if not hits: return "not one of your paths"
    sure = [p for p in hits if p["core"] and p["core"].search(t)]
    if not sure and any(x.search(t) for x in R["others"]): return "belongs to a field you did not pick"
    j["path"] = (sure or hits)[0]; return None

def fits(d, D):
    """Does this posting's text allow this graduation date? True, False, or None when it doesn't say."""
    if not D["grad"]: return None
    Y = D["grad"][0]; ok = None
    if D["undergrad"]:
        senior = re.search(r"rising senior|(entering|going into) (your|their) (senior|final) year|(final|penultimate) year", d, re.I) and not re.search(r"sophomore|rising junior", d, re.I)
        if senior: ok = D["rising"] == "senior" or D["standing"] == "senior"
    if str(Y) in d: return ok if ok is not None else True
    for g in re.finditer(r"(graduat\w*|degree|class of|completion)[^.]{0,120}(20[23]\d)[^.]{0,60}", d, re.I):
        ys = [int(y) for y in re.findall(r"20[23]\d", g.group(0)) if int(y) >= D["IY"]]
        if not ys: continue
        if min(ys) <= Y <= max(ys) or (Y >= min(ys) and re.search(r"or later|and beyond|or after|20\d\d ?\+", g.group(0), re.I)) or (Y <= max(ys) and re.search(r"\b(by|before|no later than)\b", g.group(0), re.I)): return ok if ok is not None else True
        ok = False
    return ok

def desc_ok(d, R):
    """None: fine. "alt": fine, but only with the other graduation date in profile.yaml. Anything else is why it was skipped."""
    IY = R["D"]["IY"]
    if R["D"]["undergrad"] and re.search(r"(pursuing|enrolled in|currently in) (a|an|your|their)?\s?(ph\.?d|master|mba|graduate (degree|program))", d, re.I) and not re.search(r"bachelor|undergrad", d, re.I): return "wants graduate students"
    if re.search(rf"summer (of )?{IY - 1}", d, re.I) and str(IY) not in d: return "another year"
    if fits(d, R["D"]) is not False: return None
    if R["alt"]:
        from answers import for_alt
        if fits(d, for_alt(R["F"])["d"]) is not False: return "alt"
    return "asks for a different graduation date"

def priority(j, R):
    p = 50 + j["path"]["points"]
    if (j["ats"], j["board"].lower()) in R["dream"]: p += 100
    if any(c.search(j["loc"]) for c in R["cities"]): p += 25
    elif re.search("remote", j["loc"], re.I): p += 12 if R["S"].get("remote_ok", True) else -20
    elif R["S"].get("only_these_cities"): p -= 60
    if j["posted"] >= time.strftime("%Y-%m-%d", time.localtime(time.time() - 14 * 86400)): p += 15
    elif j["posted"] < time.strftime("%Y-%m-%d", time.localtime(time.time() - 120 * 86400)): p -= 20
    return p

def run():
    R = rules(); c = db.con(); why = collections.Counter(); keep = []; seen = set(); B = sorted(boards(R)); dead = 0; live = set()
    known = {r["id"] for r in c.execute("select id from jobs")}
    with cf.ThreadPoolExecutor(20) as ex:
        got = dict(zip(B, ex.map(listing, B))); miss = [k for k in B if got[k] is None]
        with cf.ThreadPoolExecutor(5) as slow: got.update(zip(miss, slow.map(listing, miss)))   # the job sites push back when asked too fast
        for k, r in got.items():
            if r is None: dead += 1; continue
            live.add((k[0], k[1].lower()))
            for j in r:
                seen.add(j["id"])
                w = title_ok(j, R)
                if w: why[w] += 1
                elif j["id"] not in known: keep.append(j)
        def detail(j):
            if j["ats"] == "gh":
                try: j["desc"] = text(fetch(f"{API['gh'] % j['board']}/{j['raw']}").get("content"))
                except Exception: j["desc"] = ""
            return j
        keep = list(ex.map(detail, keep))
    new = 0
    for j in keep:
        if c.execute("select 1 from jobs where lower(id)=lower(?)", (j["id"],)).fetchone(): continue   # same posting under another spelling of the board name
        w = desc_ok(j["desc"], R) or ""; late = w == "alt"; w = "" if late else w
        c.execute("insert or ignore into jobs(id,company,board,title,loc,url,ats,path,posted,added,priority,top34,status,reason,resume) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (j["id"], NAME.get(j["board"], j["company"].strip()), j["board"], j["title"].strip(), j["loc"].strip()[:120], j["url"], j["ats"], j["path"]["name"], j["posted"], db.now(), priority(j, R),
                   int((j["ats"], j["board"].lower()) in R["dream"]), "skipped" if w else "queued", w or "", j["path"]["resume"] + ("-alt" if late else "")))
        why[w or "KEPT"] += 1; new += not w
    if len(seen) > 5000:  # only when the sweep clearly worked
        for r in c.execute("select id,ats,board from jobs where status in ('queued','needs_you','error','ready')").fetchall():
            if r["id"] not in seen and (r["ats"], r["board"].lower()) in live:   # a site that didn't answer says nothing about its jobs
                c.execute("update jobs set status='skipped', reason='posting closed' where id=?", (r["id"],))
    db.put(c, "last_find", dict(at=db.now(), boards=len(B), dead=dead, postings=len(seen), new=new)); db.event(c, "", "find", dict(why)); c.commit()
    print(f"{len(B)} boards ({dead} unreachable), {len(seen)} postings, {new} new matches"); print(why.most_common())

def lookup(name):
    """Which board a company uses. Tries the usual spellings on all three sites."""
    w = re.findall(r"[a-z0-9]+", name.lower()); tries = list(dict.fromkeys(["".join(w), "-".join(w), w[0], "".join(w) + "hq", "".join(w) + "careers"])) if w else []
    hits = [(k, s, r) for k in API for s in tries for r in [listing((k, s))] if r]
    for k, s, r in hits: print(f"- {{ats: {k}, board: {s}}}   # {r[0]['company']}: {len(r)} openings, {sum(bool(INTERN.search(j['title'])) for j in r)} internships. Check the name is the right company.")
    if not hits: print(f"{name}: not on Greenhouse, Ashby or Lever under an obvious name. It probably uses another site, so apply there by hand.")

def posting(i):
    k, s, n = i.split(":", 2)
    if k == "gh": d = fetch(f"{API['gh'] % s}/{n}"); return f"{d['title']}\n{text(d.get('content'))}"
    return next((f"{j['title']}\n{j['desc'][:9000]}" for j in listing((k, s)) or [] if j["id"] == i), "That posting is closed.")

if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["lookup"]: [lookup(x) for x in a[1:]]
    elif a[:1] == ["posting"]: print(posting(a[1]))
    else: run()
