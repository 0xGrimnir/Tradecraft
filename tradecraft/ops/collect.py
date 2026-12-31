"""Run the opportunity desk: live feeds + hand-checked lists → screened, scored,
de-duplicated → data/ops.json."""
from __future__ import annotations

import json
import re
import tomllib
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from ..model import norm_key, stable_id
from . import boards, feeds
from .model import KINDS, Opportunity, standing

CURATED_KEYS = set(Opportunity.__dataclass_fields__) - {"id", "standing", "standing_parts", "why", "flags", "first_seen"}


def load_curated(folder: Path) -> tuple[list[Opportunity], list[str]]:
    items, problems = [], []
    for path in sorted(folder.glob("*.toml")):
        with open(path, "rb") as fh:
            rows = tomllib.load(fh).get("item", [])
        for i, r in enumerate(rows):
            unknown = set(r) - CURATED_KEYS - {"until"}
            if unknown or r.get("kind") not in KINDS:
                problems.append(f"{path.name} #{i + 1}: {'unknown kind ' + str(r.get('kind')) if r.get('kind') not in KINDS else 'unknown keys ' + ', '.join(sorted(unknown))}")
                continue
            until = r.pop("until", "")
            o = Opportunity(source="curated", **{k: v for k, v in r.items() if k in CURATED_KEYS and k != "source"})
            if until:
                o.ends = o.ends or until
            items.append(o)
    return items, problems


def from_jobs(rows: list[dict]) -> list[Opportunity]:
    """Teaching posts, paid expert work and board seats that the job feeds carry but
    the job lanes exclude (they're side work, not a next job)."""
    out = []
    for j in rows:
        title = j.get("title", "")
        board = bool(j.get("board"))
        kind = "paid" if j.get("gig") else ("board" if board else "teach")
        out.append(Opportunity(
            kind=kind, title=title, host=j.get("company", ""), url=j.get("url", ""), source=f"jobs:{j.get('source')}",
            location=j.get("location", ""), mode="remote" if j.get("work_mode") == "remote" else "",
            deadline=(j.get("closes_at") or "")[:10], deadline_note="Posted " + (j.get("posted_at") or "")[:10],
            pay=j.get("pay", ""), summary=(j.get("description") or "")[:360],
            action=("Apply; these are short paid projects writing or grading security tasks for AI labs." if j.get("gig")
                    else "Confirm the seat on the organization's own page, then apply with a short board statement and your CV." if board
                    else "Apply with a short teaching statement and your CV."),
            attribution=j.get("attribution", ""),
            **({k: j.get(k, "") for k in ("board_type", "compensation", "giving", "eligibility")} | {"listing": "seat"} if kind == "board" else {}),
            tier=3, credit="title" if board else "pay", reach=1, effort="ongoing",
            tags=feeds.tags_for(f"{title} {j.get('description', '')[:600]}")))
    return out


def screen(o: Opportunity, today: str) -> Opportunity | None:
    if o.deadline and o.deadline < today:
        return None
    if o.ends and o.ends < today and not (o.deadline and o.deadline >= today):
        return None
    loc = o.location or ""
    if o.kind == "call" and o.source != "curated" and loc and not feeds.place_ok(loc, o.mode in ("remote", "hybrid")):
        if o.tier >= 3:
            return None
        o.flags.append("abroad")
    soon = (datetime.fromisoformat(today) + timedelta(days=10)).date().isoformat()
    if o.opens and o.opens > today:
        o.flags.append("not-open-yet")
    elif o.deadline and o.deadline <= soon:
        o.flags.append("closing-soon")
    if not o.deadline and not (o.opens and o.opens > today):
        o.flags.append("rolling")
    if o.pay:
        o.flags.append("paid")
    if o.giving:
        o.flags.append("donation-expected")
    if o.cost and not o.cost.lower().startswith(("free", "no cost", "none", "$0")):
        o.flags.append("costs-money")
    o.id = stable_id(o.kind, o.url or o.title, o.title)
    return o


def dedupe(items: list[Opportunity]) -> list[Opportunity]:
    """One entry per opportunity, hand-checked entries first. A board seat is the same seat only
    when the organization and the role match, because "Board member" is a title many share, and
    one organization can list several seats on one page."""
    best: dict[str, Opportunity] = {}
    link = lambda x: re.sub(r"^https?://(www\.)?|/$", "", x.url or "").lower()
    for o in sorted(items, key=lambda x: 0 if x.source == "curated" else 1):
        if o.kind == "board":
            k = boards.seat_key(o.host, o.title)
        else:
            k = norm_key(o.kind, re.sub(r"\b20\d\d\b|call for (papers|speakers|presentations)", "", o.title.split(":")[0]))
        hit = best.get(k) or next((b for b in best.values() if link(o) and link(b) == link(o)
                                   and not (o.kind == b.kind == "board" and o.source == b.source)), None)
        if hit:
            if o.deadline and not hit.deadline:
                hit.deadline, hit.deadline_note = o.deadline, o.deadline_note
            continue
        best[k] = o
    return list(best.values())


def run(cfg: dict, root: Path, out: Path, today_dt: datetime) -> dict:
    today = today_dt.date().isoformat()
    status: dict[str, str] = {}
    raw: list[Opportunity] = []
    enabled = cfg["ops"]["enabled"] + cfg["press"]["enabled"]
    for name in enabled:
        try:
            batch = feeds.SOURCES[name](cfg)
            raw += batch
            status[name] = f"ok {len(batch)}"
        except Exception as e:                       # a failing feed never sinks the run
            status[name] = f"skipped: {type(e).__name__}: {e}"
    curated, problems = load_curated(root / cfg["ops"]["curated_dir"])
    raw += curated
    status["curated"] = f"ok {len(curated)}" + (f"; {len(problems)} rejected" if problems else "")
    side_path = out / "_side.json"
    if side_path.exists():
        side = from_jobs(json.loads(side_path.read_text()))
        raw += side
        status["job-feeds (teaching, advisory)"] = f"ok {len(side)}"
        side_path.unlink()
    kept = [o for o in (screen(o, today) for o in raw) if o]
    items = dedupe(kept)
    seen_path = out / "ops_seen.json"
    seen = json.loads(seen_path.read_text()) if seen_path.exists() else {}
    stamp = today_dt.isoformat(timespec="seconds")
    for o in items:
        standing(o)
        o.first_seen = seen.setdefault(o.id, stamp)
        if o.first_seen[:10] == today:
            o.flags.append("new-today")
    cutoff = (today_dt - timedelta(days=365)).isoformat()
    seen = {k: v for k, v in seen.items() if v >= cutoff}
    items.sort(key=lambda o: (-o.standing, o.deadline or "9999"))
    (out / "ops.json").write_text(json.dumps([o.to_dict() for o in items], indent=1))
    seen_path.write_text(json.dumps(seen))
    by_kind = Counter(o.kind for o in items)
    seats = [o for o in items if o.kind == "board"]
    brief_path = out / "boards_brief.json"
    brief = json.loads(brief_path.read_text()) if brief_path.exists() else {}
    board_info = {"open_seats": sum(o.listing == "seat" for o in seats),
                  "resources": sum(o.listing != "seat" for o in seats),
                  "from_job_feeds": sum(o.source != "curated" for o in seats),
                  "last_swept": brief.get("date", "")}
    by_section = Counter(KINDS[o.kind][0] for o in items)
    return {"kept": len(items), "fetched": len(raw), "sources": status, "curated_problems": problems, "boards": board_info,
            "_summary": {"ops": len(items), "ops_sections": dict(by_section), "ops_kinds": dict(by_kind)}}
