import json, os, sqlite3, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
ME = Path(os.environ.get("AUTOPILOT_ME") or HERE / "me").resolve()   # everything about you lives here, and git ignores it
for d in ("logs", "shots"): (ME / d).mkdir(parents=True, exist_ok=True)
SCHEMA = """
create table if not exists jobs(
  id text primary key, company text, board text, title text, loc text, url text, ats text, path text,
  posted text, added text, priority int, top34 int default 0,
  status text default 'queued',   -- queued applied check needs_you by_hand skipped error
  reason text default '', resume text, tried text, tries int default 0, applied text, shot text,
  reply text default 'none',      -- none replied assessment interview rejected offer
  reply_at text, notes text default '');
create table if not exists questions(job_id text, q text, label text, type text, options text, need text, primary key(job_id,q));
create table if not exists saved(q text, job_id text default '', answer text, at text, primary key(q,job_id));
create table if not exists events(at text, job_id text, kind text, detail text);
create table if not exists meta(k text primary key, v text);
create index if not exists js on jobs(status, priority);
"""
def now(): return time.strftime("%Y-%m-%d %H:%M:%S")
def con():
    c = sqlite3.connect(ME / "autopilot.db", timeout=30); c.row_factory = sqlite3.Row
    c.executescript(SCHEMA); return c
def event(c, job_id, kind, detail=""): c.execute("insert into events values(?,?,?,?)", (now(), job_id, kind, str(detail)[:1500]))
def lock(name):
    """An open file only one process can hold. None if another process already has it."""
    f = open(ME / "logs" / name, "w")
    try:
        if os.name == "nt":
            import msvcrt; msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl; fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError: f.close(); return None
def get(c, k, d=None):
    r = c.execute("select v from meta where k=?", (k,)).fetchone(); return json.loads(r["v"]) if r else d
def put(c, k, v): c.execute("insert or replace into meta values(?,?)", (k, json.dumps(v)))
