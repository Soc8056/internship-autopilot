"""List what the forms are still asking, so Claude can write the answers.
python questions.py           every held question, grouped by job
python questions.py optional  also the open-ended optional ones it left blank (not listed here by default)"""
import collections, json
import db
from answers import load
F = load(); c = db.con()
rows = c.execute("select q.*,j.company,j.title,j.url,j.path,j.resume from questions q join jobs j on j.id=q.job_id where j.status='needs_you' order by j.priority desc").fetchall()
have = {(r["q"], r["job_id"]) for r in c.execute("select q,job_id from saved")}
G = collections.OrderedDict()
for r in rows:
    if (r["q"], "") in have or (r["q"], r["job_id"]) in have or F["ask"].get(r["need"]) is not None: continue
    G.setdefault(r["job_id"], []).append(r)
facts = collections.Counter(r["need"] for v in G.values() for r in v if r["need"] not in ("question", "by_hand", "unlabeled"))
if facts: print("FACTS ONLY YOU KNOW (put them under ask: in me/profile.yaml):", ", ".join(f"{k} ({n} forms)" for k, n in facts.most_common()), "\n")
for j, v in G.items():
    r = v[0]; print(f"{j}\n  {r['company']} | {r['title']} | resume: {r['resume']} | {r['url']}")
    for q in v:
        o = [x for x in json.loads(q["options"] or "[]") if x]
        print(f"  - [{q['type']}] {q['label']}" + (f"\n      choices: {' | '.join(o[:15])}" if o else "") + ("" if q["need"] == "question" else f"\n      needs: {q['need']}"))
n = c.execute("select count(*) from jobs where status='by_hand'").fetchone()[0]
print(f"\n{len(G)} jobs waiting. {n} more need you to apply by hand (see the dashboard).")
