# Setup

## Once, in the repository settings

1. **Settings → Pages → Build and deployment → Source: GitHub Actions.**
2. **Settings → Secrets and variables → Actions → New repository secret**, for each you want:

| Secret | Needed for | How to get it |
|---|---|---|
| `TRADECRAFT_CONTACT` | Recommended: a contact address in the User-Agent, which several APIs ask for | Any email you read |
| `USAJOBS_EMAIL`, `USAJOBS_API_KEY` | Federal jobs | developer.usajobs.gov → API Request. Reuse FieldWork's key if you have it |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | Broad private-sector job coverage | developer.adzuna.com (free). Reuse FieldWork's if you have them |
| `JOOBLE_API_KEY` | Optional extra aggregator | jooble.org/api/about |
| `BSKY_HANDLE`, `BSKY_APP_PASSWORD` | Bluesky `#journorequest` posts | In Bluesky: Settings → Privacy and security → App passwords → Add. Use the app password, never your login password |

`GITHUB_TOKEN` is provided by Actions automatically.

3. **Actions → refresh → Run workflow** for the first run. After that it runs every day
   at 05:17 Eastern.

The site is at `https://0xgrimnir.github.io/tradecraft/`.

## The daily doctoral sweep

A scheduled task runs the doctoral research sweep each day and commits its findings to
`data/doctoral_brief.json`, which the next refresh publishes.

## The daily adjunct sweep

A second scheduled task runs at 04:07 Eastern. It searches for adjunct and part-time
lecturer posts in cybersecurity and AI security, rechecks the postings already on the
list, updates `curated/adjunct.toml` and commits the day's findings to
`data/adjunct_brief.json`. The refresh at 05:17 publishes both on the Adjunct tab.
