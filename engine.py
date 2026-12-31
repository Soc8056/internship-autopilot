"""Fill one application form. This code never presses submit, never solves a human check, never disguises the browser,
and never makes accounts. You submit."""
import html, json, re, sys, time
from pathlib import Path
import yaml
from db import HERE, ME
sys.path.insert(0, str(HERE / "vendor" / "jobpilot"))
from agents.auto_applier import mapper_engine as M           # noqa: E402
from agents.auto_applier.base import ApplyResult             # noqa: E402
from agents.auto_applier.network_guard import install        # noqa: E402
from agents.autofill_mapper import normalize                 # noqa: E402
from answers import answer, for_alt                         # noqa: E402
M.humanize_delay = lambda a=200, b=700: time.sleep(0.25)     # settle time only, no fake "human" pacing

def uploads(): return yaml.safe_load((ME / "uploads.yaml").read_text(encoding="utf-8")) or [] if (ME / "uploads.yaml").exists() else []
def named(F, what): return re.sub(r"[^\w-]+", "", F["identity"]["first_name"]) + "-" + re.sub(r"[^\w-]+", "", F["identity"]["last_name"]) + f"-{what}.pdf"

class Hold(Exception): pass
class Skip(Exception): pass
class Job:
    def __init__(s, r): s.title, s.company, s.id, s.applied_here, s.resume = r["title"], r["company"], r["id"], r.get("applied_here"), r.get("resume")

# Fields the scanner can't see or marks optional: Ashby yes/no buttons, labels styled as required.
FIX = """(metas) => {
  const t = s => (s||'').replace(/\\s+/g,' ').trim();
  const out = metas.map(m => { const e = document.querySelector(`[data-jpaf-id="${m.id}"]`); if (!e) return m;
    const box = e.closest('[class*="fieldEntry"], .application-question, .field-wrapper, .text-input-wrapper, .select__container, fieldset');
    const lab = box && box.querySelector('label, legend, .application-label');
    const req = !!lab && (/required/i.test(lab.className) || /[*✱]\\s*$/.test(t(lab.innerText)) || !!lab.querySelector('[class*="required"]'));
    const o = Object.assign({}, m, req ? {required: true} : {});
    if (e.closest('[class*="fieldEntry"]') && lab && (['checkbox','radio'].includes(e.type) || /^(pick date|type here|start typing|hello@|1-415)/i.test(m.label||''))) o.label = t(lab.innerText).slice(0,400);
    if (e.tagName === 'SELECT' && m.options && e.options.length > m.options.length) o.options = [...e.options].map(x => t(x.text)).filter(Boolean);   // the scanner stops early on long lists
    if (e.type === 'file') { const g = e.closest('.file-upload,[role=group],.application-question'); const l = g && (document.getElementById(g.getAttribute('aria-labelledby')||'') || g.querySelector('.application-label') || g.querySelector('label'));
      if (l && /^(attach|upload file|)[ *✱]*$/i.test((m.label||'').trim())) { o.label = t(l.innerText).slice(0,400); if (g.getAttribute('aria-required') === 'true' || e.required || /[*✱]/.test(l.innerText)) o.required = true; } }
    return o; });
  let i = 0;
  for (const box of document.querySelectorAll('[class*="_yesno_"]')) {
    const entry = box.closest('[class*="fieldEntry"]') || box.parentElement, lab = entry.querySelector('label');
    if (!box.getClientRects().length) continue;
    const id = 'yn' + (i++); box.setAttribute('data-jpaf-id', id);
    box.querySelectorAll('input').forEach(x => { const k = x.getAttribute('data-jpaf-id'); if (k) { const j = out.findIndex(z => z.id === k); if (j >= 0) out.splice(j, 1); } });
    out.push({id, label: t(lab && lab.innerText).slice(0,400), name: '', type: 'yesno', options: ['Yes','No'], section: '',
              required: !!lab && /required/i.test(lab.className)});
  }
  for (const box of document.querySelectorAll('fieldset[role=radiogroup][data-ui]')) {   // Workable yes/no
    const lab = document.getElementById(box.getAttribute('aria-labelledby') || ''), opts = [...box.querySelectorAll('[data-ui=option]')].map(e => t(e.innerText).toLowerCase());
    if (opts.join() !== 'yes,no') continue;
    const id = 'yn' + (i++), on = box.querySelector('[aria-checked=true]'); box.setAttribute('data-jpaf-id', id);
    box.querySelectorAll('[data-jpaf-id]').forEach(x => { const j = out.findIndex(z => z.id === x.getAttribute('data-jpaf-id')); if (j >= 0) out.splice(j, 1); });
    out.push({id, label: t(lab && lab.innerText).slice(0,400), name: '', type: 'yesno', options: ['Yes','No'], section: '', required: !on && !!box.querySelector('[aria-required=true]')});
  }
  return out; }"""

class Filler(M.MapperApplier):
    def __init__(s, F, saved, letter, **k):
        super().__init__(profile=F, **k); s.F, s.saved, s.letter = F, saved, letter; s.answers, s.missing = [], []; s.unmet, s.put, s.job_id = set(), set(), ""

    def _inject(s, page):   # evaluate instead of <script> tags: works without switching off the page's security policy
        if page.evaluate("typeof window.__jpafScan === 'function' && typeof window.__jpafApply === 'function'"): return
        for f in ("scan.js", "fill.js"): page.evaluate((M.EXT_CONTENT / f).read_text())

    def _scan(s, page):
        s._inject(page)
        f = page.evaluate("window.__jpafScan()") or []
        f = page.evaluate(M._ENRICH_JS, f) or f
        f = page.evaluate(FIX, f) or f
        on = {normalize(x.get("label") or "") for x in f if x.get("type") == "checkbox" and page.evaluate("i => !!document.querySelector(`[data-jpaf-id=\"${i}\"]`)?.checked", x["id"])}
        for x in f:   # one tick answers the whole group
            if x.get("type") == "checkbox" and normalize(x.get("label") or "") in on: x["required"] = False
            if re.search(r"typing (my|your|in) .{0,12}name", x.get("label") or "", re.I): x["required"] = False   # your signature: the form still won't send without it
        return f

    def _plan(s, page, job, fields):
        out = []; mailing = any(re.search(r"street|address line|mailing address|home address|\b(zip|postal)\b", f.get("label") or "", re.I) for f in fields)
        groups = {}   # a "tick all that apply" question arrives as one field per box: ask it once, tick only what matches
        for f in fields:
            if f.get("type") == "checkbox" and len(f.get("options") or []) == 1: groups.setdefault(normalize(f.get("label") or ""), []).append(f)
        todo = []
        for f in fields:
            g = groups.get(normalize(f.get("label") or ""), []) if f.get("type") == "checkbox" else []
            if len(g) < 2: todo.append(f)
            elif f is g[0]: todo.append(dict(f, options=[x["options"][0] for x in g], required=any(x.get("required") for x in g), boxes=g))
        for f in todo:
            v, src = answer(f, {"company": job.company, "applied_here": job.applied_here, "mailing": mailing}, s.F, s.saved)
            lab = re.sub(r"\s+", " ", f.get("label") or f.get("name") or "").replace("*", "").strip()
            if v is None and src.startswith("skipjob:"): raise Skip(src[8:])
            if v is None and f.get("required"):
                s.missing.append(dict(q=normalize(lab), label=lab[:400], type=f.get("type"), options=f.get("options") or [], need=src.replace("hold:", "")))
            if v is not None:
                s.answers.append((lab[:160], str(v)[:300], src))
                if f.get("combo") and not f.get("options"):   # the list only loads while typing
                    h, D, mj = s.F["home"], s.F["d"], s.F["major"]; other = ("Other", r"^\s*Other\b")
                    look = [(f"{h['city']}, {h['state_full'][:3]}", rf"{re.escape(h['city'])}.*({h['state_full']}|\b{h['state']}\b)")] if v == D["home"] else \
                           [(D["school"], r"^\s*" + re.escape(D["school"])), (s.F["education"][0].get("search_as") or D["school"], re.escape(s.F["education"][0].get("search_as") or D["school"])), other] if v == D["school"] else \
                           [(mj["text"], r"^\s*" + re.escape(mj["text"]))] + [(x, r"^\s*" + re.escape(x) + r"\b") for x in mj.get("lookup") or []] + [other] if v == mj["text"] else None
                    if look and s._lookup(page, f["id"], look): continue
                if f["type"] == "yesno":
                    page.locator(f'[data-jpaf-id="{f["id"]}"]').locator("button, [data-ui=option]").filter(has_text=re.compile(rf"^\s*{v}\s*$", re.I)).first.click(timeout=4000); continue
            if v and "||" in v and f.get("combo"):   # a dropdown that takes several choices: pick them one at a time
                if sum(s._lookup(page, f["id"], [(w, r"^\s*" + re.escape(w) + r"\s*$"), (w, r"^\s*" + re.escape(w))]) for w in v.split("||") if w): continue
            if v and "||" in v and f.get("type") == "checkbox" and not f.get("boxes"):   # one field, several boxes to tick
                first = page.locator(f'[data-jpaf-id="{f["id"]}"]').first; name = first.get_attribute("name") or ""
                same = page.locator(f"input[type=checkbox][name={json.dumps(name)}]")
                texts = same.evaluate_all("a => a.map(e => ((document.querySelector(`label[for='${CSS.escape(e.id)}']`) || e.closest('label') || e.parentElement.parentElement).innerText || '').trim())")
                for i, x in enumerate(texts):
                    if any(w and x.startswith(w) for w in v.split("||")): same.nth(i).check(timeout=4000, force=True)
                continue
            if f.get("boxes"):
                want = (v or "").split("||")
                for x in f["boxes"]:   # real clicks: the form script's own ticking kept only one box per question
                    if any(w and x["options"][0].startswith(w) for w in want):
                        el = page.locator(f'[data-jpaf-id="{x["id"]}"]').first
                        try: el.check(timeout=4000)
                        except Exception:
                            if not el.is_checked(): el.evaluate("e => e.click()")
                continue
            out.append(dict(id=f["id"], value=v, source="deterministic" if v else "none", confidence=1.0, needs_review=False))
        if s.missing: raise Hold()
        return {"fields": out}

    def _lookup(s, page, fid, tries):   # type-ahead list: type it, then pick the option that matches
        el = page.locator(f'[data-jpaf-id="{fid}"]').first
        for text, want in tries:
            try:
                el.click()
                if el.input_value(): el.fill("")   # clearing an empty box presses Delete, which drops the last choice
                el.press_sequentially(text, delay=30)
                o = page.locator("[role=option]:visible", has_text=re.compile(want)).first; o.wait_for(timeout=5000); o.click(); page.wait_for_timeout(300); return True
            except Exception: pass
        try:
            if el.input_value(): el.fill("")
            page.keyboard.press("Escape")
        except Exception: pass
        return False

    def _attach_files(s, page, fields, resume, cover, result):
        need = any(f.get("type") == "file" and f.get("required") and "cover" in f"{f.get('label')} {f.get('name')} {f.get('section')}".lower() for f in fields)
        out = super()._attach_files(page, fields, resume, s.letter() if need else "", result)
        for f in fields:   # other required uploads: me/files/portfolio.pdf, me/files/transcript.pdf, or a file listed in me/uploads.yaml
            lab = f.get("label") or ""
            if f.get("type") != "file" or not f.get("required") or re.search("resume|résumé|\\bcv\\b|cover", f"{lab} {f.get('name')}", re.I): continue
            put = next((u["file"] for u in uploads() if u["job"] == s.job_id and u["q"].lower() in lab.lower()), None) or next((f"files/{k}.pdf" for k in ("portfolio", "transcript") if k in lab.lower()), None)
            if put and not (ME / put).exists(): put = None
            if not put: s.unmet.add(re.sub(r"[\s*]+", " ", lab).strip()[:80]); continue
            el = page.locator(f'[data-jpaf-id="{f["id"]}"]').first
            if lab not in s.put and el.count():
                el.set_input_files(str(ME / put)); s.put.add(lab); s.answers.insert(0, (lab[:80], Path(put).name, "file")); page.wait_for_timeout(1200)
        if s.live and out.get("resume"):   # attached too early, the page drops the file without a word: make sure its name shows
            name = Path(resume).name; body = lambda: page.evaluate("document.body.innerText").lower(); shown = lambda: name.lower() in re.sub(r"\s+", "", body())
            for n in range(4):
                for _ in range(16):
                    if shown():
                        for _ in range(30):   # Lever reads the file first and would type over our answers
                            if "analyzing resume" not in body(): break
                            page.wait_for_timeout(500)
                        return out
                    page.wait_for_timeout(500)
                f = next((x for x in s._scan(page) if x.get("type") == "file" and "cover" not in f"{x.get('label')} {x.get('name')}".lower() and re.search("resume|résumé|cv", f"{x.get('label')} {x.get('name')} {x.get('section')}", re.I)), None)
                if f:
                    el = page.locator(f'[data-jpaf-id="{f["id"]}"]').first; el.set_input_files([]); el.set_input_files(str(resume))
            if not shown(): raise RuntimeError("The resume would not attach")
        return out

def make_letter(job, F):
    def go():
        """Cover letter PDF, only made when a form requires one."""
        import subprocess
        own = ME / "letters" / (re.sub("-alt$", "", str(job.resume)) + ".txt")
        t = (own if own.exists() else ME / "letters" / "default.txt").read_text(encoding="utf-8").replace("{company}", job.company).replace("{role}", job.title)
        d = ME / "letters" / "made" / re.sub(r"\W+", "-", f"{job.company}-{job.title}")[:80]; d.mkdir(parents=True, exist_ok=True)
        (d / "letter.html").write_text(f"<meta charset=utf-8><body style='font:11.5pt/1.5 Georgia;white-space:pre-wrap;margin:0'>{html.escape(t)}", encoding="utf-8")
        subprocess.run([sys.executable, str(HERE / "pdf.py"), str(d / "letter.html"), str(d / named(F, "Cover-Letter"))], check=True, timeout=60)
        return str(d / named(F, "Cover-Letter"))
    return go

def fill(page, row, F, saved, again=True, live=True):
    """Fill the form on this page and stop. It is always dry_run, so the submit button is never clicked here."""
    if row["resume"].endswith("-alt"): F = for_alt(F)
    job = Job(row); page.set_default_timeout(20000); res = ApplyResult(False, "pending")
    f = Filler(F, saved, make_letter(job, F), dry_run=True); f.live = live; f.job_id = row["id"]; out = dict(status="error", reason="", missing=[], answers=[], shot=None)
    try:
        page.goto(row["url"], wait_until="domcontentloaded", timeout=30000)
        if "workable.com" in row["url"]:
            try: page.get_by_role("button", name="Decline all").click(timeout=8000)   # the cookie banner covers the form
            except Exception: pass
        f.apply(page, job, str(ME / "resumes" / row["resume"] / named(F, "Resume")), "", res); out["reason"] = res.message
        out["status"] = {"dry_run": "dry_ok", "failed_captcha": "by_hand", "failed_login_required": "by_hand", "failed_required_fields_unfilled": "by_hand",
                         "failed_no_resume_upload": "by_hand", "failed_resume_field_not_found": "by_hand"}.get(res.status, "error")
        if out["status"] == "dry_ok" and re.search(r"fields 0\b", out["reason"]): out["status"], out["reason"] = "error", "The form page broke while filling"
        if f.unmet and out["status"] == "dry_ok": out["status"], out["reason"] = "by_hand", "Needs a file only you have: " + "; ".join(sorted(f.unmet))
    except Hold: out["status"], out["reason"] = "needs_you", f"{len(f.missing)} question(s) for you"
    except Skip as e: out["status"], out["reason"] = "skipped", str(e)
    except Exception as e: out["status"], out["reason"] = "error", f"{type(e).__name__}: {str(e)[:200]}"
    if again and "Could not attach" in out["reason"] and not page.is_closed(): return fill(page, row, F, saved, False, live)   # slow page: one more try
    out["missing"], out["answers"] = f.missing, f.answers
    return f, out

def check(browser, row, F, saved):
    """Fill it in the background with every outgoing write blocked, so nothing about you leaves this computer."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}); install(ctx, F); page = ctx.new_page()
    try:
        _, out = fill(page, row, F, saved, live=False)
        try:
            p = ME / "shots" / (re.sub(r"\W+", "_", row["id"]) + "_check.png"); page.screenshot(path=str(p), full_page=True, timeout=10000); out["shot"] = p.name
        except Exception: pass
        return out
    finally: ctx.close()
