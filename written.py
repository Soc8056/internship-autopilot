"""Load me/written.yaml into the saved answers. Safe to run again after editing."""
import yaml, db
from answers import load, normalize
c = db.con(); n = 0; lost = []
for w in yaml.safe_load((db.ME / "written.yaml").read_text(encoding="utf-8")) or []:
    if w.get("skip"):   # - job: "..."  skip: "why"   drops an application you can't truthfully finish
        c.execute("update jobs set status='skipped', reason=? where instr(id,?)>0 and status!='applied'", (w["skip"], w["job"])); continue
    rows = c.execute("select distinct q.job_id,q.q from questions q where instr(q.job_id,?)>0 and lower(q.label) like lower(?)||'%'", (w["job"], w["q"])).fetchall()
    if not rows:   # optional questions are never listed as waiting: save under the start of the question instead
        rows = [dict(job_id=j["id"], q="~" + normalize(w["q"])) for j in c.execute("select id from jobs where instr(id,?)>0 and status!='applied'", (w["job"],))]
    if not rows: lost.append((w["job"], w["q"]))
    c.execute("update saved set answer=? where instr(job_id,?)>0 and substr(q,1,?)=?", (w["a"].strip(), w["job"], len(normalize(w["q"])), normalize(w["q"])))   # an edited answer replaces its older copy
    for r in rows: c.execute("insert or replace into saved values(?,?,?,?)", (r["q"], r["job_id"], w["a"].strip(), db.now())); n += 1
from run import requeue
c.commit(); print(n, "answers saved.", requeue(c, load()), "jobs have everything they were missing and go back in line"); [print("no matching question:", x) for x in lost]
