"""Dashboard at http://127.0.0.1:5055 . Only this computer can open it."""
import json, os, re, subprocess, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import db
from answers import BOOL, load
from run import requeue
ASK = BOOL | {"grad_term", "gpa", "start_date", "end_date", "pay_text", "permanent_state"}
PORT = int(os.environ.get("AUTOPILOT_PORT") or 5055); HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
REPLY = ["none", "replied", "assessment", "interview", "offer", "rejected"]
STATUS = ["ready", "applied", "skipped", "by_hand"]

def state():
    c = db.con(); F = load(); q = lambda s, *a: [dict(r) for r in c.execute(s, a)]
    jobs = q("select id,company,title,loc,url,ats,path,priority,status,reason,applied,shot,reply,reply_at,notes,posted from jobs order by coalesce(applied,'') desc, priority desc")
    held = q("select q.job_id,q.q,q.label,q.type,q.options,q.need,j.company,j.title from questions q join jobs j on j.id=q.job_id where j.status='needs_you'")
    sv = {(r["q"], r["job_id"]) for r in q("select q,job_id from saved")}
    held = [h for h in held if (h["q"], "") not in sv and (h["q"], h["job_id"]) not in sv and F["ask"].get(h["need"]) is None]
    return dict(jobs=jobs, held=held, ask={k: F["ask"].get(k) for k in ASK}, bools=sorted(BOOL), schedule={k: str(v) if not isinstance(v, (bool, int)) else v for k, v in F["schedule"].items()},
                last_tick=db.get(c, "last_tick"), last_find=db.get(c, "last_find"), now=db.now(),
                batch=(lambda b: b if b and b.get("state") != "idle" and time.time() - b["at"] < 90 else None)(db.get(c, "batch")))

def act(d):
    c = db.con(); k = d.get("do")
    if k == "ask" and d["key"] in ASK:
        a = db.get(c, "ask", {}); v = d["value"]
        a[d["key"]] = (v if isinstance(v, bool) else None) if d["key"] in BOOL else (str(v).strip()[:200] or None); db.put(c, "ask", a)
    elif k == "pause": s = db.get(c, "schedule", {}); s["paused"] = bool(d["value"]); db.put(c, "schedule", s)
    elif k == "batch":
        subprocess.Popen([sys.executable, str(db.HERE / "run.py"), "batch", str(int(d.get("n", 10)))], cwd=db.HERE, start_new_session=True,
                         stdout=open(db.ME / "logs" / "batch.log", "a"), stderr=subprocess.STDOUT); time.sleep(1.5)
    elif k == "answer" and str(d["answer"]).strip():
        c.execute("insert or replace into saved values(?,?,?,?)", (d["q"], d.get("job_id") or "", str(d["answer"]).strip()[:5000], db.now()))
    elif k == "reply" and d["value"] in REPLY: c.execute("update jobs set reply=?, reply_at=? where id=?", (d["value"], db.now(), d["id"]))
    elif k == "status" and d["value"] in STATUS:
        c.execute("update jobs set status=?, reason='set by you', applied=case when ?='applied' then coalesce(applied,?) else applied end where id=?", (d["value"], d["value"], db.now(), d["id"]))
    elif k == "notes": c.execute("update jobs set notes=? where id=?", (str(d["value"])[:2000], d["id"]))
    else: raise ValueError("bad action")
    db.event(c, d.get("id") or d.get("job_id") or "", "you: " + k, json.dumps(d)); c.commit(); requeue(c, load())

class H(BaseHTTPRequestHandler):
    def log_message(s, *a): pass
    def out(s, code, body, typ="application/json"):
        b = body if isinstance(body, bytes) else body.encode(); s.send_response(code)
        for k, v in {"Content-Type": typ, "Content-Length": len(b), "Cache-Control": "no-store", "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff"}.items(): s.send_header(k, str(v))
        s.end_headers(); s.wfile.write(b)
    def do_GET(s):
        if s.headers.get("Host") not in HOSTS: return s.out(403, "{}")
        if s.path == "/": return s.out(200, (db.HERE / "dashboard.html").read_bytes(), "text/html; charset=utf-8")
        if s.path == "/api": return s.out(200, json.dumps(state()))
        m = re.fullmatch(r"/shot/([\w.-]+\.png)", s.path); p = db.ME / "shots" / m.group(1) if m else None
        return s.out(200, p.read_bytes(), "image/png") if p and p.is_file() else s.out(404, "{}")
    def do_POST(s):   # other websites open in your browser can't press buttons here
        if s.headers.get("Host") not in HOSTS or s.headers.get("X-Autopilot") != "1" or s.headers.get("Origin", "").removeprefix("http://") not in HOSTS: return s.out(403, "{}")
        try: act(json.loads(s.rfile.read(min(int(s.headers.get("Content-Length") or 0), 20000)))); s.out(200, json.dumps(state()))
        except Exception as e: s.out(400, json.dumps({"error": str(e)}))
if __name__ == "__main__": ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
