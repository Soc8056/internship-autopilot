"""Never submits anything itself. It finds roles, checks each form, and fills forms for you to submit.
python run.py loop       all day: find new roles, then check forms in the background (sends nothing)
python run.py batch [N]  open N filled forms in a window; you submit each one, this records it
python run.py test [N] [company]  check N forms now (sends nothing)"""
import json, re, sys, time
from playwright.sync_api import sync_playwright
import db, engine, finder, reconcile
from answers import GRAD, load

DONE = re.compile(r"successfully submitted|submitted successfully|application (has been |was |is )?(successfully )?(received|submitted|sent)|thank(s| you) for (applying|your application|submitting)|we('ve| have) received your application", re.I)

def saved_for(c, jid): return {r["q"]: r["answer"] for r in c.execute("select q,answer from saved where job_id in ('',?) order by job_id", (jid,))}

def requeue(c, F):
    """Held jobs go back in line once everything they were missing has an answer."""
    n = 0
    for r in c.execute("select id from jobs where status='needs_you'").fetchall():
        s = saved_for(c, r["id"]); qs = c.execute("select q,need from questions where job_id=?", (r["id"],)).fetchall()
        if qs and all(q["q"] in s or F["ask"].get(q["need"]) is not None for q in qs):
            c.execute("update jobs set status='queued', reason='' where id=?", (r["id"],)); n += 1
    c.commit(); return n

def align(c):
    """One graduation date per company: if any open role there needs the other date (alt in profile.yaml), every role there uses it, and gets checked again."""
    has = "select company from jobs where status!='skipped' and resume like '%-alt'"; sent = "select company from jobs where status='applied' and resume not like '%-alt'"
    n = c.execute(f"""update jobs set resume=resume||'-alt', status=case status when 'ready' then 'queued' else status end where status not in ('skipped','applied')
        and resume!='' and resume not like '%-alt' and company in ({has}) and company not in ({sent})""").rowcount
    c.commit(); return n

def pick(c, status, n, per_company):
    used = {r["board"]: r["k"] for r in c.execute("select board, count(*) k from jobs where status='applied' group by 1")}; out = []
    extra = " or (status='error' and tries<2 and tried<datetime('now','localtime','-20 hours'))" if status == "queued" else ""
    for r in c.execute(f"select * from jobs where status=?{extra} order by priority desc, posted desc", (status,)):
        if used.get(r["board"], 0) >= per_company: continue
        if status == "ready": used[r["board"]] = used.get(r["board"], 0) + 1
        out.append(dict(r))
        if len(out) >= n: break
    return out

def record(c, r, o, kind):
    c.execute("delete from questions where job_id=?", (r["id"],))
    for m in o["missing"]: c.execute("insert or replace into questions values(?,?,?,?,?,?)", (r["id"], m["q"], m["label"], m["type"], json.dumps(m["options"]), m["need"]))
    st = "ready" if o["status"] == "dry_ok" else o["status"]; why = "" if st == "ready" else o["reason"][:400]
    if any(m["need"] == "by_hand" for m in o["missing"]): st, why = "by_hand", "Has a legal document or ID field only you should sign"
    if st == "skipped" and GRAD in why and load()["alt"] and not r["resume"].endswith("-alt"):   # try again with the other graduation date
        c.execute("update jobs set resume=resume||'-alt' where id=?", (r["id"],)); st, why = "queued", "trying again with your other graduation date"
    c.execute("update jobs set status=?, reason=?, shot=coalesce(?,shot), tried=?, tries=tries+1 where id=?", (st, why, o["shot"], db.now(), r["id"]))
    db.event(c, r["id"], f"{kind} {o['status']}", json.dumps(o["answers"])); c.commit(); return st

def check(c, rows, F):
    tally = {}
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        for r in rows:
            o = engine.check(b, r, F, saved_for(c, r["id"])); st = record(c, r, o, "check"); tally[st] = tally.get(st, 0) + 1
            print(f"{st:10} {r['company']} | {r['title'][:60]} | {o['reason'][:120]}", flush=True)
        b.close()
    return tally

TO_SUBMIT = """() => { const b=[...document.querySelectorAll('button,input[type=submit]')].filter(x=>x.offsetParent && /submit/i.test(x.innerText||x.value||'')).pop(); if(b) b.scrollIntoView({block:'center'}); }"""
WAIT = "<title>Internship forms</title><body style='font:22px system-ui;padding:60px'><p>Filling the next forms. They open by themselves, so keep this window open.</p><p>For each one: look it over, press Submit, solve the check if it shows one. The next form comes up by itself.</p><p>Close a tab to skip that job. Close the window to stop.</p>"

# Each page reports its own "thank you" text the moment it appears, so a tab sent and closed while others are filling still counts.
WATCH = "(() => { if (window !== top) return; const re = /%s/i; let was = null; setInterval(() => { const on = !!document.body && re.test(document.body.innerText); if (on && was !== true && window.__formSent) window.__formSent(); was = on; }, 400); })()" % DONE.pattern
THANKS = re.compile(r"/(thanks|confirmation|thank-you)\b")

def batch(n, only=None):
    """Opens n filled forms, then the next n once those are done, until you close the window. You press Submit; this never does.
    only: just these job ids, in this order, in a second window with its own profile (for redoing forms while the main window is still open)."""
    side = "-redo" if only else ""; lock = db.lock(f"batch{side}.lock")
    if not lock: return print("A form window is already open.")
    F = load(); c = db.con(); seen = set()
    def show(tabs):
        try: tabs[0][1].bring_to_front(); tabs[0][1].evaluate(TO_SUBMIT)
        except Exception: pass
    ready, sent = {}, set()   # tab -> its text once filled; tabs that showed a confirmation
    def told(page):
        if page in ready and not DONE.search(ready[page]): sent.add(page)
    def closed(r, pg):
        """A closed tab: sent if it showed a confirmation, otherwise a pass. A closed window leaves the rest ready."""
        if pg in sent: c.execute("update jobs set status='applied', reason='', applied=? where id=?", (db.now(), r["id"])); db.event(c, r["id"], "sent", "tab closed after its confirmation")
        elif ctx.pages: c.execute("update jobs set priority=priority-60 where id=?", (r["id"],)); db.event(c, r["id"], "you closed it")
        c.commit()
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(db.ME / f"browser{side}"), headless=False, no_viewport=True); home = ctx.pages[0] if ctx.pages else ctx.new_page()
        ctx.expose_binding("__formSent", lambda src: told(src["page"])); ctx.add_init_script(WATCH)
        def say(k): db.put(c, "batch" + side, dict(k, at=time.time())); c.commit()
        try:
            home.set_content(WAIT)
            while ctx.pages:
                rows = [r for r in pick(c, "ready", 9999, 99 if only else F["schedule"]["per_company"]) if r["id"] not in seen and (not only or r["id"] in only)]; tabs = []
                rows = (sorted(rows, key=lambda r: only.index(r["id"])) if only else rows)[:n]
                if not rows: break
                for i, r in enumerate(rows):
                    seen.add(r["id"]); say(dict(state="filling", done=i, total=len(rows)))
                    pg = ctx.new_page(); f, o = engine.fill(pg, r, F, saved_for(c, r["id"]))
                    if pg.is_closed():   # you closed the tab while it was filling: a pass, not an error
                        time.sleep(1)
                        if not ctx.pages: break
                        c.execute("update jobs set priority=priority-60 where id=?", (r["id"],)); db.event(c, r["id"], "you closed it"); c.commit(); continue
                    if o["status"] != "dry_ok": record(c, r, o, "batch"); pg.close(); continue
                    before = pg.evaluate("document.body.innerText"); ready[pg] = before; tabs.append((r, pg, before))
                    pg.on("framenavigated", lambda f, pg=pg: sent.add(pg) if f == pg.main_frame and THANKS.search(f.url) else None)
                show(tabs)
                while tabs:
                    say(dict(state="open", left=len(tabs), total=len(rows))); time.sleep(1.5); keep = []
                    for r, pg, before in tabs:
                        if pg.is_closed():
                            time.sleep(1); closed(r, pg); continue
                        try: t = pg.evaluate("document.body ? document.body.innerText : ''")
                        except Exception: keep.append((r, pg, before)); continue
                        if (DONE.search(t) and not DONE.search(before)) or THANKS.search(pg.url):
                            try: s = re.sub(r"\W+", "_", r["id"]) + "_sent.png"; pg.screenshot(path=str(db.ME / "shots" / s), full_page=True)
                            except Exception: s = None
                            c.execute("update jobs set status='applied', reason='', applied=?, shot=coalesce(?,shot) where id=?", (db.now(), s, r["id"])); db.event(c, r["id"], "sent"); c.commit(); pg.close(); continue
                        keep.append((r, pg, before))
                    if keep and len(keep) < len(tabs): show(keep)
                    tabs = keep
        except Exception as e: db.event(c, "", "batch ended", repr(e))
        finally:
            say(dict(state="idle"))
            try: ctx.close()
            except Exception: pass

def tick():
    F = load(); S = F["schedule"]; c = db.con(); d, h = time.strftime("%Y-%m-%d"), time.localtime().tm_hour
    db.put(c, "last_tick", db.now()); c.commit()
    if S["paused"] or not (str(S["first_day"]) <= d <= str(S["stop_after"])) or not S["start_hour"] <= h < S["end_hour"]: return
    if (db.get(c, "last_find") or {}).get("at", "")[:10] != d:
        try: finder.run()
        except Exception as e: db.event(c, "", "find failed", repr(e)); c.commit()
    try: reconcile.go()
    except Exception as e: db.event(c, "", "reconcile failed", repr(e)); c.commit()
    align(c); requeue(c, F); rows = pick(c, "queued", S["per_check"], S["per_company"])
    if rows: check(c, rows, F)

if __name__ == "__main__":
    a = sys.argv[1:] or ["test"]
    if a[0] == "loop":
        only = db.lock("loop.lock")
        if not only: sys.exit("Already running.")
        nxt = 0
        while True:   # short sleeps so it notices when the computer wakes up
            if time.time() >= nxt:
                nxt = time.time() + 900
                try: tick()
                except Exception as e: print(db.now(), "tick failed:", repr(e), flush=True)
            time.sleep(30)
    elif a[0] == "batch": batch(min(int(a[1]) if len(a) > 1 else 10, 15), a[2:])
    else:
        c = db.con(); like = f"%{a[2]}%" if len(a) > 2 else "%"
        print(check(c, [dict(r) for r in c.execute("select * from jobs where status in ('queued','ready') and company like ? order by priority desc limit ?", (like, int(a[1]) if len(a) > 1 else 3))], load()))
