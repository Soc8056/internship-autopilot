"""Check that me/ is complete and consistent before anything runs. Prints what is missing, in plain words."""
import re, sys
import yaml
from pathlib import Path
from db import ME
bad, warn = [], []
def y(n):
    p = ME / n
    if not p.exists(): bad.append(f"me/{n} does not exist"); return {}
    t = p.read_text(encoding="utf-8")
    for i, l in enumerate(t.splitlines(), 1):
        if "TODO" in l.split(" #")[0]: bad.append(f"me/{n} line {i} still says TODO: {l.strip()[:80]}")
    try: return yaml.safe_load(t) or {}
    except yaml.YAMLError as e: bad.append(f"me/{n} is not valid YAML: {e}"); return {}
P, S = y("profile.yaml"), y("search.yaml")
if P and S and not bad:
    from answers import load, when
    from engine import named
    F = load(); A = F["ask"]
    for k in ("first_name", "last_name", "full_name", "email", "phone"):
        if not F["identity"].get(k): bad.append(f"profile.yaml: identity.{k} is empty")
    if any(F["work_authorization"].get(k) is None for k in ("authorized_to_work_us", "requires_sponsorship")): bad.append("profile.yaml: work_authorization needs true or false for both lines")
    if not F["d"]["grad"]: bad.append("profile.yaml: ask.grad_term should look like May 2029")
    if str(F["education"][0].get("end_year")) != F["d"]["Y"]: bad.append("profile.yaml: education end_year and ask.grad_term disagree")
    if A.get("grad_term") and not re.match(r"[A-Z][a-z]+ 20\d\d$", str(A["grad_term"])): warn.append("ask.grad_term works best as a full month and year, like May 2029")
    for k in ("start_date", "end_date"):
        if A.get(k) and not re.match(r"[A-Z][a-z]+ \d{1,2}, 20\d\d$", str(A[k])): bad.append(f"profile.yaml: ask.{k} should look like May 24, {F['d']['IY']}")
    warn += [f"ask.{k} is empty, so forms that ask will wait" for k in ("consents_ok", "gpa", "relocate_ok", "over_18", "no_noncompete", "no_gov_ties", "no_company_ties", "start_date", "end_date", "pay_text") if A.get(k) is None]
    import finder
    R = finder.rules()   # stops with a clear message if a path or pattern is wrong
    for v in sorted({p["resume"] for p in R["paths"]}):
        for s in ("", "-alt") if F.get("alt") else ("",):
            f = ME / "resumes" / (v + s) / named(F, "Resume")
            if not f.exists(): bad.append(f"no resume at me/resumes/{v+s}/{f.name}")
    L = ME / "letters" / "default.txt"
    if not L.exists(): warn.append("me/letters/default.txt is missing, so forms that require a cover letter will fail")
    elif "TODO" in L.read_text(encoding="utf-8"): bad.append("me/letters/default.txt still says TODO")
    if not (ME / "files" / "transcript.pdf").exists(): warn.append("no me/files/transcript.pdf, so forms that require a transcript go to the by-hand pile")
    if not F["bank"]: warn.append("me/bank.yaml is empty, so every open question will wait")
    if not S.get("dream_companies"): warn.append("search.yaml lists no dream_companies")
for x in warn: print("note: ", x)
for x in bad: print("FIX:  ", x)
print("Ready to run." if not bad else f"{len(bad)} thing(s) to fix first."); sys.exit(bool(bad))
