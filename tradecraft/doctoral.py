"""Doctoral watch: the AI, cybersecurity and DBA programs on Tyler's list, and a
daily check of each program's key pages for changes (deadlines, approvals,
delivery, cost).

The judgment sweep for new programs is done by a daily scheduled Claude task that
writes data/doctoral_brief.json; this module only reads that file.
"""
from __future__ import annotations

import hashlib
import json
import re
import tomllib
from datetime import datetime
from pathlib import Path

from .model import plain
from .net import get_text

_NOISE = re.compile(r"©\s*\d{4}|copyright \d{4}|\b\d{1,2}:\d{2}\s*(am|pm)?\b|last updated[^.]{0,40}", re.I)
_SENT = re.compile(r"(?<=[.!?])\s+")


def normalize(html_text: str) -> str:
    text = re.sub(r"<(script|style|nav|footer|header)[^>]*>.*?</\1>", " ", html_text or "", flags=re.S | re.I)
    text = plain(text, 60000)
    return _NOISE.sub("", text).strip()


def changed_sentences(old: str, new: str, limit: int = 6) -> list[str]:
    before = set(s.strip() for s in _SENT.split(old) if len(s.strip()) > 25)
    added = [s.strip() for s in _SENT.split(new) if len(s.strip()) > 25 and s.strip() not in before]
    return [s[:280] for s in added[:limit]]


def load_programs(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, "rb") as fh:
        return tomllib.load(fh).get("program", [])


def run(cfg: dict, root: Path, out: Path, today: datetime) -> dict:
    programs = load_programs(root / cfg["doctoral"]["file"])
    state_path = out / "doctoral_state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    pages_dir = out / "doctoral_pages"
    pages_dir.mkdir(exist_ok=True)
    stamp = today.isoformat(timespec="seconds")
    status = {}
    for p in programs:
        p["changes"] = []
        for url in p.get("watch", []):
            key = hashlib.sha256(url.encode()).hexdigest()[:16]
            rec = state.setdefault(key, {"url": url})
            try:
                text = normalize(get_text(url))
            except Exception as e:
                rec["last_error"] = f"{type(e).__name__}: {e}"
                status[url] = "error"
                continue
            digest = hashlib.sha256(text.encode()).hexdigest()
            page = pages_dir / f"{key}.txt"
            if rec.get("hash") and rec["hash"] != digest:
                old = page.read_text() if page.exists() else ""
                rec["changed_on"] = stamp
                rec["changes"] = changed_sentences(old, text)
            rec.setdefault("first_checked", stamp)
            rec["hash"], rec["last_checked"] = digest, stamp
            rec.pop("last_error", None)
            page.write_text(text)
            status[url] = "ok"
            if rec.get("changed_on"):
                p["changes"].append({"url": url, "changed_on": rec["changed_on"], "added": rec.get("changes", [])})
        p["last_changed"] = max((c["changed_on"] for c in p["changes"]), default="")
    brief_path = out / "doctoral_brief.json"
    brief = json.loads(brief_path.read_text()) if brief_path.exists() else {}
    state_path.write_text(json.dumps(state, indent=1))
    (out / "doctoral.json").write_text(json.dumps({"programs": programs, "brief": brief, "checked_at": stamp}, indent=1))
    return {"programs": len(programs), "pages": len(status), "errors": sum(v == "error" for v in status.values())}
