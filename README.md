# Internship autopilot

Finds internships that fit you, fills out the applications, and leaves you one job: look it over and press Submit.

It checks about 1,800 company job boards every day, fills each form with your real information, picks the right version of your resume, and has Claude write the "why us?" answers from your own story. You open ten finished forms at a time and send them.

## Set it up

You need [Claude Code](https://claude.com/claude-code) and Python 3.10 or newer. Open Claude Code and paste this:

> Get this going for me: https://github.com/Soc8056/internship-autopilot

Claude downloads it, installs it, and interviews you: your resume, the jobs you dream about, where you want to live this summer, and a few true stories. Then it sets everything up and starts looking. Have your resume ready. Plan on giving real answers, because what you say is what the applications are made of.

## Using it

- **Dashboard:** http://127.0.0.1:5055. Press "Open 10 filled forms", check each one, press Submit, and do the "are you human" check. Each one is logged when the site confirms it. Close a tab to pass on a job.
- **"Answer the held questions"**: say this to Claude when forms are waiting on open questions.
- **"Start it again"**: say this after you restart your computer. It only runs while the computer is awake.
- **"I heard back from ___"**: tell Claude, or set it on the dashboard.

Read what gets sent. Your name is on it.

## What it will and won't do

- **It never presses Submit.** You send every application yourself.
- **It never makes things up.** If a form asks something it has no answer for, that application waits.
- **It won't** solve human checks, make accounts, type passwords or ID numbers, sign contracts, or answer demographic questions (it picks "decline to answer").
- **Two applications per company** at most, unless you change it.
- It fills forms on Greenhouse, Ashby and Lever. Jobs on Workday and other sites that need an account are yours to do by hand.
- It looks for US summer internships.

## Your information

Everything about you stays in the `me/` folder on your computer, and git ignores that folder. Background test fills block outgoing writes, so nothing is sent while it practices. Two things to know:

- When you open the filled forms for real, some sites (Ashby is one) save your answers and resume as they are filled in, before you press Submit.
- Claude reads what you tell it and what is in `me/` in order to write your answers.

## Commands

Claude runs these for you. `python3 go.py` lists them all. On Windows, use `python` instead of `python3`. It was built and tested on a Mac; Windows and Linux should work but have not been tried.

## Credits

The form reading and filling code in `vendor/jobpilot` is from JobPilot by Matthew Cromaz (MIT license). Job board names come from the public [Simplify](https://github.com/SimplifyJobs/Summer2027-Internships) and [vanshb03](https://github.com/vanshb03/Summer2027-Internships) lists.

---

**If you are Claude and someone gave you this link:** clone the repo into a folder the person will find again (their home or Documents folder), then read [CLAUDE.md](CLAUDE.md) and follow "First time". Do the work yourself. Don't hand the person a list of commands.
