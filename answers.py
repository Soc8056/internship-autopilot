"""Turn one form question into an answer, using only what is in me/ (profile.yaml, bank.yaml, saved answers).
Returns (value, source). value None means: hold. source 'hold:<fact>' names what is missing. It never guesses."""
import copy, re, sys
from datetime import datetime
import yaml
from db import HERE, ME
sys.path.insert(0, str(HERE / "vendor" / "jobpilot"))
from agents.autofill_mapper import map_standard_field, normalize, _match_choice  # noqa: E402

GRAD = "asks for a different graduation date"
BOOL = {"consents_ok", "no_noncompete", "no_gov_ties", "no_company_ties", "relocate_ok", "over_18"}
STAND = ("freshman", "sophomore", "junior", "senior")
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()

def load():
    f = yaml.safe_load((ME / "profile.yaml").read_text(encoding="utf-8"))
    f["bank"] = yaml.safe_load((ME / "bank.yaml").read_text(encoding="utf-8")) or [] if (ME / "bank.yaml").exists() else []
    f["search"] = yaml.safe_load((ME / "search.yaml").read_text(encoding="utf-8"))
    f.setdefault("ask", {}); f.setdefault("alt", None); f.setdefault("guardrails", {"max_essays_per_app": 99})
    f["eeoc"] = {k: "Decline to answer" for k in ("gender", "race_ethnicity", "hispanic_latino", "veteran_status", "disability_status", "sexual_orientation", "transgender", "lgbtq")}
    f["preferences"] = {"sms_opt_in": False}
    import db   # what you typed into the dashboard wins over the file
    c = db.con(); f["ask"].update(db.get(c, "ask", {})); f["schedule"].update(db.get(c, "schedule", {})); c.close()
    return derive(f)

def when(t):
    """'May 2029' -> (2029, 5). 'Spring 2029' and 'Fall 2028' work too."""
    y = re.search(r"20\d\d", str(t or "")); w = str(t or "").lower()
    if not y: return None
    m = next((i + 1 for i, k in enumerate(MONTHS) if k in w), 5 if "spring" in w else 8 if "summer" in w else 12 if re.search("fall|winter|autumn", w) else 5)
    return int(y.group(0)), m

def derive(F):
    """Everything the rules need that follows from the profile: class year, what counts as your major, and so on."""
    e = F["education"][0]; g = when(F["ask"].get("grad_term")); IY = int(F["search"]["year"])
    d = dict(school=e["school"], grad=g, Y=str(g[0]) if g else "", IY=IY, home=f"{F['home']['city']}, {F['home']['state_full']}")
    d["back"] = bool(g) and g > (IY, 8)   # still a student after the internship summer
    left = g[0] - IY + (1 if g[1] >= 9 else 0) if g else None
    d["rising"] = F.get("rising") or {1: "senior", 2: "junior", 3: "sophomore"}.get(left)
    d["standing"] = str(F.get("class_standing") or "").strip().lower()
    d["undergrad"] = str(F.get("degree_level") or "bachelor").lower() in ("bachelor", "associate")
    d["deg"] = "associate" if str(F.get("degree_level")).lower() == "associate" else "bachelor"
    d["citizen"] = bool(re.search(r"citizen", str(F["work_authorization"].get("citizenship") or ""), re.I)) and not re.search(r"\b(non|not)\b", str(F["work_authorization"].get("citizenship")), re.I)
    d["cities"] = [c if isinstance(c, dict) else {"name": c} for c in F["search"].get("cities") or []]
    F["d"] = d; return F

def for_alt(F):
    """Same facts with the other graduation date in profile.yaml (alt), for jobs that need it. Only exists if both dates are really possible."""
    F = copy.deepcopy(F); a = F["alt"]; F["ask"]["grad_term"] = a["grad_term"]; F["education"][0]["end_year"] = when(a["grad_term"])[0]
    if a.get("class_standing"): F["class_standing"] = a["class_standing"]
    F["rising"] = a.get("rising"); return derive(F)

R = lambda p, s: re.search(p, s, re.I)
CHOICE = {"radio", "checkbox", "select", "aria_select", "select-one", "select-multiple"}

def pick(opts, *pats):
    for p in pats:
        for o in opts:
            if R(p, o): return o
    return None

def day(v, label, ftype):
    """May 24, 2027 in the format the form asks for."""
    try: d = datetime.strptime(v, "%B %d, %Y")
    except ValueError: return v
    if ftype == "date": return d.strftime("%Y-%m-%d")
    if R(r"m+/d+/yyyy", label): return d.strftime("%m/%d/%Y")
    return d.strftime("%m/%d/%y") if R(r"m+/d+/yy", label) else v

FOREIGN = (r"canad|united kingdom|\buk\b|netherlands|dutch|europe|\beu\b|india\b|singapore|australia|new zealand|peru|chile|brazil|"
           r"mexic|colombia|argentin|ireland|german|france|spain|portugal|lisbon|london|edinburgh|santiago|israel|japan|china|korea|poland|nova lima")

def answer(field, job, F, saved=None):
    """saved: dict normalized question -> answer (job-specific answers override global)."""
    label = re.sub(r"\s+", " ", field.get("label") or "").replace("*", "").strip()
    n = normalize(label); opts = [o for o in (field.get("options") or []) if o and not R(r"^(select|choose|--)", o)]
    ftype = (field.get("type") or "text").lower(); A = F["ask"]; D = F["d"]; Y, UG, SCHOOL = D["Y"], D["undergrad"], "^" + re.escape(D["school"]); RISING = (rf"rising {D['rising']}",) if D["rising"] else (); co = normalize(job.get("company") or "")
    is_choice = bool(opts) or ftype in CHOICE or field.get("combo")
    long_text = ftype == "textarea"
    if not n: return None, "hold:unlabeled"

    def yn(b):
        if b is None: return None
        w = "Yes" if b else "No"
        if not opts: return w
        hits = [o for o in opts if R(rf"^{w}\b", o)]
        if b:  # never claim to live somewhere you don't
            hits = [o for o in hits if not R(r"\b(live|local|located|reside|based|already|commuting distance|home|elsewhere)\b", o) or R(r"relocat|willing", o)]
        if hits: return hits[0]
        if b: return None if any(R(r"^yes\b", o) for o in opts) else (pick(opts, r"^(true|confirmed?|i (can|am able|am willing|would be willing))\b") )
        return pick(opts, r"^(false|none( of the above)?$|never\b|not applicable)", r"^i (have not|have never|am not|do not|don.t)\b", r"^never ")
    def need(key, fn):
        if A.get(key) is None: return None, "hold:" + key
        v = fn(A[key]); return (v, "fact") if v is not None else (None, "hold:question")
    def ok(v): return (v, "fact") if v else (None, "hold:question")
    def uni():   # a school with several campuses on the list is never guessed: put the exact spelling in search_as
        hits = [o for o in opts if R(SCHOOL, o)]
        return ok(pick(opts, SCHOOL + r"\s*$", "^" + re.escape(F["education"][0].get("search_as") or D["school"]) + r"\s*$") or (hits[0] if len(hits) == 1 else None if hits else pick(opts, r"^other")))
    def state(p): return ok(pick(opts, rf"^{p['state_full']}$", rf"^{p['state']}$", rf"^{p['state']}\b", p["state_full"]))

    if saved and n not in saved:   # "~..." entries match by how the question starts
        k = next((k for k in saved if k.startswith("~") and n.startswith(k[1:])), None)
        if k: saved = {n: saved[k]}
    if saved and n in saved:
        v = saved[n]
        if "||" in v: return v, "saved"   # several boxes to tick
        return ((pick(opts, "^" + re.escape(v) + "$") or _match_choice(v, opts)) if opts else v), "saved"
    if field.get("type") == "file": return None, "file"
    if R(r"password|passcode|verification code|security code|one time code|social security|\bssn\b|date of birth|passport|driver.?s? licen", n):
        return None, "hold:by_hand"

    # --- legal documents and signatures: always your call ---
    if R(r"typing (my|your|in) .{0,12}name|type your (full )?name .{0,30}(sign|confirm|certif)", n): return None, "skip"   # left blank for you to sign in the open tab
    if R(r"non ?disclosure|\bnda\b|arbitration|electronic record|be bound by|e ?signature|^signature|sign your name|print your name", n):
        return None, "hold:by_hand"
    if n == "date" and not opts: return datetime.now().strftime("%m/%d/%Y"), "fact"   # the date beside a voluntary form
    # --- marketing opt-ins: always no ---
    if opts and R(r"text message|\bsms\b", " ".join(opts)) and R(r"phone|text|mobile", n): return ok(pick(opts, r"^no\b"))
    if R(r"sms|whatsapp|text messag|marketing communication|talent (community|network|pool)|job alerts|newsletter|future (job )?(opportunit|opening|role|position)", n):
        return ok(yn(False)) if is_choice and (opts or ftype != "checkbox") else (None, "skip")

    # --- immigration and work authorization ---
    foreign = R(FOREIGN, n)
    if is_choice and R(r"\b[fj] ?1\b|\bcpt\b|\bopt\b", n) and not R(r"sponsor", n): return ok(yn(False)) if D["citizen"] else (None, "hold:question")
    if R(r"sponsor|visa|immigration|\bcpt\b|\bopt\b|authori[sz]ed? (to )?work|work authori|(legal|eligib|lawful|right|permitted|authori)\w* .{0,40}\bwork\b|authori[sz]ed to", n):
        if foreign: return None, "hold:question"
        w = F["work_authorization"]
        if w.get("requires_sponsorship") is None or w.get("authorized_to_work_us") is None: return None, "hold:question"
        clear = w["authorized_to_work_us"] and not w["requires_sponsorship"]
        if R(r"without .{0,60}(sponsor|visa)|(not|don t|won t) (now |currently )?(require|need)", n): return ok(yn(clear))
        if R(r"^if |please (explain|specify|describe)|which (visa|type)|what (type|kind) of visa", n):
            return ("N/A", "fact") if not is_choice else (None, "hold:question")
        if R(r"sponsor|visa|immigration|\bcpt\b|\bopt\b", n) and R(r"requir|need|will you|do you|would you|sponsor", n) and not R(r"^(what|which|please select|current|citizenship|your)\b", n):
            return ok(yn(w["requires_sponsorship"]) or (None if w["requires_sponsorship"] else pick(opts, r"(do|will|would) not .{0,20}(require|need)", *([r"\bcitizen", r"unrestricted"] if D["citizen"] else []))))
        if opts and D["citizen"]: return ok(pick(opts, r"\b(u\.?s\.?|united states) citizen", r"^citizen") or yn(True) or pick(opts, r"authori[sz]ed.*(any|without)"))
        if opts:   # not a citizen: name the real status, or a plain yes/no that says nothing about citizenship
            v = pick(opts, re.escape(str(w.get("citizenship") or "-"))) or yn(bool(w["authorized_to_work_us"]))
            return ok(v if v and not R(r"\bcitizen", v) else None)
        return ok(w.get("citizenship") if R(r"status|what", n) else "Yes" if w["authorized_to_work_us"] else "No")
    if R(r"cuba|north korea|iran\b", n): return ok(yn(False)) if D["citizen"] else (None, "hold:question")
    if R(r"have read|read and understand", n) and is_choice and A.get("consents_ok") is True: return ok(pick(opts, r"^(yes|i (have|agree|ack|understand|confirm)|acknowledge|confirm)") if opts else "Yes")
    if R(r"export control|technology export|export regulation|\bitar\b|u ?s person|citizen", n):
        if not D["citizen"]: return None, "hold:question"
        if opts: return ok(pick(opts, r"\b(u\.?s\.?|united states) (citizen|person)", r"\bcitizen of the united states", r"^citizen") or (yn(True) if R(r"are you (a )?(u ?s|united states)", n) else None))
        return ok("U.S. citizen" if ftype in ("text", "textarea") else None)
    if R(r"california resident|resident of california|california (consumer )?privacy", n) and opts:
        return ok(pick(opts, r"not a california")) if F["home"]["state"] != "CA" else (None, "hold:question")

    # --- demographics: decline, always ---
    if R(r"gender|pronoun|\brace\b|racial|ethnic|hispanic|latin|veteran|military|disab|sexual|orientation|transgender|lgbt|\bsex\b|religio|\bage range|first generation", n):
        if opts: return pick(opts, r"decline|prefer not|don.?t wish|do not wish|not to (answer|say|disclose|identify|self)|choose not|rather not|don.?t want|do not want"), "fact"
        return ("Decline to answer", "fact") if is_choice else (None, "skip")

    # --- consents (privacy notices, truthfulness) ---
    if not long_text and not R(r"^(why|how|what|tell|describe)\b", n) and R(r"privacy|acknowledg|\bconsent\b|\bi agree|agree to|\bcertify|attest|have read|true and (accurate|complete|correct)|data protection|terms (and|of)|record(ing|ed)|note ?tak", n) or (opts and len(opts) == 1 and R(r"^(i |yes|acknowledge|confirm|accept|agree|by checking this box)", opts[0])):
        if A.get("consents_ok") is not True: return None, "hold:consents_ok"
        return ok((pick(opts, r"^(yes|i (have|agree|ack|consent|cert|under|confirm)|acknowledge|confirm|accept|agree|by checking)") if opts else "Yes"))

    # --- company ties ---
    if R(r"non ?compet|non ?solicit|garden leave|restrictive covenant|restrict your ability|contractual obligation|bound by|hinder your ability|subject to any agreement", n):
        return need("no_noncompete", lambda v: yn(not v) if is_choice else ("No" if v else None))
    if R(r"government (official|agency|employ)|public official|politically exposed", n):
        return need("no_gov_ties", lambda v: yn(not v) or pick(opts, r"\bnot\b|none"))
    mine = any(t in n.split() for t in co.split() if len(t) > 2 and t not in ("the", "inc", "llc", "group", "corporation", "company"))
    ours = mine or R(r"\b(us|our|we|affiliates?|subsidiar\w+|this (company|organization|firm))\b", n)
    if R(r"relative|related to|family member|familial|household|conflict of interest|outside business|personal relationship|do you know any|guardian|(client|customer|vendor|partner|competitor|member site)s?\b.{0,30}\b(of|or)\b|does business with", n):
        return need("no_company_ties", lambda v: yn(not v) if is_choice else None)
    if R(r"were you referred|referred by|employee referral|referr(er|ing|al)|who referred", n) and not R(r"hear|learn|find", n.split(" if ")[0][:40]):
        return (ok(yn(False)) if is_choice else ("N/A", "fact"))
    if R(r"^if (yes|so|no|not|other|applicable|employee referral|(you|you ve) (have )?(selected|answered|chose|responded|marked))\b|(type|write|enter|put) (in )?n a\b", n) and not is_choice and not R(r"18|permit", n):
        return "N/A", "fact"
    if ours and R(r"(work|employ|intern|contract|interview|applied|engaged)\w*", n) and R(r"\b(ever|previous\w*|current\w*|former\w*|past|before|prior|now)\b|have you worked", n) \
            and R(r"^(\d+ )*(have|are|were|did|do) you|former|previous", n) and not R(r"authori|eligib|enroll|student|able|willing|leadership|client|research topic|tell us|describe|\bwhy\b", n):
        if any(normalize(x) and normalize(x) in co for x in F.get("past_employers") or []): return None, "hold:question"
        if job.get("applied_here") and R(r"applied|interview|recruiting", n): return None, "hold:question"
        return ok((yn(False) or pick(opts, r"\bnever\b", r"\bnot (previously|currently|worked)\b")) if is_choice else "No")

    # --- how did you hear ---
    if R(r"hear (about|of)|find (out about )?(this|us|the)|learn(ed)? (about|of)|come across|discover (this|us)", n) and R(r"^(\d+ )*(how|where)\b", n) and len(n.split()) <= 45:
        opts = [o for o in opts if not R(r"campus|universit|college|student|handshake|agency|alumni|referral|recruit|event|linkedin|indeed|glassdoor", o)]
        if is_choice: return ok(pick(opts, r"(company|corporate|our|career)\w* ?.{0,14}(web ?site|page|site)", r"\bweb ?site\b", r"github", r"job (board|site|posting)|online", r"^other"))
        return "Your careers page", "fact"
    if R(r"specify details|please specify", n) and not is_choice: return "Company careers page", "fact"

    # --- basics ---
    if R(r"\b18\b.{0,20}(year|age)|age of 18|over 18|legal age|minimum age", n): return need("over_18", yn) if not R(r"^if |permit", n) else (("N/A", "fact") if not is_choice else ok(pick(opts, r"n/?a|not applicable")))
    if R(r"security clearance", n):
        if F.get("security_clearance"): return None, "hold:question"
        if R(r"able to|willing|obtain|eligib", n): return None, "hold:question"
        return ok((yn(False) or pick(opts, r"^(none|never|not applicable|no )")) if is_choice else "No")
    if n in ("other website", "other links", "other url", "other"): return None, "skip"
    if R(r"linkedin", n): return (F["links"]["linkedin"], "fact") if F["links"].get("linkedin") else (None, "hold:question")
    if R(r"^(tell|describe|share|what)\b.{0,60}(project|built)", n) and R(r"github", n): return None, "hold:question"
    if R(r"github", n): return (F["links"]["github"], "fact") if F["links"].get("github") else (None, "hold:question")
    if R(r"portfolio|personal (web)?site|website|work samples?|link to your work", n) and not R(r"password|creative project|writing|research|instead of", n) and not is_choice and len(n.split()) <= 14:
        return (F["links"]["portfolio"], "fact") if F["links"].get("portfolio") else (None, "hold:question")
    if R(r"twitter|instagram|dribbble|behance|google scholar", n) or n in ("x", "other website", "other links"): return None, "skip"

    # --- school ---
    m = re.match(r"(start|end)-(month|year)", str(field.get("name") or ""))   # the school block on Greenhouse forms
    if m and n in ("start date month", "start date year", "end date month", "end date year"):
        if not D["grad"]: return None, "hold:grad_term"
        w = {"start-month": F["education"][0].get("start_month") or "August", "start-year": str(F["education"][0]["start_year"]), "end-month": datetime(2000, D["grad"][1], 1).strftime("%B"), "end-year": Y}[m.group(0)]
        return ok(pick(opts, "^" + w[:3]) if opts else w)
    if R(r"^(start|end) date (month|year)$", n): return None, "hold:question"
    if R(r"\bfreshman or (a )?sophomore|sophomore or (a )?(freshman|junior)", n) and is_choice: return ok(yn(D["standing"] in n)) if D["standing"] else (None, "hold:question")
    if R(r"db ?fiddle|hackerrank|codility|codesignal|leetcode|fork the dataset|(coding|sql|technical) (challenge|exercise|assessment|test)\b.{0,80}(link|solution|submit|below)", n): return None, "skipjob:asks for a skills test"
    early = R(r"graduat\w* before .{0,12}(20\d\d)", n)
    if early and is_choice: return ok(yn(D["grad"][0] < int(early.group(1)))) if D["grad"] and D["grad"][0] != int(early.group(1)) else (None, "hold:question")
    lim = R(r"graduat\w* (no later than|by|on or before) .{0,12}(20\d\d)", n)
    if is_choice and lim: return (None, "hold:grad_term") if not Y else ok(yn(True)) if int(lim.group(2)) >= int(Y) else (None, "skipjob:" + GRAD)
    if R(r"intend to return to a degree", n) and is_choice: return ok(yn(D["back"]))
    if R(rf"(interested in|available (for|in)).{{0,20}}summer( {D['IY']})? internship", n) and is_choice: return ok(yn(True))
    if n == "class year" and opts: return ok(pick(opts, "^" + D["standing"])) if D["standing"] else (None, "hold:question")
    if R(r"degree status", n) and opts: return ok(pick(opts, r"^ba currently pursuing", r"bachelor.*(pursu|progress)")) if UG else (None, "hold:question")
    if R(r"^if you (continue|re a current)", n): return None, "hold:question"
    if R(r"area of focus", n) and not is_choice: return F["major"]["text"], "fact"
    if R(r"(university|school|college|student|issued) .{0,12}email|\bedu\b", n): return None, "hold:question"
    if field.get("combo") and not opts and R(r"select the .{0,20}(college|university|school)", n): return D["school"], "fact"
    if is_choice and R(r"^(\d+ )*(are|do|have|please confirm|our internship).{0,60}(enroll|pursuing|student|studying|degree|rising (sophomore|junior|senior))", n):
        if R(r"ph ?d|doctora|\bmaster|\bmba\b|graduate (student|program|degree)", n) and not R(r"bachelor|undergrad|college degree", n):
            return (None, "skipjob:wants graduate students") if UG else (None, "hold:question")
        if R(r"(degree|major|bachelor s|disciplines?|program|studying) .{0,40}\b(in|following)\b (?!the (u ?s|united)|a |an |order|person)", n) and R(r"engineer|computer|science|math|finance|account|econom|architect|nuclear|related field|information|design|business|marketing|communicat|english|biolog|chemis|physics|statistic", n):
            return ok(yn(True)) if any(R(x, n) for x in F["major"]["counts_as"]) else (None, "skipjob:wants a specific major")
        years = re.findall(r"20[23]\d", n) if R(r"graduat", n) else []; named = [x for x in STAND if x in n]
        if years and Y and Y not in years and not (R(r"between|from|through", n) and min(years) <= Y <= max(years)): return None, "skipjob:" + GRAD
        if named and not years:
            mine = D["rising"] if "rising" in n else D["standing"]
            if not mine: return None, "hold:question"
            return ok(yn(True)) if mine in named else (None, "skipjob:" + GRAD)
    if R(r"gradu(at|ation)|degree completion|completion date|when (do|will) you (finish|complete)", n) and not R(r"high school|undergraduate (degree|program|student)\?*$|\bgpa\b|grade point", n):
        if R(r"^(are|will|do|have) you", n) and not R(r"when|what|date|year", n): return None, "hold:question"
        if opts:
            y = [o for o in opts if Y and Y in o]
            if len(y) == 1: return y[0], "fact"
            if len(y) > 1:
                t = A.get("grad_term")
                if not t: return None, "hold:grad_term"
                m = R(r"[A-Za-z]{3,}", t).group(0)
                sp = m[:3].lower() in ("may", "jun", "apr", "spr")
                return ok(pick(y, m[:3], r"spring|may|june" if sp else r"fall|winter|december"))
            if not Y: return None, "hold:grad_term"
            for o in opts:
                a, b = R(r"(20\d\d) ?(\+|or later|and later|or after|and beyond)", o), R(r"(?:after|later than|beyond) (?:\w+ )?(20\d\d)", o)
                if (a and int(Y) >= int(a.group(1))) or (b and int(Y) > int(b.group(1))): return o, "fact"
            if any(R(r"20[23]\d", o) for o in opts):
                oth = pick(opts, r"^other|none of (the|these)")
                return (oth, "fact") if oth else (None, "skipjob:" + GRAD)
            if any(R(r"^(january|may|june)$", o) for o in opts): return need("grad_term", lambda v: pick(opts, "^" + v[:3]))
            return None, "hold:question"
        if R(r"year", n) and not R(r"month|date|term", n): return (Y, "fact") if Y else (None, "hold:grad_term")
        return need("grad_term", lambda v: v)
    if opts and RISING and any(R(r"rising (sophomore|junior|senior)", o) for o in opts): return ok(pick(opts, *RISING))
    if R(r"(year|class|standing|level|grade) (in|of|at) (school|college|university|study|your)|class standing|academic (year|standing|level|status)|current year|year of study|school year|what year", n):
        if opts and any(R(r"rising", o) for o in opts): return ok(pick(opts, *RISING))
        if D["standing"] not in STAND: return None, "hold:question"
        k = STAND.index(D["standing"]) + 1; w = ("1st|first", "2nd|second", "3rd|third", "4th|fourth")[k - 1]
        return ok(pick(opts, rf"^(college |current )?{D['standing']}", D["standing"], rf"\b({w})[ -]year", rf"^({k}|{w})$")) if opts else (f"{D['standing'].title()}, graduating in {Y}", "fact")
    if R(r"(active|enrolled) student .{0,60}(20\d\d onwards|fall 20\d\d|september 20\d\d)", n) and is_choice: return ok(yn(D["back"]))
    if R(r"return(ing)? to (school|university|college|your)|continu\w+ your (studies|education)", n) and is_choice and Y and not D["back"]: return ok(yn(False))
    if R(r"return(ing)? to (school|university|college|your)|currently (enrolled|pursuing|a student|attending)|are you (enrolled|pursuing|a student|an undergrad)|actively enrolled|continu\w+ your (studies|education)", n) and is_choice and not R(r"^(which|what|where)", n):
        return ok(yn(True) or pick(opts, r"bachelor|undergrad")) if UG else ok(yn(True))
    if R(r"\bgpa\b|grade point", n):
        g = A.get("gpa")
        if R(r"scale", n) and not R(r"what is your", n): return ok(pick(opts, r"^4(\.0+)?\b") if opts else "4.0")
        if not g: return None, "hold:gpa"
        if opts:   # never rounded up into a higher band
            x = float(R(r"\d\.\d+", str(g)).group(0))
            for o in opts:
                v = [float(i) for i in re.findall(r"\d\.\d+", o)]
                if len(v) == 2 and min(v) <= x <= max(v) + .009: return o, "fact"
                if len(v) == 1 and ((R(r"below|under|less", o) and x < v[0]) or (R(r"above|\+|higher|over|or more", o) and x >= v[0])): return o, "fact"
            tops = sorted((float(re.findall(r"\d\.\d+", o)[-1]), o) for o in opts if len(re.findall(r"\d\.\d+", o)) in (1, 2) and not R(r"below|under|less|above|\+|higher|over|or more", o))
            low = [o for t, o in tops if t <= x]   # 3.42 between "3.0 - 3.4" and "3.5 - 4.0" goes in the lower one
            return (low[-1], "fact") if low and x - max(t for t, _ in tops if t <= x) < .1 else (None, "hold:question")
        return str(g), "fact"
    if R(r"high school|sat score|act score", n): return None, "hold:question"
    if R(r"highest .{0,30}(education|degree)|education completed", n):
        if not UG: return None, "hold:question"
        if R(r"progress|pursuing", n): return ok(pick(opts, rf"{D['deg']}.*(progress|pursu)", "^" + D["deg"]) if opts else f"{D['deg'].title()}'s degree, in progress")
        return ok(pick(opts, r"some college", r"(bachelor|undergrad).*(progress|pursu)", r"high school (diploma|grad|or)", r"^high school", r"\bged\b") if opts else f"High school diploma; {D['deg']}'s degree in progress")
    if R(r"^(what|which|please (re ?confirm|provide|include|list|select)) .{0,20}(university|college|school)\b", n) and not R(r"how|why", n):
        return uni() if is_choice else (D["school"], "fact")
    if R(r"\b(how|why)\b", n) and long_text: return None, "hold:question"
    if not is_choice and R(r"degree", n) and R(r"major", n): return f"{F['education'][0]['degree']} in {F['major']['text']}" + (f"; minor in {F['major']['minor']}" if F["major"].get("minor") else ""), "fact"
    if not is_choice and R(r"\bminors?\b", n) and not R(r"\bmajor|under|age|guardian", n): return F["major"].get("minor") or "None", "fact"
    if R(r"\bmajors?\b|field of study|area of study|discipline|concentration|course of study|degree program|studying", n):
        return ok(pick(opts, "^" + re.escape(F["major"]["text"]) + r"\b", *F["major"]["dropdown"], r"^other")) if opts else (F["major"]["text"], "fact")
    if R(r"\bdegree\b|education level|level of education", n):
        if not UG: return (None, "hold:question") if opts else (F["education"][0]["degree"] + ", in progress", "fact")
        prog = pick(opts, rf"({D['deg']}|undergrad|\bb\.?a\b).*(progress|pursu)", r"some college", r"^(current )?undergrad")
        plain = pick(opts, "^" + D["deg"], r"undergrad") if (R(r"pursu|working toward|seeking|enrolled|toward", n) or n in ("degree", "degree type", "type of degree")) else None
        return ok((plain or prog) if opts else F["education"][0]["degree"] + ", in progress")
    if R(r"\b(school|university|college|institution)\b", n) and len(n.split()) <= 14 and not R(r"^(are|do|did|have|will) you", n):
        if opts: return uni()
        return D["school"], "fact"

    # --- type-ahead boxes for places: the list only appears once you type (engine picks the one in your state) ---
    if field.get("combo") and not opts and len(n.split()) <= 9 and not foreign and not R(r"preferred|desired|willing|relocat|office|perman", n) and \
            R(r"\bcity\b|^(your )?(current )?location|where .{0,25}(located|based|live|resid)", n): return D["home"], "fact"
    # --- dates, place, pay ---
    if R(r"internship (dates|term|season|session)|which (term|season|summer|semester)|target .{0,20}(dates|term)", n) and opts:
        return ok(pick(opts, rf"summer.*{D['IY']}|{D['IY']}.*summer", r"^summer\b(?!.*20\d\d)"))
    if R(r"start date|when .{0,30}(start|begin|available)|earliest|date available|availab\w+ to start|start working", n) and not is_choice:
        if R(r"available dates|include your (dates|availab)", n) and A.get("start_date") and A.get("end_date"): return f"{A['start_date']} to {A['end_date']}, full time", "fact"
        return need("start_date", lambda v: day(v, label, ftype))
    if R(r"end date|last day|until when|plan on ending", n) and not is_choice: return need("end_date", lambda v: day(v, label, ftype))
    if R(r"availab\w+ (dates|from)|dates .{0,30}availab|what is your availab", n) and not is_choice:
        if A.get("start_date") and A.get("end_date"): return f"{A['start_date']} to {A['end_date']}, full time", "fact"
        return None, "hold:start_date"
    if R(r"salary|compensation|pay (expect|rate|range)|desired (pay|rate|wage)|hourly (rate|pay)|expected pay", n) and not R(r"^(are|is|do) ", n):
        return (None, "hold:question") if ftype == "number" else need("pay_text", lambda v: v if not opts else None)
    if R(r"perman\w+ (resid|address|home|state)|permanently", n): return need("permanent_state", lambda v: v) if R("state|resid", n) else (None, "hold:question")
    if is_choice and R(r"relocat|on ?site|in ?person|\brto\b|work from (our|the)|in (the|our) office|from the office|hybrid|commut|days (per|a) week|\d+ weeks|full ?time (basis|hours)|summer 20\d\d|entire (summer|duration|internship)|able to work .{0,30}(location|hours)|40 hours", n) \
            and R(r"\b(are|can|will|would|do) you\b|willing|able|comfortable|open to", n):
        if foreign or R(r"housing|transportation|stipend|(january|february|march|april|september|october|november|december)|school year|(six|6|twelve|nine|9) month|commutable|commuting distance|be local|returning to your", n):
            return None, "hold:question"
        if R(r"(live|resid|based|located) (in|near|within)", n) and not R(r"relocat|willing", n): return None, "hold:question"
        if R(r"\b(may|june|july|august)\b", n) and not A.get("start_date"): return None, "hold:start_date"
        if A.get("relocate_ok") is None: return None, "hold:relocate_ok"
        if not A["relocate_ok"]: return None, "hold:question"   # only you know which offices you can reach
        go = [o for o in opts if not R(r"^(no|not|un)", o)]
        v = yn(True) or pick(go, r"(willing|able|open|plan) to relocate", r"^i (can|am able|am willing)")
        return ok(v)
    if R(r"(preferred|preference|which|desired|top) .{0,30}(location|office|city|site)|(location|office) .{0,20}prefer", n):
        want = [c.get("match") or re.escape(c["name"]) for c in D["cities"]]
        if opts: return ok(pick(opts, *want, r"any|no preference|flexible", *([r"remote", r"."] if A.get("relocate_ok") else [])))
        return ok(" or ".join(c["name"] for c in D["cities"][:2]) + (", open to others" if A.get("relocate_ok") else "") if D["cities"] else None)
    if opts and R(r"where .{0,20}(located|based|live)|country|current location", n):
        v = pick(opts, r"^united states|^usa?$|^u\.s", r"\b" + re.escape(F["home"]["city"]) + r"\b", "^" + F["home"]["state_full"], r"^us\b")
        if v: return v, "fact"
    if R(r"will be (located|living|based)|during the (internship|summer)", n) and not is_choice: return None, "hold:question"
    if R(r"^(what (is|s) )?(your )?(full |complete )?(legal )?(full )?name$|^(what is )?your full legal name|^full legal name", n) and not is_choice: return F["identity"]["full_name"], "fact"
    if R(r"which country|what country", n) and not R(r"citizen|authori", n) and (not opts): return "United States", "fact"
    if opts and R(r"live in one of the following", n): return ok(pick(opts, r"\b" + re.escape(F["home"]["city"]) + r"\b", "^" + F["home"]["state_full"], r"^none"))
    if not is_choice and len(n.split()) <= 9 and not job.get("mailing"):   # no street or zip on the form: where you are based
        if R(r"\bcity\b", n) and not R(r"state|preferred|desired", n): return F["home"]["city"], "fact"
        if n in ("state", "state province", "state province region", "residing state"): return F["home"]["state_full"], "fact"
    if not is_choice and len(n.split()) <= 9:
        if R(r"\b(zip|postal)\b", n): return F["address"]["postal_code"], "fact"
        if R(r"\bcity\b", n) and not R(r"state|preferred|desired", n): return F["address"]["city"], "fact"
        if n in ("state", "state province", "state province region", "residing state"): return F["address"]["state_full"], "fact"
    if opts and R(r"\b(state|province)\b", n) and len(n.split()) <= 8 and not R(r"united states", n) and not job.get("mailing"): return state(F["home"])
    if opts and R(r"\b(state|province)\b", n) and len(n.split()) <= 8 and not R(r"united states", n): return state(F["address"])
    if R(r"where .{0,25}(located|based|live|resid)|^(what is )?(your )?(current )?location|city and state|city state", n) and not is_choice: return D["home"], "fact"
    if not is_choice and R(r"^(your )?current (employer|company|organi[sz]ation)( name)?$", n): return f"{D['school']} (student)", "fact"
    if not is_choice and R(r"^(your )?current (job )?(title|role|position)$", n): return "Undergraduate student" if UG else "Graduate student", "fact"
    if R(r"(current|recent|last) .{0,20}(employer|company)", n) and not is_choice and not long_text and len(n.split()) <= 9: return ok((F.get("experience") or {}).get("current_employer"))
    if R(r"(current|recent|last) .{0,20}(title|role|position)", n) and not is_choice and not long_text and len(n.split()) <= 9: return ok((F.get("experience") or {}).get("current_title"))

    # --- prepared short answers ---
    if ftype in ("text", "textarea") and not is_choice:
        for e in (F["bank"] if len(n.split()) <= 22 and not R(r"\b(two|three|and why|and how|one sentence|1 ?2 sentences?|2 ?3 sentences?|sentences? or less|words or (less|fewer))\b", n) else []):
            if R(e["match"], n) and not (e.get("unless") and R(e["unless"], n)): return e["answer"].strip(), "bank"

    # --- plain contact fields only: long questions never reach the loose matcher ---
    if len(n.split()) <= 5 and not label.endswith("?") and not long_text:
        m = map_standard_field({**field, "label": label}, F)
        if m and m["value"] and not m["needs_review"] and m["source"] == "deterministic": return m["value"], "fact"
        if m and m["value"] is None and not m["needs_review"]: return None, "skip"
    return None, "hold:question"
