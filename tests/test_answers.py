"""Wrong answers would quietly kill or falsify an application. Uses a made-up student, never your data. Run: python3 go.py test"""
import copy, os, shutil, sys, tempfile
from pathlib import Path
T = Path(__file__).resolve().parent; TMP = tempfile.mkdtemp(); os.environ["AUTOPILOT_ME"] = str(Path(TMP) / "me"); shutil.copytree(T / "example", Path(TMP) / "me"); sys.path.insert(0, str(T.parent))
from answers import GRAD, answer, derive, for_alt, load   # noqa: E402
import finder   # noqa: E402
F = load(); YN = ["Yes", "No"]; bad = n = 0
def who(ask={}, alt=False, **over):
    G = copy.deepcopy(F); G["ask"].update(ask); G.update(over); derive(G); return for_alt(G) if alt else G
def t(label, want, opts=None, typ=None, G=None, company="Acme", **more):
    global bad, n
    n += 1; v, s = answer(dict(label=label, options=opts, type=typ or ("select" if opts else "text"), **more), {"company": company}, G or F)
    got = v if v is not None else s
    if got != want: bad += 1; print("FAIL", label[:90], "| want", want, "| got", got)
def same(what, got, want):
    global bad, n
    n += 1
    if got != want: bad += 1; print("FAIL", what, "| want", want, "| got", got)
BLANK = who({k: None for k in F["ask"]}); ALT = who(alt=True)
VISA = who(work_authorization={"authorized_to_work_us": True, "requires_sponsorship": True, "citizenship": "F-1 student"})
SENIOR = who({"grad_term": "May 2027"}, class_standing="senior")

# signatures, contracts, secrets: never answered
t("By typing my name below, I confirm that the facts set forth in this application are true", "skip")
t("I agree to be bound by the Applicant Non-Disclosure Agreement", "hold:by_hand", YN); t("Social Security Number", "hold:by_hand")
# work authorization
t("Will you now or in the future require sponsorship for employment visa status (e.g., H-1B visa status)?", "No", YN)
t("Are you authorized to work in the US without sponsorship?", "Yes", YN); t("Are you legally authorized to work in the United States?", "Yes", YN)
t("Are you legally authorized to work in Peru?", "hold:question", YN); t("Are you currently in student (F-1) status and/or have work authorization under CPT?", "No", YN)
t("Will you now or in the future require sponsorship for employment visa status?", "Yes", YN, G=VISA); t("Are you authorized to work in the US without sponsorship?", "No", YN, G=VISA)
t("What is your work authorization status?", "hold:question", ["U.S. citizen", "Permanent resident"], G=VISA); t("Are you legally authorized to work in the United States?", "Yes", YN, G=VISA)
t("Are you a U.S. person under ITAR?", "hold:question", YN, G=VISA); t("Are you a U.S. person under ITAR?", "Yes", YN)
# consents
t("I have read and agree to the Privacy Notice", "Yes", YN); t("I have read and agree to the Privacy Notice", "hold:consents_ok", YN, G=BLANK)
t("Would you like to receive SMS updates?", "No", YN); t("Phone Number", "No - I do not consent to receiving text messages", ["Yes - I consent to receiving text messages", "No - I do not consent to receiving text messages"], "radio")
t("Gender", "Decline to self-identify", ["Male", "Female", "Decline to self-identify"])
t("Are you bound by a non-compete?", "No", YN); t("Are you bound by a non-compete?", "hold:no_noncompete", YN, G=BLANK); t("Are you bound by a non-compete?", "Yes", YN, G=who({"no_noncompete": False}))
t("Are you at least 18 years of age?", "Yes", YN); t("Are you at least 18 years of age?", "hold:over_18", YN, G=BLANK)
# places
t("Location (City)*", "Denver, Colorado", combo=True); t("Where are you currently located?", "Denver, Colorado"); t("City", "Denver"); t("State", "Colorado"); t("State", "CO", ["CA", "CO", "MI"])
t("Which office location do you prefer?", "Chicago or New York, open to others"); t("Which office location do you prefer?", "New York City", ["Austin", "New York City"])
t("Are you able to work on-site in New York?", "Yes, I will relocate", ["Yes, I already live in or near New York", "Yes, I will relocate", "No"])
t("Are you able to work on-site in New York?", "hold:relocate_ok", YN, G=BLANK); t("Are you able to work on-site in New York?", "hold:question", YN, G=who({"relocate_ok": False}))
t("Do you live within commuting distance of our office?", "hold:question", YN); t("What country are you applying from?", "United States")
# school
t("From the dropdown menu below, please select the college or university you are currently attending", "University of Michigan", combo=True)
t("School", "University of Michigan", ["Ohio State University", "University of Michigan", "Other"]); t("Are you currently enrolled in a university?", "Yes", YN)
CAMPUS = ["Michigan State University", "University of Michigan - Ann Arbor", "University of Michigan - Flint", "Other - School Not Listed"]; LONG = 'Which university are you currently attending or did you last attend? Please select "Other" if your school is not listed.'
t(LONG, "hold:question", CAMPUS); t(LONG, "University of Michigan - Ann Arbor", CAMPUS, G=who(education=[dict(F["education"][0], search_as="University of Michigan - Ann Arbor")])); t(LONG, "Other", ["Ohio State University", "Other"])
t("What is your major?", "Computer Science"); t("Major", "Computer Science", ["Computer Engineering", "Computer Science", "Other"]); t("Discipline", "Engineering", ["Engineering", "Art", "Other"]); t("Discipline", "Other", ["Finance", "Other"]); t("What is your minor?", "Economics")
t("Are you currently pursuing a Major in one of the following disciplines: Computer Science?", "Yes", YN); t("Are you currently pursuing a degree in Mechanical Engineering or Physics?", "skipjob:wants a specific major", YN)
t("Please confirm you are currently enrolled in a Master's or PhD program.", "skipjob:wants graduate students", YN)
t("What is your current GPA?", "3.5 - 4.0", ["Below 3.0", "3.0 - 3.49", "3.5 - 4.0"]); t("Undergraduate GPA", "3.52"); t("What is your GPA?", "hold:gpa", G=BLANK); t("What is your current GPA?", "3.0 - 3.49", ["Below 3.0", "3.0 - 3.49", "3.5 - 4.0"], G=who({"gpa": "3.49"}))
t("Class standing", "Sophomore", ["Freshman", "Sophomore", "Junior", "Senior"]); t("Class standing", "Junior", ["Freshman", "Sophomore", "Junior", "Senior"], G=ALT)
t("What is your highest level of education completed?", "Some College", ["High School", "Some College", "Bachelor's Degree"])
# graduation dates
t("What is your expected graduation date?", "Spring 2029", ["Spring 2029", "Fall 2029"]); t("What is your expected graduation date?", "May 2029"); t("Expected graduation year", "2029"); t("What is your expected graduation date?", "hold:grad_term", G=BLANK)
t("What is your expected graduation date?", "skipjob:" + GRAD, ["Fall 2027", "Spring 2028"]); t("What is your expected graduation date?", "Spring 2028", ["Fall 2027", "Spring 2028"], G=ALT)
t("What is your expected graduation date?", "2028 or later", ["2026", "2027", "2028 or later"])
C = "I confirm that I am currently enrolled in my Bachelor's or Master's program and will graduate no later than August 2028."
t(C, "skipjob:" + GRAD, YN); t(C, "Yes", YN, G=ALT); t("Will you be graduating before Sept 2028?", "No", YN)
t("Are you currently a rising senior?", "skipjob:" + GRAD, YN); t("Are you currently a rising senior?", "Yes", YN, G=ALT); t("Are you currently a rising junior or senior?", "Yes", YN)
t("Do you intend to return to a degree program after the internship?", "Yes", YN); t("Do you intend to return to a degree program after the internship?", "No", YN, G=SENIOR)
# dates, pay, work history
t("Earliest start date. If applying for an internship, include your available dates.", "May 24, 2027 to August 20, 2027, full time"); t("What is your desired salary?", "Open to the standard rate for this internship")
t("Have you ever worked for Acme?", "No", YN); t("Have you ever worked for Example Library?", "hold:question", YN, company="Example Library"); t("How did you hear about us?", "Company Website", ["LinkedIn", "University Careers Page", "Company Website"])
# open questions wait for a real answer
t("Why do you want to work at Acme?", "hold:question", typ="textarea"); t("Tell us about yourself", F["bank"][0]["answer"], typ="textarea")
t("Please follow this link (https://www.db-fiddle.com/f/x/0) and fork the dataset. Provide the link to your solution.", "skipjob:asks for a skills test")

# the job finder
R = finder.rules(); J = lambda title, loc="Chicago, IL": dict(title=title, loc=loc, ats="gh", board="x", posted="2027-01-01")
def path(title, loc="Chicago, IL"): j = J(title, loc); return finder.title_ok(j, R) or j["path"]["name"]
for title, want in [("Software Engineer Intern (Summer 2027)", "Software"), ("Product Manager Intern", "Product"), ("Software Product Manager Intern", "Software"), ("Mechanical Engineering Intern", "not one of your paths"), ("Hardware Product Intern", "belongs to a field you did not pick"),
                    ("Software Engineer", "not an internship"), ("Software Intern, Insurance", "not a fit"), ("Software Engineer Intern, PhD", "not a fit"), ("Software Intern, Fall 2026", "another year"), ("Marketing Intern", "not one of your paths")]: same(title, path(title), want)
same("London", path("Software Intern", "London, UK"), "outside the US")
for text, want in [("Expected graduation between December 2028 and June 2029.", None), ("Must graduate by June 2028.", "alt"), ("Graduating in 2027.", "asks for a different graduation date"), ("Open to rising seniors.", "alt"), ("Build things with us.", None), ("Graduating in 2028 or later.", None), ("Currently pursuing a PhD in physics.", "wants graduate students")]: same(text, finder.desc_ok(text, R), want)
shutil.rmtree(TMP, ignore_errors=True); print(f"all {n} good" if not bad else f"{bad} of {n} failed"); raise SystemExit(bool(bad))
