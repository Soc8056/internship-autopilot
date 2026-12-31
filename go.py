"""One command for everything. Needs only Python 3.10 or newer to begin with.

  python3 go.py install            set up the project folder and its browser (once)
  python3 go.py doctor             check that your information is complete
  python3 go.py resume             build resume PDFs from me/resume.yaml
  python3 go.py find               look for new internships now
  python3 go.py check [N] [name]   fill N forms in the background to test them (sends nothing)
  python3 go.py questions          what the forms still ask
  python3 go.py answers            load me/written.yaml, then recheck those forms with: check
  python3 go.py lookup "Figma"     which job board a company uses
  python3 go.py posting <job id>   print a posting's text
  python3 go.py status             counts so far
  python3 go.py forms [N]          open N filled forms for you to submit (same as the dashboard button)
  python3 go.py start | stop       the background loop and the dashboard at http://127.0.0.1:5055
  python3 go.py test               check the answer rules against a made-up student"""
import os, shutil, signal, subprocess, sys, time, urllib.request, webbrowser
from pathlib import Path
HERE = Path(__file__).resolve().parent; ME = Path(os.environ.get("AUTOPILOT_ME") or HERE / "me")
PY = HERE / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"); URL = f"http://127.0.0.1:{os.environ.get('AUTOPILOT_PORT') or 5055}/"
RUN = {"doctor": ["doctor.py"], "resume": ["resume.py"], "find": ["finder.py"], "check": ["run.py", "test"], "questions": ["questions.py"], "answers": ["written.py"],
       "lookup": ["finder.py", "lookup"], "posting": ["finder.py", "posting"], "test": ["tests/test_answers.py"], "forms": ["run.py", "batch"]}

def install():
    if sys.version_info < (3, 10): sys.exit("Needs Python 3.10 or newer. Get it from python.org, then run this again.")
    if not PY.exists(): print("Making the project's own Python folder..."); subprocess.run([sys.executable, "-m", "venv", str(HERE / ".venv")], check=True)
    subprocess.run([str(PY), "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", str(HERE / "requirements.txt")], check=True)
    print("Getting the browser it fills forms in (a few hundred MB)..."); subprocess.run([str(PY), "-m", "playwright", "install", "chromium"], check=True)
    for f in (HERE / "templates").rglob("*"):   # never overwrites anything you already have
        t = ME / f.relative_to(HERE / "templates")
        if f.is_file() and not t.exists(): t.parent.mkdir(parents=True, exist_ok=True); shutil.copy(f, t)
    (ME / "files").mkdir(exist_ok=True); print(f"Installed. Your information goes in {ME}. Next: fill it in (CLAUDE.md explains how), then: python3 go.py doctor")

def up():
    try: urllib.request.urlopen(URL, timeout=2); return True
    except Exception: return False

def start():
    if subprocess.run([str(PY), str(HERE / "doctor.py")], cwd=HERE).returncode: sys.exit("Not started. Fix the lines above first.")
    quiet = {"creationflags": 0x00000008 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
    for name, a in (("dashboard", ["dashboard.py"]), ("loop", ["run.py", "loop"])):
        if name == "dashboard" and up(): continue
        p = subprocess.Popen([str(PY), str(HERE / a[0]), *a[1:]], cwd=HERE, stdout=open(ME / "logs" / f"{name}.log", "a"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **quiet)
        time.sleep(1)
        if p.poll() is None: (ME / "logs" / f"{name}.pid").write_text(str(p.pid))   # a second copy exits by itself
    for _ in range(20):
        if up(): break
        time.sleep(.5)
    print(f"Running. Dashboard: {URL}"); os.environ.get("AUTOPILOT_PORT") or webbrowser.open(URL)

def stop():
    for name in ("loop", "dashboard"):
        f = ME / "logs" / f"{name}.pid"
        if not f.exists(): continue
        try: os.kill(int(f.read_text()), signal.SIGTERM); print("stopped the", name)
        except OSError: print("the", name, "was not running")
        f.unlink()

def status():
    code = "import db;c=db.con();print({r[0]:r[1] for r in c.execute('select status,count(*) from jobs group by 1')});print('last look for jobs:',db.get(c,'last_find'));print('last check:',db.get(c,'last_tick'))"
    subprocess.run([str(PY), "-c", code], cwd=HERE)

if __name__ == "__main__":
    a = sys.argv[1:]; k = a[0] if a else ""
    if k == "install": install()
    elif not PY.exists() and k: sys.exit("Run this first: python3 go.py install")
    elif k in ("start", "stop", "status"): globals()[k]()
    elif k in RUN: sys.exit(subprocess.run([str(PY), str(HERE / RUN[k][0]), *RUN[k][1:], *a[1:]], cwd=HERE).returncode)
    else: print(__doc__)
