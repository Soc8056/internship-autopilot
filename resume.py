"""Build one-page resume PDFs from me/resume.yaml, then read each one back the way application software does.
Only needed if you want versions built for you. Your own PDF also works: put it at me/resumes/<version>/First-Last-Resume.pdf
Run: python go.py resume"""
import html, re, sys
import yaml
from playwright.sync_api import sync_playwright
from pypdf import PdfReader
from answers import load
from db import ME
from engine import named
F = load(); D = yaml.safe_load((ME / "resume.yaml").read_text(encoding="utf-8")); e = html.escape; NAME = F["identity"]["full_name"]
def link(t):   # visible addresses that also open when clicked
    t = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", r"<a href='mailto:\g<0>'>\g<0></a>", e(t))
    return re.sub(r"(?<![\w@.:/-])(?:[a-z0-9-]+\.)+(?:com|org|net|io|dev|app|ai|co|me|edu|design|xyz|art|studio)\b(?:/[\w/.-]+)?(?![\w@])", r"<a href='https://\g<0>'>\g<0></a>", t)
CSS = """@page{size:Letter;margin:0} *{box-sizing:border-box;margin:0;padding:0}
body{font:%spt/1.27 Arial,Helvetica,sans-serif;color:#111;padding:.45in .6in;width:8.5in}
h1{font-size:19pt;letter-spacing:.2pt;line-height:1.1} .c{margin:3pt 0 5pt;font-size:9pt;color:#222} .s{margin-bottom:2pt} .k{white-space:nowrap}
h2{font-size:10pt;text-transform:uppercase;letter-spacing:.7pt;border-bottom:.8pt solid #111;margin:7pt 0 3.5pt;padding-bottom:1.5pt}
.r{display:flex;justify-content:space-between;gap:14pt} h3{font-size:inherit} .d{white-space:nowrap} .o{font-style:italic;color:#222}
.e{margin-bottom:4pt} ul{margin:1.5pt 0 0;list-style:none} li{margin-bottom:1pt;padding-left:11pt;text-indent:-8pt} .m{font-weight:400} a{color:inherit;text-decoration:none}"""
KEEP = lambda t: re.sub(r"[\w$+.]+(?:-[\w+]+)+", r"<span class=k>\g<0></span>", t)   # never split a hyphenated word across lines
def entry(k, keys=()):
    b = D["blocks"][k] if isinstance(k, str) else k
    lis = KEEP("".join(f"<li><b class=m>•</b> {e(b['b'][x])}</li>" for x in keys))
    return f"<div class=e><div class=r><h3>{e(b['title'])}</h3><span class=d>{e(b['dates'])}</span></div>{'<p class=o>'+link(b['org'])+'</p>' if b.get('org') else ''}{'<ul>'+lis+'</ul>' if lis else ''}</div>"
def sections(v, alt):
    E = [dict(x) for x in D["education"]]
    if alt: E[0].update(D["alt_education"])   # the other graduation date, worded by you
    act = f"<p class=s><b>Honors and activities:</b> {e(D['activities'])}</p>" if D.get("activities") else ""
    out = [("Summary", f"<p class=s>{e(v['summary'])}</p>")] if v.get("summary") else []
    out.append(("Education", entry(E[0]) + act + "".join(entry(x) for x in E[1:]) + (f"<p>{e(v['coursework'])}</p>" if v.get("coursework") else "")))
    for part in ("experience", "projects"):
        if v.get(part): out.append((part.title(), "".join(entry(k, b) for k, b in v[part].items())))
    out += [(t, f"<p>{e(x)}</p>") for t, x in (D.get("extra") or {}).items()]   # Publication, Awards and so on
    sk = "".join(f"<p><b>{e(a)}:</b> {KEEP(e(b))}</p>" for a, b in (v.get("skills") or {}).items()) + (f"<p><b>Interests:</b> {e(D['interests'])}</p>" if D.get("interests") else "")
    return out + ([("Skills", sk)] if sk else [])
def page(S, size):
    return f"<!doctype html><html lang=en><meta charset=utf-8><title>{e(NAME)} Resume</title><style>{CSS % size}</style><h1>{e(NAME)}</h1><p class=c>{link(D['header'])}</p>" + "".join(f"<h2>{t}</h2>{x}" for t, x in S)
if __name__ == "__main__":
    bad = 0
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 816, "height": 1056})
        for name, v, alt in [(n + s, v, bool(s)) for n, v in D["variants"].items() for s in ("", "-alt") if not s or (F.get("alt") and D.get("alt_education"))]:
            S = sections(v, alt)
            for size in ("10.8", "10.6", "10.4", "10.2", "10", "9.8"):   # largest type that still fits one page
                pg.set_content(page(S, size)); pg.emulate_media(media="print"); h = pg.evaluate("document.body.getBoundingClientRect().height")
                if h <= 1055: break
            d = ME / "resumes" / name; d.mkdir(parents=True, exist_ok=True); f = d / named(F, "Resume")
            pg.pdf(path=str(f), format="Letter", tagged=True, print_background=True); R = PdfReader(str(f))
            sq = lambda t: re.sub(r"\s+", "", t); flat = sq(" ".join(x.extract_text() for x in R.pages)); errs = [] if h <= 1055 and len(R.pages) == 1 else ["more than one page: cut something"]
            for k, keys in {**(v.get("experience") or {}), **(v.get("projects") or {})}.items():
                B = D["blocks"][k]; errs += [f"{k}: {w} not read cleanly" for w in ("title", "dates", "org") if B.get(w) and sq(B[w]) not in flat]
                errs += [f"{k}/{x}: bullet scrambled" for x in keys if sq(B["b"][x]) not in flat]
            for need in (NAME, F["identity"]["email"], F["identity"]["phone"]): errs += [] if sq(need) in flat else ["missing " + need]
            grad = (F["alt"] if alt else F["ask"])["grad_term"]
            if sq(str(grad)) not in flat: errs.append(f"the graduation date on the resume is not {grad}, which is what the forms will say")
            if re.search("[\ufb01\ufb02\ufffd]", flat): errs.append("odd characters")
            pg.screenshot(path=str(d / "preview.png")); bad += len(errs)
            print(f"{name:20} {size}pt, {h/1056:.0%} of the page,", "reads back clean" if not errs else errs)
        b.close()
    sys.exit(bool(bad))
