# Tradecraft

A private desk for building a name in security and AI. It does six things every
morning:

1. **The opportunity desk.** Calls for papers and talks, journals and DOIs, grants and
   fellowships, bug bounties and AI red-team competitions, research leads from new
   AI-stack advisories, named-credit contributions (MITRE ATT&CK, ATLAS, OWASP, Sigma,
   DFIR tools), open federal comment periods, live journalist requests, bylines, boards
   and committees, teaching and paid expert work. Each item gets a **Standing** score:
   what it does for your name.
2. **Jobs.** Senior-and-above remote roles in DFIR, detection, threat intelligence,
   offensive security, security leadership, AI security, AI governance and applied AI,
   with clearance and pay-floor flags. Every job is scored against your record and gets
   a **roadmap to hire**.
3. **Doctoral watch.** The AI, cybersecurity and DBA programs on the list, with each
   program's key pages checked daily for changes, plus a daily research sweep written by
   a scheduled task.
4. **Adjunct watch.** Part-time teaching posts in cybersecurity and AI security that pass
   the filters at the top of `curated/adjunct.toml`: remote posts at public and nonprofit
   secular schools, and on-campus posts only at IU Indianapolis and Purdue in Indianapolis.
   A second scheduled task searches for new and closed postings each day and keeps the
   list current.

5. **Board sweep.** The Boards tab lists open seats first, then the standing routes and
   resources that lead to them, with filters for remote or Indianapolis seats, for paid or
   volunteer seats, and for seats that expect donations. A third scheduled task searches
   for new and closed seats each day. The page says when that task last reported and shows
   a warning when it has been quiet for more than two days.
6. **Nonprofit help.** The Nonprofits tab lists open volunteer roles, programs to join,
   organizations worth contacting and nonprofit board seats, ranked by Match instead of
   Standing. Match adds skills used, the organization's need, whether you can start now and
   whether it is close to home; time asked is shown and never lowers it. The contribution log
   on that tab is stored in your browser only, with a CSV copy you can download and restore.

## Standing

Standing is 0–100 and is the sum of five parts, all visible on the page:

| Part | Max | What it measures |
|---|---|---|
| Prestige | 30 | Tier of the host: flagship (Black Hat, USENIX, MITRE, Lawfare), strong, or community |
| Credit | 20 | What you walk away with: a title, a paper or DOI, a talk, a CVE, a byline, named credit, a quote |
| Reach | 15 | Who sees it: niche, the field, or the broad public |
| Fit | 20 | AI × security together scores highest; DFIR, policy and Indianapolis add to it |
| Ease | 12 | Hours beat months; remote helps; a fee costs points |

Pay never filters the desk. Volunteer, nonprofit and unpaid opportunities stay in.

## The job rules

- **Level:** senior, staff, principal, lead, manager, director and executive titles are
  kept; junior, associate, I/II and tier 1–2 are dropped. Titles with no stated level are
  kept and flagged `level-unstated`.
- **Remote only** (`profile.remote_only`); set `keep_near_home = true` to also keep
  Indianapolis-metro hybrid and on-site roles.
- **Pay floor** $125,000 (`profile.salary_floor`), for job listings only. Jobs whose top of
  range annualizes below it are flagged `below-floor` and ranked down.
- **Clearance:** jobs that require a clearance are kept, flagged `clearance-required`, and
  can be hidden with one switch. `clearance-preferred` is flagged but not penalized.
- **AI × security:** a job that lands in an AI lane and a security lane, or whose title
  carries both, is marked and ranked up.

## Fit and the roadmap to hire

`profile.toml` is your record: résumé-level facts only, because the repository is
public. `roadmap.toml` is what the roadmap reasons with: skills and their status against
your record, the action that closes each gap with an effort estimate, résumé lines,
interview story seeds, job families and the fixed items of the plan.

- **Fit** (0–100) adds the lane, the parts of your record the posting asks for, held
  credentials, the level against yours (next step, lateral or stretch), remote, appointment
  type and pay, and subtracts gaps, a required clearance, recruiters and staleness. A long
  road on the roadmap lowers it too.
- **Roadmap to hire** (`tradecraft/roadmap.py`) reads each posting's own requirement and
  preference lists, splits them into single requirements and marks each one met, partly
  met, in progress, missing or a blocker. Each job gets a verdict (apply now; apply now and
  close a gap in parallel; build toward it; not your road; read the posting), the ordered
  moves that close its gaps, a headline, résumé lines and interview stories chosen for it,
  the posting's own words your record supports, logistics, and any required lines the
  engine couldn't read.
- **The Roadmap tab** adds them up: postings at your next levels and how many are ready,
  your next titles by kind of work, the single moves that would open the most postings,
  the most common gaps, and a dated plan.

Edit the two TOML files to correct the record; every roadmap re-runs the next morning.
Per-job roadmaps are written beside the page as `roadmaps.json` and loaded when first opened.

## Run it

Python 3.11+, plus PyYAML for two conference-deadline feeds.

```powershell
pip install -r requirements.txt
$env:TRADECRAFT_CONTACT = "you@example.com"   # goes in the User-Agent
$env:GITHUB_TOKEN = "..."                       # raises GitHub API limits for advisories and issues
python -m tradecraft.pipeline                   # everything
python -m tradecraft.pipeline --only ops        # the desk only
python -m tradecraft.pipeline --only himalayas,employers
python -m tradecraft.pipeline --only adjunct    # the adjunct list only
python -m unittest discover -s tests -t .
python site/build.py data _site
```

Any source that fails or lacks a key is skipped and named in `data/run.json`.

## Add things

- **An employer:** `python -m tradecraft.add https://jobs.lever.co/acme "Acme"` prints a
  line for `employers` in `config.toml` (Greenhouse, Lever, Ashby, SmartRecruiters, Workable).
- **An opportunity:** add an `[[item]]` to the right file in `curated/` with a `checked`
  date. Past deadlines drop off on their own; `opens` holds a call that isn't open yet.
- **A board seat:** add an `[[item]]` to `curated/boards.toml` with `listing = "seat"` for a
  named opening or `listing = "resource"` for a route to seats. Fill in `compensation`,
  `giving` and `eligibility` for a seat, because the page shows them beside the title.
- **Nonprofit work:** add an `[[item]]` with `kind = "help"` to `curated/nonprofits.toml`. The
  file's header explains `listing`, `help`, `need`, `commitment` and `time`.
- **A doctoral program:** add a `[[program]]` to `curated/doctoral.toml`; every URL in
  `watch` is checked daily.
- **An adjunct post:** add a `[[position]]` to `curated/adjunct.toml` with a `checked`
  date. Use `kind = "lead"` for a school worth approaching that has nothing posted. A
  posting whose `deadline` has passed is marked on the page and removed by the next sweep.

## Hosting on GitHub

`.github/workflows/refresh.yml` runs every morning: tests, fetch and score, commit
`data/`, build the page, publish to GitHub Pages. See [SETUP.md](SETUP.md) for the
one-time settings and optional keys. The page carries `noindex` and a disallow-all
`robots.txt`; no listing is passed on to other boards or search engines.

The page in `site/` is the Daily Brief design: each tab opens with three key judgments
and then lists every match in full, with a count, sorting and filters.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
