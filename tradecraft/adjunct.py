"""Adjunct watch: part-time teaching posts in cybersecurity and AI security that
pass Tyler's filters, kept as a hand-checked list.

University job pages mostly refuse automated readers, so this module fetches
nothing. A daily scheduled Claude task does the search, keeps
curated/adjunct.toml current and writes data/adjunct_brief.json; this module
reads both and writes data/adjunct.json for the page.
"""
from __future__ import annotations

import hashlib
import json
import tomllib
from datetime import datetime
from pathlib import Path

KINDS = ("posting", "lead")


def position_id(p: dict) -> str:
    """Stable across days, so a status set on the page stays with its row."""
    key = f'{p.get("school", "")}|{p.get("posting_id") or p.get("role", "")}'
    return "adj-" + hashlib.sha256(key.encode()).hexdigest()[:12]


def load_positions(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, "rb") as fh:
        positions = tomllib.load(fh).get("position", [])
    for p in positions:
        p.setdefault("kind", "posting")
        p["id"] = position_id(p)
    return sorted(positions, key=lambda p: p.get("rank", 999))


def run(cfg: dict, root: Path, out: Path, today: datetime) -> dict:
    positions = load_positions(root / cfg["adjunct"]["file"])
    day = today.date().isoformat()
    for p in positions:
        deadline = p.get("deadline") or ""
        p["closed"] = bool(deadline) and deadline < day
    brief_path = out / "adjunct_brief.json"
    brief = json.loads(brief_path.read_text()) if brief_path.exists() else {}
    stamp = today.isoformat(timespec="seconds")
    (out / "adjunct.json").write_text(json.dumps({"positions": positions, "brief": brief, "checked_at": stamp}, indent=1))
    return {"positions": len(positions),
            "postings": sum(p["kind"] == "posting" for p in positions),
            "leads": sum(p["kind"] == "lead" for p in positions),
            "past_deadline": sum(p["closed"] for p in positions)}
