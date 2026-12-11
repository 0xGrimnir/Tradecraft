"""Fetch → normalize → classify → de-duplicate → score → write, then the
opportunity desk (research, press, boards, side work) and the doctoral watch.

    python -m tradecraft.pipeline                    # everything, writes data/
    python -m tradecraft.pipeline --only himalayas,employers
    python -m tradecraft.pipeline --only ops         # opportunity desk only
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import tomllib
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import doctoral
from .model import (SENIOR_PLUS, Job, annualize, infer_clearance, infer_seniority, infer_work_mode, norm_key,
                    parse_salary, stable_id)
from .net import FetchError
from .ops import collect as ops_collect
from .ops.feeds import SEC_AI
from .sources import apis, ats
from .taxonomy import (AI_GIG_FIRMS, COUNTRY_IN_TITLE, INDY_METRO, LANE_BY_ID, PROFILE_TERMS, STAFFING_FIRMS,
                       STAFFING_PHRASES, classify, codebook, is_ai_x_security)

ROOT = Path(__file__).resolve().parent.parent
SOURCES = {
    "usajobs": apis.fetch_usajobs, "adzuna": apis.fetch_adzuna, "themuse": apis.fetch_themuse,
    "himalayas": apis.fetch_himalayas, "remotive": apis.fetch_remotive, "remoteok": apis.fetch_remoteok,
    "jobicy": apis.fetch_jobicy, "jooble": apis.fetch_jooble,
}
PRIORITY = {"greenhouse": 0, "lever": 0, "ashby": 0, "smartrecruiters": 0, "workable": 0,
            "usajobs": 1, "himalayas": 3, "remotive": 4, "jobicy": 5, "remoteok": 6, "adzuna": 7, "jooble": 8}
LEVEL_PTS = {"executive": 12, "director": 12, "principal": 12, "staff": 10, "lead": 10, "manager": 9,
             "senior": 8, "unknown": 3}
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]")
_CITY_ST = re.compile(r"([A-Za-z .'-]+),\s*([A-Z]{2})\b")
_NOT_US = re.compile(r"\b(EMEA|Europe|EU only|UK only|United Kingdom|London|Canada|Toronto|LATAM|APAC|India|Philippines|"
                     r"Germany|Poland|Brazil|Mexico|Australia|Singapore|Israel|France|Paris|Spain|Ireland|Dublin|"
                     r"Netherlands|Amsterdam|Japan|Tokyo|Korea|Seoul|Sweden|Switzerland|Zurich|Portugal|Italy|Romania)\b", re.I)


def now() -> datetime:
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ enrich

def enrich(job: Job, cfg: dict) -> Job | None:
    prof = cfg.get("profile", {})
    if job.closes_at and job.closes_at < now().isoformat():
        return None
    job.title = _EMOJI.sub("", job.title).strip(" -|·")
    if AI_GIG_FIRMS.search(job.company) or COUNTRY_IN_TITLE.search(job.title):
        return None
    job.lanes = classify(job.title, job.description, job.usajobs_series or None)
    if not job.lanes:
        return None
    job.seniority = infer_seniority(job.title, job.seniority if job.seniority != "unknown" else "")
    if job.seniority not in SENIOR_PLUS and job.seniority != "unknown":
        return None                                  # senior and above only
    if not (job.city and job.state):
        m = _CITY_ST.search(job.location or "")
        if m:
            job.city, job.state = job.city or m.group(1).strip(), job.state or m.group(2)
    if job.work_mode == "unknown":
        job.work_mode = infer_work_mode(job.title, job.location, job.description)
    st = (job.state or "").upper()
    job.near_home = st in ("IN", "INDIANA") and (job.city or "").lower().strip() in INDY_METRO
    if prof.get("remote_only", True) and job.work_mode != "remote":
        if not (prof.get("keep_near_home") and job.near_home):
            return None
    us_ok = job.country in ("", "US", "USA", "United States") or "United States" in job.location
    if not us_ok:
        return None
    if _NOT_US.search(job.location) and not re.search(r"\b(US|USA|United States|North America|Americas|Worldwide|Anywhere)\b", job.location):
        return None
    if job.salary_min is None and job.description:
        lo, hi, period = parse_salary(job.description)
        if lo:
            job.salary_min, job.salary_max, job.salary_period = lo, hi, period
    blob = f"{job.company} {job.description[:1500]}"
    job.staffing_agency = bool(STAFFING_FIRMS.search(job.company) or STAFFING_PHRASES.search(blob))
    job.clearance = infer_clearance(job.title, job.description, job.security_clearance_hint)
    job.ai_x_security = is_ai_x_security(job.title, job.lanes)
    job.id = stable_id(job.source, job.source_id)
    return job


# ------------------------------------------------------------------ de-dup

def dedup_key(job: Job) -> str:
    place = "remote" if job.work_mode == "remote" else (job.city or job.location)
    return norm_key(job.company, job.title, place)


def deduplicate(jobs: list[Job]) -> list[Job]:
    best: dict[str, Job] = {}
    for job in sorted(jobs, key=lambda j: PRIORITY.get(j.source, 9)):
        k = dedup_key(job)
        if k not in best:
            best[k] = job
            continue
        keep = best[k]
        if job.source not in keep.also_on and job.source != keep.source:
            keep.also_on.append(job.source)
        if keep.salary_min is None and job.salary_min is not None:
            keep.salary_min, keep.salary_max, keep.salary_period = job.salary_min, job.salary_max, job.salary_period
            keep.salary_estimated = job.salary_estimated
        for lane, s in job.lanes.items():
            keep.lanes[lane] = max(s, keep.lanes.get(lane, 0))
        keep.clearance = keep.clearance or job.clearance
    return list(best.values())


# ------------------------------------------------------------------ history + flags

def apply_history(jobs: list[Job], seen: dict, today: datetime) -> dict:
    stamp = today.isoformat(timespec="seconds")
    for job in jobs:
        k = dedup_key(job)
        rec = seen.setdefault(k, {"first_seen": stamp, "ids": []})
        if job.id not in rec["ids"]:
            if rec["ids"]:
                job.flags.append("reposted")
            rec["ids"] = (rec["ids"] + [job.id])[-10:]
        rec["last_seen"] = stamp
        job.first_seen, job.last_seen = rec["first_seen"], stamp
        posted = datetime.fromisoformat(job.posted_at) if job.posted_at else None
        first = datetime.fromisoformat(rec["first_seen"])
        age = today - min(d for d in (posted, first) if d)
        if age > timedelta(days=45):
            job.flags.append("stale")
        if "reposted" in job.flags and age < timedelta(days=30):
            job.flags.remove("reposted")
        if job.first_seen == stamp:
            job.flags.append("new-today")
        if job.salary_min is None:
            job.flags.append("no-salary")
        elif job.salary_estimated:
            job.flags.append("salary-estimated")
        if job.closes_at and datetime.fromisoformat(job.closes_at) - today < timedelta(days=5):
            job.flags.append("closing-soon")
        if job.clearance == "required":
            job.flags.append("clearance-required")
        elif job.clearance == "preferred":
            job.flags.append("clearance-preferred")
        if job.seniority == "unknown":
            job.flags.append("level-unstated")
    cutoff = (today - timedelta(days=180)).isoformat()
    return {k: v for k, v in seen.items() if v.get("last_seen", v["first_seen"]) >= cutoff}


# ------------------------------------------------------------------ fit

def score(job: Job, cfg: dict) -> None:
    prefs = cfg.get("profile", {})
    reasons: list[str] = []
    top = max(job.lanes, key=lambda l: LANE_BY_ID[l].weight * job.lanes[l])
    lane_pts = LANE_BY_ID[top].weight * job.lanes[top] * 35
    reasons.append(LANE_BY_ID[top].label)
    mix = 12 if job.ai_x_security else 0
    if mix:
        reasons.append("AI × security")
    terms = {m.group(0).lower() for m in PROFILE_TERMS.finditer(f"{job.title} {job.description}")}
    term_pts = min(len(terms) * 3, 15)
    if terms:
        reasons.append("mentions " + ", ".join(sorted(terms)[:4]))
    level = LEVEL_PTS.get(job.seniority, 3)
    if job.seniority in SENIOR_PLUS:
        reasons.append(f"{job.seniority} level")
    remote = 8 if job.work_mode == "remote" else 0
    perm = {"permanent": 8, "unknown": 4}.get(job.employment, 1)
    pay = 0
    floor = prefs.get("salary_floor")
    top_pay = annualize(job.salary_max if job.salary_max else job.salary_min, job.salary_period)
    if job.salary_min is not None and not job.salary_estimated:
        pay += 5
        if floor and top_pay is not None and top_pay >= floor:
            pay += 5
            reasons.append(f"pays to ${round(top_pay / 1000)}k")
    if floor and top_pay is not None and top_pay < floor:
        pay -= 15
        job.flags.append("below-floor")
    penalty = (5 if job.staffing_agency else 0) + (6 if job.clearance == "required" else 0) \
        + (5 if "stale" in job.flags else 0) + (3 if "reposted" in job.flags else 0)
    job.fit = max(0, min(100, round(lane_pts + mix + term_pts + level + remote + perm + pay - penalty)))
    job.fit_reasons = reasons[:5]


# ------------------------------------------------------------------ market

def market(jobs: list[Job]) -> dict:
    by_lane: dict[str, dict] = {}
    for lane in LANE_BY_ID.values():
        js = [j for j in jobs if lane.id in j.lanes]
        pay = [annualize(j.salary_max if j.salary_max else j.salary_min, j.salary_period)
               for j in js if j.salary_min is not None and not j.salary_estimated]
        by_lane[lane.id] = {
            "label": lane.label, "family": lane.family, "count": len(js),
            "ai_x_security": sum(j.ai_x_security for j in js),
            "clearance_required": sum(j.clearance == "required" for j in js),
            "levels": dict(Counter(j.seniority for j in js)),
            "salary_disclosed": len(pay),
            "salary_median": round(statistics.median(pay)) if pay else None,
            "top_employers": Counter(j.company for j in js if not j.staffing_agency).most_common(6),
        }
    return {"generated_at": now().isoformat(timespec="seconds"), "total": len(jobs),
            "ai_x_security": sum(j.ai_x_security for j in jobs), "lanes": by_lane,
            "sources": dict(Counter(j.source for j in jobs)), "codebook": codebook(),
            "attribution": apis.ATTRIBUTION}


# ------------------------------------------------------------------ side work found in job feeds

SIDE_TITLE = re.compile(r"\b(adjunct|instructor|lecturer|faculty|course (author|developer)|curriculum|"
                        r"advisory board|board member|board of directors)\b", re.I)


def side_row(j: Job) -> dict:
    pay = ""
    if j.salary_min:
        pay = f"${j.salary_min:,.0f}" + (f"–${j.salary_max:,.0f}" if j.salary_max and j.salary_max != j.salary_min else "") \
              + (" an hour" if j.salary_period == "hour" else " a year" if j.salary_period == "year" else "")
    return {"title": _EMOJI.sub("", j.title).strip(), "company": j.company, "gig": bool(AI_GIG_FIRMS.search(j.company)), "url": j.url, "source": j.source, "location": j.location,
            "work_mode": "remote", "closes_at": j.closes_at, "posted_at": j.posted_at, "pay": pay,
            "description": j.description[:800], "attribution": j.attribution}


# ------------------------------------------------------------------ run

def run_jobs(cfg: dict, out: Path, only: set[str] | None, today: datetime) -> dict:
    raw: list[Job] = []
    status: dict[str, str] = {}
    for name in [s for s in cfg["sources"]["enabled"] if not only or s in only]:
        try:
            batch = SOURCES[name](cfg)
            raw += batch
            status[name] = f"ok {len(batch)}"
        except FetchError as e:
            status[name] = f"skipped: {e}"
        except Exception as e:                       # one bad source never sinks the run
            status[name] = f"error: {type(e).__name__}: {e}"
    if not only or "employers" in only:
        for entry in cfg.get("employers", []):
            label = f"{entry['ats']}:{entry['slug']}"
            try:
                batch = ats.fetch_employer(entry)
                raw += batch
                status[label] = f"ok {len(batch)}"
            except Exception as e:
                status[label] = f"error: {e}"
    side = [side_row(j) for j in raw if (AI_GIG_FIRMS.search(j.company) or SIDE_TITLE.search(j.title))
            and SEC_AI.search(j.title) and infer_work_mode(j.title, j.location, j.description, j.work_mode) == "remote"]
    (out / "_side.json").write_text(json.dumps(side))
    kept = [j for j in (enrich(j, cfg) for j in raw) if j]
    jobs = deduplicate(kept)
    seen_path = out / "seen.json"
    seen = json.loads(seen_path.read_text()) if seen_path.exists() else {}
    seen = apply_history(jobs, seen, today)
    for j in jobs:
        score(j, cfg)
    jobs.sort(key=lambda j: j.posted_at or "", reverse=True)
    jobs.sort(key=lambda j: -j.fit)
    (out / "jobs.json").write_text(json.dumps([j.to_dict() for j in jobs], indent=1))
    mk = market(jobs)
    mk["settings"] = {"salary_floor": cfg.get("profile", {}).get("salary_floor")}
    (out / "market.json").write_text(json.dumps(mk, indent=1))
    seen_path.write_text(json.dumps(seen))
    return {"fetched": len(raw), "in_scope": len(kept), "unique": len(jobs), "sources": status,
            "_summary": {"jobs": len(jobs), "ai_x_security": mk["ai_x_security"],
                         "lanes": {k: v["count"] for k, v in mk["lanes"].items()}}}


def append_history(out: Path, summary: dict) -> None:
    hist = out / "history.jsonl"
    lines = [l for l in (hist.read_text().splitlines() if hist.exists() else [])
             if not l.startswith(f'{{"date": "{summary["date"]}"')]
    hist.write_text("\n".join(lines + [json.dumps(summary)]) + "\n")


def run(cfg: dict, out: Path, only: set[str] | None = None) -> dict:
    today = now()
    out.mkdir(parents=True, exist_ok=True)
    info: dict = {"ran_at": today.isoformat(timespec="seconds")}
    summary: dict = {"date": today.date().isoformat()}
    prev = json.loads((out / "run.json").read_text()) if (out / "run.json").exists() else {}
    job_sources = set(SOURCES) | {"employers"}
    if not only or only & job_sources:
        j = run_jobs(cfg, out, only, today)
        summary.update(j.pop("_summary"))
        info["jobs"] = j
    elif "jobs" in prev:
        info["jobs"] = prev["jobs"]
    if not only or "ops" in only:
        o = ops_collect.run(cfg, ROOT, out, today)
        summary.update(o.pop("_summary"))
        info["ops"] = o
    elif "ops" in prev:
        info["ops"] = prev["ops"]
    if not only or "doctoral" in only:
        info["doctoral"] = doctoral.run(cfg, ROOT, out, today)
    elif "doctoral" in prev:
        info["doctoral"] = prev["doctoral"]
    append_history(out, summary)
    (out / "run.json").write_text(json.dumps(info, indent=1))
    return info


def load_config(path: Path) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tradecraft")
    ap.add_argument("--config", default=str(ROOT / "config.toml"))
    ap.add_argument("--out", default=str(ROOT / "data"))
    ap.add_argument("--only", help="comma-separated: job source names, 'employers', 'ops', 'doctoral'")
    a = ap.parse_args(argv)
    info = run(load_config(Path(a.config)), Path(a.out), set(a.only.split(",")) if a.only else None)
    json.dump(info, sys.stdout, indent=1)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
