"""Records applications you submitted that the form window missed, from the confirmation pages in that window's own history."""
import re, shutil, sqlite3, tempfile, db
def go(): return [i for b in ("browser", "browser-redo") for i in one(db.ME / b / "Default/History")]
def one(H):
    n = []
    if not H.exists(): return n
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(H, d + "/h")
        for x in ("-wal", "-journal"):
            if (H.parent / ("History" + x)).exists(): shutil.copy(H.parent / ("History" + x), d + "/h" + x)
        v = sqlite3.connect(d + "/h").execute("select u.url, datetime(max(v.visit_time)/1000000-11644473600,'unixepoch','localtime') from visits v join urls u on u.id=v.url where u.url like '%/confirmation%' or u.url like '%/thanks%' group by u.url").fetchall()
    c = db.con()
    for u, at in v:
        g = re.search(r"greenhouse\.io/.*confirmation\?.*?for=([\w-]+).*?token=(\d+)", u); l = re.search(r"jobs\.lever\.co/([\w.-]+)/([\w-]+)/thanks", u)
        i = f"gh:{g[1]}:{g[2]}" if g else f"lever:{l[1]}:{l[2]}" if l else None
        if i and c.execute("update jobs set status='applied', reason='', applied=?, notes='You submitted it; confirmation page seen' where lower(id)=lower(?) and status!='applied'", (at, i)).rowcount: db.event(c, i, "sent", "from window history"); n.append(i)
    c.commit(); return n
if __name__ == "__main__": print(go())
