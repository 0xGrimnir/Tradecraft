"""Hands-on help for nonprofits: find it in a job feed, and score how well it matches.

Standing measures what an opportunity does for a name, which buries volunteer
work. The Match score used here asks different questions: does the work need the
skills on hand, how much does the organization need the help, can you start now,
and is it close to home. Time is shown and never lowers the score.
"""
from __future__ import annotations

import re

from . import boards

# help type -> label. "board" is added on the page for nonprofit board seats.
HELP = {"incident": "Incident response", "assessment": "Security assessments", "ai": "AI guidance",
        "training": "Training", "mentoring": "Mentoring", "technical": "General technology"}
CORE = {"incident", "assessment", "ai", "training", "mentoring"}     # ranked equally
# open: a named role or project · program: a standing way in · lead: worth contacting, though
# it advertises no role for an experienced professional · founding: for starting a group
LISTINGS = ("open", "program", "lead", "founding")
COMMITMENTS = ("short", "project", "ongoing", "")

# IT, AI and STEM stay case-sensitive, because "it" and "stem" are ordinary words.
_TECH = (r"(?i:cyber|security|infosec|privacy|technolog|software|computer|coding|data|artificial intelligence|machine learning|digital|robotics)|"
         r"\bA\.?I\b|\bIT\b|\bSTEM\b")
_TYPES = {
    "incident": re.compile(r"incident|forensic|\bdfir\b|\bbreach\b|threat (intel|analyst|hunt)|\bsoc\b", re.I),
    "assessment": re.compile(r"cyber|information security|infosec|data (security|protection|privacy)|\bIT security\b|security (analyst|architect|engineer|officer|lead|manager|"
                             r"director|advisor|consultant|specialist|assessment)|privacy|vulnerabilit|penetration|\bGRC\b", re.I),
    "ai": re.compile(r"\bA\.?I\b|(?i:artificial intelligence|machine learning)|\bLLMs?\b"),
    "training": re.compile(r"train(er|ing)|instructor|curriculum|workshop|teach|tutor|awareness", re.I),
    "mentoring": re.compile(r"mentor|coach", re.I),
    "technical": re.compile(r"\bIT\b|\bC[TI]O\b|(?i:information technology|technology (advisor|officer|director|lead|strateg|volunteer|consultant)|"
                            r"systems? administrat|cloud|network (admin|engineer)|devops|data (engineer|analyst|scien)|software|web develop|developer|database)"),
}
# The same words in jobs that have nothing to do with technology, and roles meant for students.
_OTHER = re.compile(r"security (guard|escort|patrol)|event security|food security|housing security|social security|national security|"
                    r"\b(intern|internship|trainee|apprentice|counsel|attorney|paralegal|lawyer)\b|\b(junior|entry[- ]level)\b", re.I)
_NONPROFIT = re.compile(r"\bnon-?profit\b|\bnot-for-profit\b|501\s?\(?c\)?|\bcharit(y|able)\b|\bNGO\b|\bfoundation\b", re.I)

CAUSES = [
    ("Health", r"health|patient|medical|disease|hospital"),
    ("Children and youth", r"youth|children|child\b|kids|foster"),
    ("Education", r"education|school|student|literacy|stem\b"),
    ("Disaster relief", r"disaster|emergency relief|humanitarian"),
    ("Civic and human rights", r"voter|civic|democracy|human rights|immigra|survivor|justice"),
    ("Housing and poverty", r"homeless|housing|hunger|food (bank|insecur)|poverty"),
    ("Environment and animals", r"climate|environment|conservation|ocean|wildlife|animal"),
    ("Veterans", r"veteran|military famil"),
]


def help_types(title: str) -> list[str]:
    """What the title asks for. Training and mentoring count only when the subject is technical."""
    t = title or ""
    if _OTHER.search(t):
        return []
    got = [k for k, rx in _TYPES.items() if rx.search(t)]
    if not re.search(_TECH, t):
        got = [k for k in got if k not in ("training", "mentoring")]
    # "Cybersecurity analyst" is an assessment role, not general technology as well.
    return [k for k in got if k != "technical"] if set(got) & {"incident", "assessment", "ai"} else got


def is_help(title: str, company: str, text: str, employment: str = "") -> bool:
    """True for unpaid work at a nonprofit that needs technical or security skill."""
    if boards.is_seat(title, text, company) or not help_types(title):
        return False
    unpaid = boards.compensation("", text, title) == "volunteer" or "volunteer" in (employment or "").lower()
    blob = f"{title} {company} {text or ''}"
    return bool(unpaid and _NONPROFIT.search(blob)) and not (
        boards.FAITH_BODY.search(f"{title} {company}") or boards.FAITH_REQUIRED.search(blob)
        or boards.PAY_TO_SIT.search(blob) or boards.OTHER_STATE.search(blob))


def cause(company: str, text: str) -> str:
    """The cause the posting names most often, or "" when it names none."""
    blob = f"{company} {text or ''}"
    hits = [(len(re.findall(rx, blob, re.I)), -i, name) for i, (name, rx) in enumerate(CAUSES)]
    best = max(hits)
    return best[2] if best[0] else ""


_TIME = re.compile(r"[^.\n;]{0,60}\b\d+\s?(-|–|to)?\s?\d*\+?\s?(hours?|hrs?)\b[^.\n;]{0,40}(week|month|session|project|mission)[^.\n;]{0,20}", re.I)


def time_asked(text: str) -> str:
    m = _TIME.search(text or "")
    return " ".join(m.group(0).split())[:140] if m else ""


def match(o) -> None:
    """0–100: skills + need + can start now + close to home. Time never counts against it."""
    tags, kinds = set(o.tags), set(o.help)
    if o.kind == "board":
        skill = 30 if tags & {"ai", "security", "dfir"} else 20
        ready = 15 if o.listing == "seat" else 5
    else:
        core = len(kinds & CORE)
        skill = 40 if core > 1 else 34 if core else 18
        ready = {"open": 15, "program": 11}.get(o.listing, 4)
    need = {1: 10, 2: 20, 3: 30}.get(o.need, 20)
    local = 15 if "local" in tags else 0
    o.match_parts = {"skills": skill, "need": need, "can start": ready, "close to home": local}
    o.match = skill + need + ready + local
