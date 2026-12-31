"""The form window, end to end, on a practice form served from this computer: it fills, never submits, and records only what you submit.
Run: .venv/bin/python tests/test_window.py"""
import http.server, os, shutil, sys, tempfile, threading
from pathlib import Path
T = Path(__file__).resolve().parent; TMP = Path(tempfile.mkdtemp()); os.environ["AUTOPILOT_ME"] = str(TMP / "me"); shutil.copytree(T / "example", TMP / "me"); sys.path.insert(0, str(T.parent))
FORM = """<!doctype html><title>Practice form</title><h1>Software Intern</h1><form action="%s"><label for=a>First Name *</label><input id=a name=first required><br><label for=b>Last Name *</label><input id=b name=last required><br>
<label for=e>Email *</label><input id=e type=email name=email required><br><label for=r>Resume *</label><input id=r type=file name=resume required><span id=n></span><br>
<label for=s>Will you require sponsorship? *</label><select id=s name=s required><option value="">Select</option><option>Yes</option><option>No</option></select><br><button type=submit>Submit application</button></form>
<script>r.onchange=()=>n.textContent=r.files[0]?.name||''; %s</script>"""
CLICK = "setInterval(()=>{ if (s.value && a.value && n.textContent) { window.t0 ??= Date.now(); if (Date.now()-t0 > 7000) document.querySelector('button').click() } }, 300)"   # stands in for you pressing Submit
got = []
class H(http.server.BaseHTTPRequestHandler):
    def log_message(s, *a): pass
    def do_GET(s):
        got.append(s.path); b = ("Thank you for applying" if s.path.startswith("/done") else FORM % (("/done", CLICK) if "yes" in s.path else ("/done", "setTimeout(()=>{}, 0)"))).encode()
        s.send_response(200); s.send_header("Content-Type", "text/html"); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start(); U = f"http://127.0.0.1:{srv.server_port}"
import db, run, engine                                  # noqa: E402
from answers import load                                # noqa: E402
from playwright.sync_api import BrowserType, sync_playwright   # noqa: E402
F = load(); d = db.ME / "resumes" / "main"; d.mkdir(parents=True)
with sync_playwright() as p: b = p.chromium.launch(); g = b.new_page(); g.set_content("resume"); g.pdf(path=str(d / engine.named(F, "Resume"))); b.close()
c = db.con()
for i, pr in (("yes", 9), ("no", 5)): c.execute("insert into jobs(id,company,board,title,url,ats,priority,status,resume) values(?,?,?,?,?,?,?,?,?)", (f"gh:{i}:1", i, i, "Software Intern", f"{U}/{i}", "gh", pr, "ready", "main"))
c.commit(); real = BrowserType.launch_persistent_context
def hidden(self, *a, **k):
    return real(self, *a, **{**k, "headless": True})
BrowserType.launch_persistent_context = hidden
def stop_when_sent():   # after the first one is recorded, end the window the way closing it would
    import time
    for _ in range(80):
        time.sleep(.5)
        if db.con().execute("select 1 from jobs where id='gh:yes:1' and status='applied'").fetchone(): time.sleep(2); os.system(f"pkill -f '{TMP}'"); return
threading.Thread(target=stop_when_sent, daemon=True).start(); run.batch(2)
R = {r["id"]: r["status"] for r in db.con().execute("select id,status from jobs")}; print(R, "confirmations:", sum(x.startswith("/done") for x in got))
ok = R == {"gh:yes:1": "applied", "gh:no:1": "ready"} and sum(x.startswith("/done") for x in got) == 1
print("window test good" if ok else "WINDOW TEST FAILED"); shutil.rmtree(TMP, ignore_errors=True); sys.exit(not ok)
