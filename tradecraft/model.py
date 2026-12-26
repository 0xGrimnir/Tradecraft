"""The one shape every source is normalized into, plus the text heuristics
that fill in what sources leave out (work mode, employment type, seniority, pay)."""
from __future__ import annotations

import hashlib
import html
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

WORK_MODES = ("remote", "hybrid", "onsite", "unknown")
EMPLOYMENT = ("permanent", "contract", "temporary", "part_time", "internship", "unknown")


@dataclass
class Job:
    source: str                 # adapter id, e.g. "usajobs"
    source_id: str              # the id the source uses
    title: str
    company: str
    url: str                    # the source's own page for the job (link back here)
    apply_url: str = ""
    location: str = ""          # display text
    city: str = ""
    state: str = ""
    country: str = ""
    work_mode: str = "unknown"
    employment: str = "unknown"
    seniority: str = "unknown"
    salary_min: float | None = None
    salary_max: float | None = None
    salary_period: str = ""     # "year" | "hour"
    salary_estimated: bool = False
    posted_at: str = ""         # ISO 8601, UTC
    closes_at: str = ""
    description: str = ""       # plain text, trimmed
    attribution: str = ""       # credit line the source asks for
    usajobs_series: str = ""
    # filled by the pipeline
    id: str = ""
    lanes: dict = field(default_factory=dict)
    near_home: bool = False
    staffing_agency: bool = False
    clearance: str = ""           # "" | "required" | "preferred"
    security_clearance_hint: str = ""   # what the source said, e.g. USAJOBS SecurityClearance
    ai_x_security: bool = False   # lands in an AI lane and a security lane
    fit: int = 0
    fit_reasons: list = field(default_factory=list)
    strengths: list = field(default_factory=list)       # parts of your record the posting asks for
    gaps: list = field(default_factory=list)            # what it asks for that your record doesn't show
    credentials_held: list = field(default_factory=list)
    roadmap: dict = field(default_factory=dict)         # roadmap to hire (tradecraft/roadmap.py)
    flags: list = field(default_factory=list)
    also_on: list = field(default_factory=list)
    first_seen: str = ""
    last_seen: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------- text helpers

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def plain(text: str | None, limit: int = 6000) -> str:
    """HTML (possibly entity-escaped twice, as Greenhouse sends it) to one line of plain text."""
    if not text:
        return ""
    text = html.unescape(html.unescape(text))
    text = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", text, flags=re.I)
    text = _TAG.sub(" ", text)
    text = _WS.sub(" ", text).strip()
    return text[:limit]


def body_text(text: str | None, limit: int = 10000) -> str:
    """A posting's body as plain text that keeps its line breaks.

    Paragraphs, list items and headings each start a new line, because the
    roadmap to hire reads requirement lists line by line.
    """
    if not text:
        return ""
    text = html.unescape(html.unescape(text))
    text = re.sub(r"<(br|/p|/li|/h\d|/div|/tr|/ul|/ol)[^>]*>|<li[^>]*>", "\n", text, flags=re.I)
    text = _TAG.sub(" ", text)
    text = re.sub(r"[ \t\r\f\v\u00a0]+", " ", text)
    text = re.sub(r" *\n[ \n]*", "\n", text).strip()
    return text[:limit]


def norm_key(*parts: str) -> str:
    joined = " ".join(p or "" for p in parts).lower()
    joined = re.sub(r"\b(inc|llc|corp|corporation|co|company|the)\b\.?", "", joined)
    joined = re.sub(r"[^a-z0-9]+", " ", joined)
    return _WS.sub(" ", joined).strip()


def stable_id(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def iso(value) -> str:
    """Accept ISO strings, epoch seconds or epoch milliseconds; return UTC ISO or ''."""
    if value in (None, "", 0):
        return ""
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
            n = float(value)
            if n > 1e12:
                n /= 1000
            return datetime.fromtimestamp(n, tz=timezone.utc).isoformat(timespec="seconds")
        s = str(value).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OverflowError, OSError):
        return ""


# ------------------------------------------------------------- inference rules

_REMOTE = re.compile(r"\b(fully remote|100% remote|remote[- ]first|work from home|wfh|telework|"
                     r"remote (position|role|opportunity|eligible)|\(remote\)|- remote|remote,|^remote)\b", re.I)
_HYBRID = re.compile(r"\bhybrid\b", re.I)
_ONSITE = re.compile(r"\b(on[- ]?site|in[- ]office|in[- ]person)\b", re.I)


def infer_work_mode(title: str, location: str, body: str, hint: str = "") -> str:
    hint = (hint or "").lower().replace("-", "").replace(" ", "")
    if hint in ("remote", "fullyremote"):
        return "remote"
    if hint == "hybrid":
        return "hybrid"
    if hint in ("onsite", "inoffice", "inperson"):
        return "onsite"
    head = f"{title} | {location}"
    if _HYBRID.search(head):
        return "hybrid"
    if re.search(r"\bremote\b", head, re.I):
        return "remote"
    if _HYBRID.search(body[:3000]):
        return "hybrid"
    if _REMOTE.search(body[:3000]):
        return "remote"
    if _ONSITE.search(body[:3000]) or location:
        return "onsite"
    return "unknown"


def infer_employment(title: str, body: str, hint: str = "") -> str:
    blob = f"{hint} {title}".lower()
    if re.search(r"intern(ship)?\b", blob):
        return "internship"
    if re.search(r"\b(contract|contractor|c2h|1099)\b", blob):
        return "contract"
    if re.search(r"\b(temp|temporary|seasonal)\b", blob):
        return "temporary"
    if re.search(r"part[- _]?time", blob):
        return "part_time"
    if re.search(r"\b(permanent|full[- _]?time|regular)\b", blob):
        return "permanent"
    b = body[:3000].lower()
    if re.search(r"contract[- ]to[- ]hire|\bcontract (role|position|assignment)\b|\b\d+[- ](month|week) contract", b):
        return "contract"
    if re.search(r"\btemporary (role|position|assignment)\b", b):
        return "temporary"
    if re.search(r"\bfull[- ]time\b|\bpermanent\b", b):
        return "permanent"
    return "unknown"


# Ordered: the first label whose pattern hits the title wins.
_SENIORITY = (
    ("executive", re.compile(r"\b(chief|ciso|cso|caio|cto|vice president|svp|evp|vp|head of)\b", re.I)),
    ("director", re.compile(r"\bdirector\b", re.I)),
    ("junior", re.compile(r"\b(junior|jr\.?|entry[- ]level|associate|apprentice|graduate|new grad|tier ?1|level ?1|l1)\b", re.I)),
    ("intern", re.compile(r"\bintern(ship)?\b", re.I)),
    ("principal", re.compile(r"\b(principal|distinguished|fellow)\b", re.I)),
    ("staff", re.compile(r"\bstaff\b", re.I)),
    ("manager", re.compile(r"\b(manager|supervisor|mgr)\b", re.I)),
    ("lead", re.compile(r"\b(lead|team lead|architect)\b", re.I)),
    ("senior", re.compile(r"\b(senior|sr\.?|advanced|expert|iii|iv|tier ?3|level ?3|l3)\b", re.I)),
    ("mid", re.compile(r"\b(ii|tier ?2|level ?2|l2)\b", re.I)),
    ("junior", re.compile(r"\b(i|tier ?1)\b", re.I)),
)
SENIOR_PLUS = ("executive", "director", "principal", "staff", "manager", "lead", "senior")


def infer_seniority(title: str, hint: str = "") -> str:
    for label, rx in _SENIORITY:
        if rx.search(title):
            return label
    for label, rx in _SENIORITY:
        if hint and rx.search(hint):
            return label
    return "unknown"


# Clearance. "Required" wins over "preferred"; a bare mention of clearances in an
# EEO paragraph doesn't count, so we look for the usual requirement phrasings.
_CLEAR_REQ = re.compile(
    r"\b(ts\s*/\s*sci|top secret|secret clearance|security clearance (is )?required|active (secret|ts|top secret|security) clearance|"
    r"(must|able to) (hold|obtain|maintain) an? (active )?(secret|top secret|ts|security|dod|public trust)|"
    r"clearance required|full[- ]scope poly|ci poly|polygraph|q clearance|dod 8570|iat level|iam level)\b", re.I)
_CLEAR_PREF = re.compile(r"\b(clearance (is )?(preferred|a plus|desired|nice to have)|ability to obtain (a )?(security )?clearance|"
                         r"public trust|clearance eligib)", re.I)


def infer_clearance(title: str, body: str, hint: str = "") -> str:
    h = (hint or "").lower()
    if h and not re.search(r"not required|not applicable|none|^$", h):
        return "required"
    blob = f"{title} {body[:6000]}"
    if _CLEAR_REQ.search(blob):
        return "required"
    if _CLEAR_PREF.search(blob):
        return "preferred"
    return ""


_MONEY = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k)?", re.I)


def parse_salary(text: str) -> tuple[float | None, float | None, str]:
    """Pull a pay range out of free text like '$68,000 - $82,000 a year' or '$31/hr'."""
    if not text:
        return None, None, ""
    nums = []
    for m in _MONEY.finditer(text[:6000]):
        n = float(m.group(1).replace(",", ""))
        if m.group(2):
            n *= 1000
        nums.append(n)
        if len(nums) == 2:
            break
    if not nums:
        return None, None, ""
    lo, hi = min(nums), max(nums)
    period = "hour" if hi < 300 else "year"
    if period == "year" and hi < 15000:      # monthly or noise; don't guess
        return None, None, ""
    return lo, hi, period


def annualize(amount: float | None, period: str) -> float | None:
    if amount is None:
        return None
    return amount * 2080 if period == "hour" else amount
