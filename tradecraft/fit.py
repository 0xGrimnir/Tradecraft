"""Fit: how well a job matches your actual record, and where it falls short.

Scoring reads `profile.toml`, which holds only professional history fit for a
public repository. For each job it works out:

- strengths: the parts of your record the posting asks for, each with the line
  from your record that backs it up;
- gaps: credentials, tools or years the posting asks for that your record
  doesn't show (a credential you are sitting is shown as "sitting", not as a gap);
- level: whether the title is one of your next steps, a lateral move, or a stretch;
- fit: 0 to 100, built from the lane, the evidence, the level, place, appointment
  type and pay, less penalties for hard gaps.

Nothing here drops a job. Gaps lower the score and are shown, so you can judge.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .model import Job, annualize
from .taxonomy import LANE_BY_ID

PREFERRED = re.compile(r"prefer|a plus|nice to have|bonus|desir|ideal(ly)?|helpful|not required", re.I)
_YEARS = re.compile(
    r"(?:minimum (?:of )?|at least )?(\d{1,2})\s*(?:\+|or more)?\s*(?:-|to)?\s*(?:\d{1,2}\s*)?\+?\s*years?'?\s*(?:of\s+)?"
    r"((?:[\w/&,-]+\s+){0,8}?)experience", re.I)


@dataclass
class Profile:
    current_level: str = ""
    step_up_levels: list = field(default_factory=list)
    stretch_levels: list = field(default_factory=list)
    lateral_levels: list = field(default_factory=list)
    focus_lanes: list = field(default_factory=list)
    field_years: float = 0.0
    field_label: str = "your field"
    field_rx: re.Pattern | None = None
    degree_note: str = ""
    evidence: list = field(default_factory=list)      # dicts with compiled "rx"
    credentials: list = field(default_factory=list)
    tool_gaps: list = field(default_factory=list)
    reviewed: bool = True


def load_profile(path: Path) -> Profile:
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)
    p = raw.get("profile", {})
    comp = lambda rows: [{**r, "rx": re.compile(r["pattern"], re.I)} for r in rows]
    return Profile(current_level=p.get("current_level", ""),
                   step_up_levels=p.get("step_up_levels", []), stretch_levels=p.get("stretch_levels", []),
                   lateral_levels=p.get("lateral_levels", []), focus_lanes=p.get("focus_lanes", []),
                   field_years=float(p.get("field_years", 0)), field_label=p.get("field_label", "your field"),
                   field_rx=re.compile(p["field_pattern"], re.I) if p.get("field_pattern") else None,
                   degree_note=p.get("degree_note", ""), reviewed=bool(p.get("reviewed", True)),
                   evidence=comp(raw.get("evidence", [])), credentials=comp(raw.get("credential", [])),
                   tool_gaps=comp(raw.get("tool_gap", [])))


def _context(text: str, m: re.Match, width: int = 90) -> str:
    return text[max(0, m.start() - width): m.end() + width]


def years_checks(text: str, profile: Profile, limit: int = 2) -> list[dict]:
    """Years-of-experience asks, matched to the strand of your record they're about."""
    out = []
    for m in _YEARS.finditer(text[:8000]):
        asks = int(m.group(1))
        if not 1 <= asks <= 20:
            continue
        window = (m.group(2) or "") + " " + text[m.end(): m.end() + 60]
        area, has = None, None
        for ev in sorted(profile.evidence, key=lambda e: -e["weight"]):
            if ev["rx"].search(window):
                area, has = ev["label"].lower(), float(ev["years"])
                break
        if area is None:
            if not (profile.field_rx and profile.field_rx.search(window)):
                continue
            area, has = profile.field_label, profile.field_years
        preferred = bool(PREFERRED.search(_context(text, m, 60)))
        out.append({"asks": asks, "area": area, "has": round(has, 1), "ok": has + 0.5 >= asks,
                    "preferred": preferred})
        if len(out) >= limit:
            break
    return out


def assess(job: Job, profile: Profile) -> dict:
    title, body = job.title or "", (job.description or "")[:10000]
    text = f"{title}\n{body}"
    strengths, core_title, core_body = [], 0, 0
    for ev in profile.evidence:
        in_title = bool(ev["rx"].search(title))
        if in_title or ev["rx"].search(body):
            # A strand named in the title is what the job is; one in the body is part of it.
            pts = ev["weight"] * (1.5 if in_title else 0.5)
            strengths.append((pts, {"id": ev["id"], "label": ev["label"], "record": ev["record"]}))
            if ev.get("core"):
                core_title += in_title
                core_body += not in_title
    strengths.sort(key=lambda s: -s[0])
    ev_pts = sum(p for p, _ in strengths[:5])

    gaps, held, gap_pts, cred_pts = [], [], 0, 0
    for c in profile.credentials:
        m = c["rx"].search(text)
        if not m:
            continue
        preferred = bool(PREFERRED.search(_context(text, m)))
        note = c.get("note", "")
        if c["status"] == "held":
            held.append(f"{c['label']}: held ({note})" if note else f"{c['label']}: held")
            cred_pts += 3
        elif c["status"] == "sitting":
            held.append(f"{c['label']}: you're sitting it ({note})" if note else f"{c['label']}: you're sitting it")
            cred_pts += 2
        else:
            gaps.append(f"{c['label']} {'preferred' if preferred else 'required'}")
            gap_pts += 1 if preferred else c.get("gap_weight", 4)
    tool_pts = 0
    for t in profile.tool_gaps:
        m = t["rx"].search(text)
        if m:
            preferred = bool(PREFERRED.search(_context(text, m)))
            gaps.append(f"{t['label']} {'preferred' if preferred else 'asked for'}")
            tool_pts += 1 if preferred else 2

    years = years_checks(text, profile)
    year_pts = 0
    for y in years:
        if not y["ok"]:
            short = y["asks"] - y["has"]
            gaps.append(f"asks {y['asks']}+ years of {y['area']}; your record shows about {y['has']:g}"
                        + (" (preferred)" if y["preferred"] else ""))
            if not y["preferred"]:
                year_pts += 8 if short >= 2 else 4
    return {"strengths": [s for _, s in strengths], "evidence_pts": min(ev_pts, 30),
            "core_ok": core_title >= 1 or core_body >= 2,
            "credentials_held": held, "cred_pts": min(cred_pts, 6), "gaps": gaps,
            "gap_pts": min(gap_pts, 12) + min(tool_pts, 6) + min(year_pts, 10), "years": years}


# Level points and how the level reads against where you are now.
LEVEL_PTS = {"step": 14, "lateral": 8, "stretch": 9, "other": 5, "unknown": 7}


def level_kind(seniority: str, profile: Profile) -> str:
    if seniority in profile.step_up_levels:
        return "step"
    if seniority in profile.stretch_levels:
        return "stretch"
    if seniority in profile.lateral_levels:
        return "lateral"
    return "unknown" if seniority == "unknown" else "other"


LEVEL_NOTE = {"step": "{} level, one of your next steps", "stretch": "{} level, a stretch",
              "lateral": "{} level, a lateral move"}


def score(job: Job, cfg: dict, profile: Profile) -> None:
    prefs = cfg.get("profile", {})
    a = assess(job, profile)
    reasons: list[str] = []

    top = max(job.lanes, key=lambda l: LANE_BY_ID[l].weight * job.lanes[l])
    lane_pts = LANE_BY_ID[top].weight * job.lanes[top] * 25
    reasons.append(LANE_BY_ID[top].label)
    mix = 8 if job.ai_x_security else 0
    if mix:
        reasons.append("AI × security")

    kind = level_kind(job.seniority, profile)
    level = LEVEL_PTS[kind]
    if kind in LEVEL_NOTE:
        reasons.append(LEVEL_NOTE[kind].format(job.seniority))

    remote = 6 if job.work_mode == "remote" else 0
    perm = {"permanent": 6, "unknown": 3}.get(job.employment, 1)
    pay = 0
    floor = prefs.get("salary_floor")
    top_pay = annualize(job.salary_max if job.salary_max else job.salary_min, job.salary_period)
    if job.salary_min is not None and not job.salary_estimated:
        pay += 3
        if floor and top_pay is not None and top_pay >= floor:
            pay += 3
            reasons.append(f"pays to ${round(top_pay / 1000)}k")
    if floor and top_pay is not None and top_pay < floor:
        pay -= 15
        job.flags.append("below-floor")
    if a["strengths"]:
        reasons.append("your record: " + ", ".join(s["label"].lower() for s in a["strengths"][:3]))

    penalty = a["gap_pts"] + (5 if job.staffing_agency else 0) + (6 if job.clearance == "required" else 0) \
        + (5 if "stale" in job.flags else 0) + (3 if "reposted" in job.flags else 0)
    job.fit = max(0, min(100, round(lane_pts + mix + a["evidence_pts"] + a["cred_pts"] + level + remote + perm + pay
                                    - penalty)))
    job.fit_reasons = reasons[:5]
    job.strengths = a["strengths"][:5]
    job.gaps = a["gaps"][:5]
    job.credentials_held = a["credentials_held"]
    job.flags = [f for f in job.flags if f != "qualified-step-up"]   # set after the roadmap (pipeline.run_jobs)
