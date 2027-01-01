"""Job sources that publish a search API or open feed and permit this use.

Each source has a pure parse_* function (tested against fixtures) and a fetch_*
function that does the network work. Terms each source asks us to honor are in
ATTRIBUTION and in SOURCES.md.
"""
from __future__ import annotations

import os

from ..model import Job, body_text, infer_employment, iso, parse_salary, plain
from ..net import FetchError, get_json
from ..taxonomy import ALL_USAJOBS_SERIES

ATTRIBUTION = {
    "usajobs": "USAJOBS, U.S. Office of Personnel Management",
    "adzuna": "Jobs by Adzuna",
    "themuse": "The Muse",
    "himalayas": "Himalayas",
    "remotive": "Remotive",
    "remoteok": "Remote OK",
    "jobicy": "Jobicy",
    "jooble": "Jooble",
}


# ---------------------------------------------------------------- USAJOBS
# API key + the email used to request it. Multiple series are ';'-separated.

def parse_usajobs(payload: dict) -> list[Job]:
    out = []
    items = (payload.get("SearchResult") or {}).get("SearchResultItems") or []
    for item in items:
        d = item.get("MatchedObjectDescriptor") or {}
        locs = d.get("PositionLocation") or [{}]
        loc0 = locs[0] if locs else {}
        pay = (d.get("PositionRemuneration") or [{}])[0]
        details = ((d.get("UserArea") or {}).get("Details") or {})
        offering = " ".join(x.get("Name", "") for x in d.get("PositionOfferingType") or [])
        schedule = " ".join(x.get("Name", "") for x in d.get("PositionSchedule") or [])
        series = ((d.get("JobCategory") or [{}])[0] or {}).get("Code", "")
        body = body_text(" ".join([details.get("JobSummary", ""), d.get("QualificationSummary", ""),
                               " ".join(details.get("MajorDuties") or [])]))
        remote = details.get("RemoteIndicator") in (True, "true", "True")
        telework = details.get("TeleworkEligible") in (True, "true", "True")
        lo, hi = pay.get("MinimumRange"), pay.get("MaximumRange")
        rate = (pay.get("RateIntervalCode") or "").upper()
        employment = "permanent" if "Permanent" in offering else infer_employment(f"{offering} {schedule}", body)
        if "Term" in offering or "Temporary" in offering:
            employment = "temporary"
        out.append(Job(
            source="usajobs", source_id=str(d.get("PositionID") or item.get("MatchedObjectId")),
            title=d.get("PositionTitle", ""),
            company=" — ".join(x for x in (d.get("OrganizationName"), d.get("DepartmentName")) if x),
            url=d.get("PositionURI", ""), apply_url=(d.get("ApplyURI") or [""])[0],
            location=d.get("PositionLocationDisplay", ""),
            city=loc0.get("CityName", "").split(",")[0], state=loc0.get("CountrySubDivisionCode", ""),
            country="US",
            work_mode="remote" if remote else ("hybrid" if telework else "onsite"),
            employment=employment if "Part" not in schedule else "part_time",
            salary_min=float(lo) if lo else None, salary_max=float(hi) if hi else None,
            salary_period="hour" if rate == "PH" else "year",
            posted_at=iso(d.get("PublicationStartDate")), closes_at=iso(d.get("ApplicationCloseDate")),
            description=body, attribution=ATTRIBUTION["usajobs"], usajobs_series=series,
            security_clearance_hint=str(details.get("SecurityClearance") or ""),
        ))
    return out


def fetch_usajobs(cfg: dict) -> list[Job]:
    key, email = os.environ.get("USAJOBS_API_KEY"), os.environ.get("USAJOBS_EMAIL")
    if not (key and email):
        raise FetchError("usajobs: set USAJOBS_API_KEY and USAJOBS_EMAIL")
    headers = {"Host": "data.usajobs.gov", "User-Agent": email, "Authorization-Key": key}
    jobs: list[Job] = []
    queries = [{"JobCategoryCode": ";".join(ALL_USAJOBS_SERIES)}]
    queries += [{"Keyword": k} for k in cfg["search"].get("usajobs_keywords", [])]
    for q in queries:
        for page in range(1, 6):
            payload = get_json("https://data.usajobs.gov/api/search", {**q, "ResultsPerPage": 500,
                                "Page": page, "WhoMayApply": "public", "Fields": "full"}, headers)
            batch = parse_usajobs(payload)
            jobs += batch
            if len(batch) < 500:
                break
    return jobs


# ---------------------------------------------------------------- Adzuna
# Free key; permitted for personal job search; must credit "Jobs by Adzuna".

def parse_adzuna(payload: dict) -> list[Job]:
    out = []
    for r in payload.get("results") or []:
        loc = r.get("location") or {}
        area = loc.get("area") or []
        hint = f"{r.get('contract_type', '')} {r.get('contract_time', '')}"
        out.append(Job(
            source="adzuna", source_id=str(r.get("id")), title=plain(r.get("title")),
            company=(r.get("company") or {}).get("display_name", ""),
            url=r.get("redirect_url", ""), apply_url=r.get("redirect_url", ""),
            location=loc.get("display_name", ""),
            city=area[3] if len(area) > 3 else (area[-1] if len(area) > 2 else ""),
            state=area[1] if len(area) > 1 else "", country="US",
            employment=infer_employment(r.get("title", ""), r.get("description", ""), hint),
            salary_min=r.get("salary_min"), salary_max=r.get("salary_max"),
            salary_period="year" if r.get("salary_min") else "",
            salary_estimated=str(r.get("salary_is_predicted")) == "1",
            posted_at=iso(r.get("created")), description=body_text(r.get("description")),
            attribution=ATTRIBUTION["adzuna"],
        ))
    return out


def fetch_adzuna(cfg: dict) -> list[Job]:
    app_id, app_key = os.environ.get("ADZUNA_APP_ID"), os.environ.get("ADZUNA_APP_KEY")
    if not (app_id and app_key):
        raise FetchError("adzuna: set ADZUNA_APP_ID and ADZUNA_APP_KEY")
    jobs: list[Job] = []
    base = {"app_id": app_id, "app_key": app_key, "results_per_page": 50, "max_days_old": 30}
    for term in cfg["search"]["terms"]:
        # Page until a short page; adzuna_pages caps it to stay inside the free quota.
        for page in range(1, cfg["search"].get("adzuna_pages", 5) + 1):
            batch = parse_adzuna(get_json(f"https://api.adzuna.com/v1/api/jobs/us/search/{page}",
                                          {**base, "what": f"{term} remote"}))
            jobs += batch
            if len(batch) < base["results_per_page"]:
                break
        if cfg["home"].get("radius_km"):
            jobs += parse_adzuna(get_json("https://api.adzuna.com/v1/api/jobs/us/search/1",
                                          {**base, "what": term, "where": cfg["home"]["adzuna_where"],
                                           "distance": cfg["home"]["radius_km"]}))
    return jobs


def fetch_adzuna_boards(cfg: dict) -> list[Job]:
    """Board seats: one page per term, remote and near home."""
    app_id, app_key = os.environ.get("ADZUNA_APP_ID"), os.environ.get("ADZUNA_APP_KEY")
    if not (app_id and app_key):
        raise FetchError("adzuna: set ADZUNA_APP_ID and ADZUNA_APP_KEY")
    base = {"app_id": app_id, "app_key": app_key, "results_per_page": 50, "max_days_old": 60}
    jobs: list[Job] = []
    for term in cfg["search"]["board_terms"]:
        for place in ({"what": f"{term} remote"}, {"what": term, "where": cfg["home"]["adzuna_where"]}):
            jobs += parse_adzuna(get_json("https://api.adzuna.com/v1/api/jobs/us/search/1", {**base, **place}))
    return jobs


# ---------------------------------------------------------------- The Muse

def parse_themuse(payload: dict) -> list[Job]:
    out = []
    for r in payload.get("results") or []:
        locs = ", ".join(x.get("name", "") for x in r.get("locations") or [])
        levels = " ".join(x.get("name", "") for x in r.get("levels") or [])
        body = body_text(r.get("contents"))
        out.append(Job(
            source="themuse", source_id=str(r.get("id")), title=r.get("name", ""),
            company=(r.get("company") or {}).get("name", ""),
            url=(r.get("refs") or {}).get("landing_page", ""), location=locs,
            work_mode="remote" if "Remote" in locs else "unknown",
            employment=infer_employment(r.get("name", ""), body, r.get("type", "")),
            posted_at=iso(r.get("publication_date")), description=body,
            attribution=ATTRIBUTION["themuse"], seniority=levels,
        ))
    return out


def fetch_themuse(cfg: dict) -> list[Job]:
    jobs: list[Job] = []
    params = {"category": cfg["search"].get("themuse_categories", []),
              "location": [cfg["home"].get("themuse_location", "Indianapolis, IN"), "Flexible / Remote"]}
    if os.environ.get("THEMUSE_API_KEY"):
        params["api_key"] = os.environ["THEMUSE_API_KEY"]
    for page in range(0, 10):
        payload = get_json("https://www.themuse.com/api/public/jobs", {**params, "page": page})
        jobs += parse_themuse(payload)
        if page + 1 >= int(payload.get("page_count") or 0):
            break
    return jobs


# ---------------------------------------------------------------- Himalayas
# Remote only. Terms: show on your own site, use applicationLink for Apply,
# credit Himalayas with a link, never pass the jobs on to other boards.

def parse_himalayas(payload: dict) -> list[Job]:
    out = []
    for r in payload.get("jobs") or []:
        restr = ", ".join(r.get("locationRestrictions") or []) or "Worldwide"
        body = body_text(r.get("description") or r.get("excerpt"))
        out.append(Job(
            source="himalayas", source_id=str(r.get("guid") or r.get("applicationLink")),
            title=r.get("title", ""), company=r.get("companyName", ""),
            url=r.get("guid") or r.get("applicationLink", ""), apply_url=r.get("applicationLink", ""),
            location=f"Remote ({restr})", country="US" if "United States" in restr else "",
            work_mode="remote", employment=infer_employment(r.get("title", ""), body, r.get("employmentType", "")),
            salary_min=r.get("minSalary"), salary_max=r.get("maxSalary"),
            salary_period=("hour" if "hour" in str(r.get("salaryPeriod", "")).lower() else "year")
            if r.get("minSalary") else "",
            posted_at=iso(r.get("pubDate")), closes_at=iso(r.get("expiryDate")),
            description=body, attribution=ATTRIBUTION["himalayas"],
        ))
    return out


def fetch_himalayas(cfg: dict) -> list[Job]:
    jobs: list[Job] = []
    for term in cfg["search"]["terms"]:
        for page in range(1, cfg["search"].get("himalayas_pages", 25) + 1):
            batch = parse_himalayas(get_json("https://himalayas.app/jobs/api/search",
                                             {"q": term, "country": "US", "sort": "recent", "page": page}))
            jobs += batch
            if len(batch) < 20:
                break
    return jobs


def fetch_himalayas_help(cfg: dict) -> list[Job]:
    """Postings the employer marked as volunteer, best match first."""
    jobs: list[Job] = []
    for term in cfg["search"]["help_terms"]:
        for page in range(1, cfg["search"].get("himalayas_help_pages", 3) + 1):
            payload = get_json("https://himalayas.app/jobs/api/search",
                               {"q": term, "country": "US", "employment_type": "Volunteer", "sort": "relevant", "page": page})
            batch = parse_himalayas(payload)
            for j, r in zip(batch, payload.get("jobs") or []):
                j.employment = str(r.get("employmentType") or j.employment)
            jobs += batch
            if not batch:
                break
    return jobs


def fetch_himalayas_boards(cfg: dict) -> list[Job]:
    """Board seats, best match first, because the search reads more than the title."""
    jobs: list[Job] = []
    for term in cfg["search"]["board_terms"]:
        for page in range(1, cfg["search"].get("himalayas_board_pages", 5) + 1):
            batch = parse_himalayas(get_json("https://himalayas.app/jobs/api/search",
                                             {"q": term, "country": "US", "sort": "relevant", "page": page}))
            jobs += batch
            if not batch:
                break
    return jobs


# ---------------------------------------------------------------- Remotive
# Remote only, 24 h delayed by design. Terms: link to the Remotive URL and name
# Remotive; never gate a listing behind a signup.

def parse_remotive(payload: dict) -> list[Job]:
    out = []
    for r in payload.get("jobs") or []:
        body = body_text(r.get("description"))
        lo, hi, period = parse_salary(r.get("salary") or "")
        out.append(Job(
            source="remotive", source_id=str(r.get("id")), title=r.get("title", ""),
            company=r.get("company_name", ""), url=r.get("url", ""), apply_url=r.get("url", ""),
            location=f"Remote ({r.get('candidate_required_location') or 'Anywhere'})",
            work_mode="remote", employment=infer_employment(r.get("title", ""), body, r.get("job_type", "")),
            salary_min=lo, salary_max=hi, salary_period=period,
            posted_at=iso(r.get("publication_date")), description=body,
            attribution=ATTRIBUTION["remotive"],
        ))
    return out


def fetch_remotive(cfg: dict) -> list[Job]:
    jobs: list[Job] = []
    for term in cfg["search"]["terms"]:
        jobs += parse_remotive(get_json("https://remotive.com/api/remote-jobs", {"search": term}))
    return jobs


def fetch_remotive_boards(cfg: dict) -> list[Job]:
    jobs: list[Job] = []
    for term in cfg["search"]["board_terms"]:
        jobs += parse_remotive(get_json("https://remotive.com/api/remote-jobs", {"search": term}))
    return jobs


# ---------------------------------------------------------------- Remote OK
# One call returns the latest ~100 jobs. First element is a legal notice.

def parse_remoteok(payload: list) -> list[Job]:
    out = []
    for r in payload or []:
        if not isinstance(r, dict) or "position" not in r:
            continue
        body = body_text(r.get("description"))
        out.append(Job(
            source="remoteok", source_id=str(r.get("id")), title=r.get("position", ""),
            company=r.get("company", ""), url=r.get("url", ""), apply_url=r.get("apply_url") or r.get("url", ""),
            location=f"Remote ({r.get('location') or 'Anywhere'})", work_mode="remote",
            employment=infer_employment(r.get("position", ""), body),
            salary_min=r.get("salary_min") or None, salary_max=r.get("salary_max") or None,
            salary_period="year" if r.get("salary_min") else "",
            posted_at=iso(r.get("epoch") or r.get("date")), description=body,
            attribution=ATTRIBUTION["remoteok"],
        ))
    return out


def fetch_remoteok(cfg: dict) -> list[Job]:
    return parse_remoteok(get_json("https://remoteok.com/api"))


# ---------------------------------------------------------------- Jobicy

def parse_jobicy(payload: dict) -> list[Job]:
    out = []
    for r in payload.get("jobs") or []:
        body = body_text(r.get("jobDescription") or r.get("jobExcerpt"))
        out.append(Job(
            source="jobicy", source_id=str(r.get("id")), title=plain(r.get("jobTitle")),
            company=r.get("companyName", ""), url=r.get("url", ""), apply_url=r.get("url", ""),
            location=f"Remote ({r.get('jobGeo') or 'Anywhere'})", work_mode="remote",
            employment=infer_employment(r.get("jobTitle", ""), body, " ".join(r.get("jobType") or [])),
            salary_min=r.get("salaryMin") or r.get("annualSalaryMin"),
            salary_max=r.get("salaryMax") or r.get("annualSalaryMax"),
            salary_period=("hour" if "hour" in str(r.get("salaryPeriod", "")).lower() else "year")
            if (r.get("salaryMin") or r.get("annualSalaryMin")) else "",
            posted_at=iso(r.get("pubDate")), description=body, attribution=ATTRIBUTION["jobicy"],
        ))
    return out


def fetch_jobicy(cfg: dict) -> list[Job]:
    jobs: list[Job] = []
    # One OR-query over all tags; the feed covers the last 7 days.
    params = {"count": 100, "geo": "usa", "tag": cfg["search"]["jobicy_tag"]}
    for _ in range(50):                               # until the feed says there is no more
        payload = get_json("https://jobicy.com/api/jobs", params)
        jobs += parse_jobicy(payload)
        if not payload.get("hasMore") or not payload.get("nextCursor"):
            break
        params["cursor"] = payload["nextCursor"]
    return jobs


# ---------------------------------------------------------------- Jooble (optional)
# Free key on request; quota per key is small, so it is off unless a key is set.

def parse_jooble(payload: dict) -> list[Job]:
    out = []
    for r in payload.get("jobs") or []:
        lo, hi, period = parse_salary(r.get("salary") or "")
        body = body_text(r.get("snippet"))
        out.append(Job(
            source="jooble", source_id=str(r.get("id")), title=plain(r.get("title")),
            company=r.get("company", ""), url=r.get("link", ""), apply_url=r.get("link", ""),
            location=r.get("location", ""), employment=infer_employment(r.get("title", ""), body, r.get("type", "")),
            salary_min=lo, salary_max=hi, salary_period=period, posted_at=iso(r.get("updated")),
            description=body, attribution=ATTRIBUTION["jooble"],
        ))
    return out


def fetch_jooble(cfg: dict) -> list[Job]:
    key = os.environ.get("JOOBLE_API_KEY")
    if not key:
        raise FetchError("jooble: no JOOBLE_API_KEY (optional source)")
    jobs: list[Job] = []
    for term in cfg["search"]["terms"][: cfg["search"].get("jooble_max_terms", 6)]:
        jobs += parse_jooble(get_json(f"https://jooble.org/api/{key}",
                                      body={"keywords": term, "location": cfg["home"]["adzuna_where"]}))
    return jobs


def fetch_jooble_boards(cfg: dict) -> list[Job]:
    """Board seats near home; Jooble carries local nonprofit seats that the remote feeds do not."""
    key = os.environ.get("JOOBLE_API_KEY")
    if not key:
        raise FetchError("jooble: no JOOBLE_API_KEY (optional source)")
    jobs: list[Job] = []
    for term in cfg["search"]["board_terms"][: cfg["search"].get("jooble_max_terms", 6)]:
        jobs += parse_jooble(get_json(f"https://jooble.org/api/{key}",
                                      body={"keywords": term, "location": cfg["home"]["adzuna_where"]}))
    return jobs


def fetch_jooble_help(cfg: dict) -> list[Job]:
    """Volunteer technology work near home."""
    key = os.environ.get("JOOBLE_API_KEY")
    if not key:
        raise FetchError("jooble: no JOOBLE_API_KEY (optional source)")
    jobs: list[Job] = []
    for term in cfg["search"]["help_terms"][: cfg["search"].get("jooble_max_terms", 6)]:
        jobs += parse_jooble(get_json(f"https://jooble.org/api/{key}",
                                      body={"keywords": f"{term} volunteer", "location": cfg["home"]["adzuna_where"]}))
    return jobs
