"""Employer career boards hosted on applicant tracking systems that publish a
public, read-only postings endpoint for exactly this kind of use.

Add employers to config.toml as {ats = "...", slug = "...", name = "..."}.
detect() turns a careers-page URL into that pair.
"""
from __future__ import annotations

import re

from ..model import Job, body_text, infer_employment, iso, plain
from ..net import get_json

_PATTERNS = (
    ("greenhouse", re.compile(r"(?:job-)?boards(?:-api)?\.greenhouse\.io/(?:v1/boards/)?([\w-]+)")),
    ("lever", re.compile(r"jobs\.(?:eu\.)?lever\.co/([\w-]+)")),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([\w.-]+)")),
    ("smartrecruiters", re.compile(r"(?:careers|jobs)\.smartrecruiters\.com/([\w-]+)")),
    ("workable", re.compile(r"apply\.workable\.com/([\w-]+)")),
)


def detect(url: str) -> tuple[str, str] | None:
    """'https://jobs.lever.co/acme/123' -> ('lever', 'acme')."""
    for ats, rx in _PATTERNS:
        m = rx.search(url or "")
        if m:
            return ats, m.group(1)
    return None


def parse_greenhouse(payload: dict, name: str, slug: str) -> list[Job]:
    out = []
    for r in payload.get("jobs") or []:
        body = body_text(r.get("content"))
        loc = (r.get("location") or {}).get("name", "")
        out.append(Job(
            source="greenhouse", source_id=f"{slug}:{r.get('id')}", title=r.get("title", ""),
            company=name, url=r.get("absolute_url", ""), apply_url=r.get("absolute_url", ""),
            location=loc, employment=infer_employment(r.get("title", ""), body),
            posted_at=iso(r.get("first_published") or r.get("updated_at")),
            description=body, attribution=f"{name} careers",
        ))
    return out


def parse_lever(payload: list, name: str, slug: str) -> list[Job]:
    out = []
    for r in payload or []:
        cats = r.get("categories") or {}
        sal = r.get("salaryRange") or {}
        interval = (sal.get("interval") or "").lower()
        body = r.get("descriptionPlain") or body_text(r.get("description"))
        out.append(Job(
            source="lever", source_id=f"{slug}:{r.get('id')}", title=r.get("text", ""),
            company=name, url=r.get("hostedUrl", ""), apply_url=r.get("applyUrl") or r.get("hostedUrl", ""),
            location=cats.get("location", ""),
            work_mode={"remote": "remote", "hybrid": "hybrid", "on-site": "onsite"}.get(
                (r.get("workplaceType") or "").lower(), "unknown"),
            employment=infer_employment(r.get("text", ""), body, cats.get("commitment", "")),
            salary_min=sal.get("min"), salary_max=sal.get("max"),
            salary_period="hour" if "hour" in interval else ("year" if sal.get("min") else ""),
            posted_at=iso(r.get("createdAt")), description=body_text(body) if '<' in body else body[:10000], attribution=f"{name} careers",
        ))
    return out


def parse_ashby(payload: dict, name: str, slug: str) -> list[Job]:
    out = []
    for r in payload.get("jobs") or []:
        if r.get("isListed") is False:
            continue
        body = r.get("descriptionPlain") or body_text(r.get("descriptionHtml"))
        wt = (r.get("workplaceType") or "").lower()
        out.append(Job(
            source="ashby", source_id=f"{slug}:{r.get('id')}", title=r.get("title", ""),
            company=name, url=r.get("jobUrl", ""), apply_url=r.get("applyUrl") or r.get("jobUrl", ""),
            location=r.get("location", ""),
            # workplaceType is the employer's own answer; isRemote alone is set on many
            # office roles that merely allow remote work, so it only decides when wt is blank.
            work_mode={"remote": "remote", "hybrid": "hybrid", "onsite": "onsite"}.get(
                wt, "remote" if r.get("isRemote") else "unknown"),
            employment=infer_employment(r.get("title", ""), body, r.get("employmentType", "")),
            posted_at=iso(r.get("publishedAt")), description=body_text(body) if '<' in body else body[:10000], attribution=f"{name} careers",
        ))
    return out


def parse_smartrecruiters(payload: dict, name: str, slug: str) -> list[Job]:
    out = []
    for r in payload.get("content") or []:
        loc = r.get("location") or {}
        out.append(Job(
            source="smartrecruiters", source_id=f"{slug}:{r.get('id')}", title=r.get("name", ""),
            company=name, url=f"https://jobs.smartrecruiters.com/{slug}/{r.get('id')}",
            location=", ".join(x for x in (loc.get("city"), loc.get("region")) if x),
            city=loc.get("city", ""), state=loc.get("region", ""), country=(loc.get("country") or "").upper(),
            work_mode="remote" if loc.get("remote") else ("hybrid" if loc.get("hybrid") else "unknown"),
            employment=infer_employment(r.get("name", ""), "", (r.get("typeOfEmployment") or {}).get("label", "")),
            posted_at=iso(r.get("releasedDate")), attribution=f"{name} careers",
        ))
    return out


def parse_workable(payload: dict, name: str, slug: str) -> list[Job]:
    out = []
    for r in payload.get("jobs") or []:
        body = body_text(r.get("description"))
        out.append(Job(
            source="workable", source_id=f"{slug}:{r.get('shortcode')}", title=r.get("title", ""),
            company=name, url=r.get("url", ""), apply_url=r.get("application_url") or r.get("url", ""),
            location=", ".join(x for x in (r.get("city"), r.get("state")) if x),
            city=r.get("city", ""), state=r.get("state", ""), country=r.get("country", ""),
            work_mode="remote" if r.get("telecommuting") else "unknown",
            employment=infer_employment(r.get("title", ""), body, r.get("employment_type", "")),
            posted_at=iso(r.get("published_on") or r.get("created_at")), description=body,
            attribution=f"{name} careers",
        ))
    return out


ENDPOINTS = {
    "greenhouse": ("https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", {"content": "true"}, parse_greenhouse),
    "lever": ("https://api.lever.co/v0/postings/{slug}", {"mode": "json"}, parse_lever),
    "ashby": ("https://api.ashbyhq.com/posting-api/job-board/{slug}", {"includeCompensation": "true"}, parse_ashby),
    "smartrecruiters": ("https://api.smartrecruiters.com/v1/companies/{slug}/postings", {"limit": 100}, parse_smartrecruiters),
    "workable": ("https://apply.workable.com/api/v1/widget/accounts/{slug}", {}, parse_workable),
}


def fetch_employer(entry: dict) -> list[Job]:
    url, params, parse = ENDPOINTS[entry["ats"]]
    name = entry.get("name") or entry["slug"]
    if entry["ats"] == "greenhouse":
        # Use the name the board reports, so a mistaken slug can't mislabel jobs.
        meta = get_json(f"https://boards-api.greenhouse.io/v1/boards/{entry['slug']}")
        name = meta.get("name") or name
    payload = get_json(url.format(slug=entry["slug"]), params)
    return parse(payload, name, entry["slug"])
