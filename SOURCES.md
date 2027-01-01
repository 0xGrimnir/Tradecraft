# Sources

Checked December 2026. Terms change; re-read a source's terms before widening its use.
Tradecraft is a private, personal tool: it shows listings to its own user, links back to
every source, and never resubmits anything to other boards or search engines.

## Jobs

| Source | Access | Terms we honor |
|---|---|---|
| USAJOBS | API key + issuing email | Keep the key private. Series 2210, 0080, 0132 and 1550 plus keyword searches; the `SecurityClearance` field feeds the clearance flag |
| Adzuna | Free app id + key | Personal job search; credit "Jobs by Adzuna" with a link |
| Himalayas | Open | Show on your own site; use `applicationLink` for Apply; visible credit; never pass listings on; drop expired jobs |
| Remotive | Open | Link to Remotive and name it; never gate behind a signup |
| Remote OK | Open | Name Remote OK and link to its job page |
| Jobicy | Open | Credit Jobicy and link back |
| Jooble | Free key, small quota | Optional; off without a key |
| Employer boards (Greenhouse, Lever, Ashby, SmartRecruiters, Workable) | Public read-only postings endpoints | Read only; never touch apply endpoints |

Not used: Indeed (partner-only API), LinkedIn, Glassdoor, ZipRecruiter, Monster (no public
API; terms prohibit scraping).

## The opportunity desk

| Feed | Access | What it adds |
|---|---|---|
| [sec-deadlines](https://github.com/sec-deadlines/sec-deadlines.github.io) | Open data file on GitHub | Academic security conference paper deadlines; TOP4 venues rank as flagship |
| [huggingface/ai-deadlines](https://github.com/huggingface/ai-deadlines) | Open data files on GitHub | AI venue deadlines (AIES, FAccT, NeurIPS, AAAI and others, plus anything on safety, security, privacy or governance) |
| [confs.tech](https://github.com/tech-conferences/conference-data) | Open data files on GitHub | Industry security and data conferences with open calls for speakers |
| [developers.events](https://developers.events/) | Public JSON (`all-cfps.json`) | Open calls for papers, filtered to security and AI |
| [CTFtime](https://ctftime.org/api/) | Public API | Online, open CTFs in the next 60 days above a weight threshold. The API is for analysis and apps, not CTFtime clones; we show a short filtered list linked to CTFtime |
| [Grants.gov](https://grants.gov/api/api-guide) `search2` | Public POST | Federal opportunities open to individuals (eligibility 21), by keyword |
| [Federal Register](https://www.federalregister.gov/developers/documentation/api/v1) | Public API, no key | Documents with open comment periods on AI, cybersecurity, cryptography and privacy |
| [GitHub Advisory Database](https://docs.github.com/en/rest/security-advisories/global-advisories) | GitHub REST API | Reviewed advisories in AI-stack packages from the last 45 days, as research leads (data CC BY 4.0) |
| GitHub issues | GitHub REST API | `help wanted` and `good first issue` issues in AI-security and DFIR tools |
| Mastodon | Public hashtag timelines | `#journorequest`, `#journorequests`, `#sourcerequest`, `#prrequest` on journa.host, mastodon.social, infosec.exchange and newsie.social, filtered to security, AI and tech |
| Bluesky | `app.bsky.feed.searchPosts`, signed in with an app password | The same hashtags; skipped without `BSKY_HANDLE` and `BSKY_APP_PASSWORD` |
| Job feeds | As above | Remote adjunct and instructor postings in security and AI, routed to the desk as side work. Board seats on any subject, remote or in the Indianapolis area, routed to Boards; Himalayas, Remotive, Adzuna and Jooble are also searched by board titles (`search.board_terms`) |
| `curated/*.toml` | Hand-checked | Calls without feeds, journals, funding, bounties, named-credit programs, source networks, bylines, boards in four kinds, teaching, paid expert work and credentials. Each entry carries its `checked` date |

Journalist-request newsletters (HARO, Qwoted, MentionMatch, SourceBottle, Featured) are
listed as source networks to join; their queries arrive by email and are not republished.

## Doctoral watch

`curated/doctoral.toml` lists the programs; each `watch` URL is fetched once a day and
compared with the previous day's text. The daily research sweep is written by a
scheduled task to `data/doctoral_brief.json`.

## Adjunct watch

`curated/adjunct.toml` lists the adjunct and part-time lecturer posts that pass the
filters. Most university job pages refuse automated readers, so the pipeline fetches
none of them. A scheduled task searches each day, rechecks every row against the
posting itself where the page can be read, and writes what changed to
`data/adjunct_brief.json`. Each row carries the date it was last checked and what was
seen.

## Board sweep

`curated/boards.toml` lists open seats and the standing routes to them. A scheduled task
searches each day, rechecks the entries against the organizations' own pages where they
can be read, and writes what changed to `data/boards_brief.json`, including on days when
nothing changed, so the page can tell when the sweep has stopped. Seats that require a
statement of faith or a payment to sit are left out.

## Nonprofit help

`curated/nonprofits.toml` lists volunteer roles and programs that were read on the
organization's own page or its listing. The same daily task that sweeps boards keeps it
current and reports under `nonprofits` in `data/boards_brief.json`. Himalayas is also asked
for postings that employers marked as volunteer (`search.help_terms`), and Jooble for
volunteer work near Indianapolis when a key is set. A feed posting is kept only when it is
unpaid, names a nonprofit and asks for security, AI or technology help. Internships and
religious organizations are left out.
