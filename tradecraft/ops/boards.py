"""Recognize a real board seat in a job feed and read its terms.

Feed postings rarely say "security" or "AI" in a board title, so the title alone
decides whether a posting is a seat, and the text supplies the board type, the
compensation and the requirements. Hand-checked entries in curated/boards.toml
state the same fields themselves.
"""
from __future__ import annotations

import re

from ..model import norm_key

LISTINGS = ("seat", "resource")
COMPENSATION = ("paid", "equity", "volunteer", "")

# A title that names a seat.
SEAT_TITLE = re.compile(
    r"\b(advisory|governing|governance|nonprofit|non-profit|foundation|volunteer)? ?board (member|director|chair|treasurer|secretary|advis[oe]r|trustee)s?\b|"
    r"\bmembers?,? (of )?(the |our )?(advisory |governing )?(board|council)\b|"
    r"\bboard of (directors|trustees|advis[oe]rs|governors)\b|"
    r"\badvisory (board|council|committee)\b|"
    r"\b(non-?executive|independent) director\b|\bdirector[- ]at[- ]large\b|"
    r"^(volunteer )?trustees?\b", re.I)
# Staff jobs that serve or mention a board, and other uses of the same words.
NOT_A_SEAT = re.compile(
    r"\b(assistant|coordinator|liaison|administrator|analyst|specialist|paralegal|clerk|recruiter|engineer|developer|"
    r"associate|officer|counsel|attorney|accountant|relations|services|support|operations|sales|manager|intern)\b|"
    r"\bboard[- ]certified\b|\bbankruptcy\b|\bhead of\b|\bvice president\b|\bchief\b", re.I)
# "Seat" words that outrank the staff words above ("Board Member and Finance Manager", "Treasurer, Board of Directors").
CLEAR_SEAT = re.compile(r"\bboard member\b|\bmembers?,? (of )?(the |our )?(advisory |governing )?board\b|"
                        r"\badvisory board (member|advis[oe]r)\b", re.I)
STAFF_LEAD = re.compile(r"\b(assistant|liaison|coordinator|specialist|support|services|relations)\b.{0,12}\b(to|for|the)\b.*\bboard\b|"
                        r"\bboard members? (services|support|relations|experience|engagement|success)\b", re.I)
# In the text only a stated faith requirement counts; the weaker words count in a title or an organization's name.
FAITH_REQUIRED = re.compile(
    r"statement of faith|(personal|mature|active) (christian )?faith|christian faith|member of a (local )?church|"
    r"active in (a|their|your) (local )?church|church member|member congregation", re.I)
FAITH_BODY = re.compile(r"\b(ministry|ministries|gospel|christ|christian|church|bible|biblical|congregation|diocese|synagogue|unitarian)\b", re.I)
# A seat limited to residents of a state other than Indiana.
OTHER_STATE = re.compile(
    r"\bmust (reside|live|be located|be based|be (a )?residents?) (in|of) (the state of )?(?!indiana)"
    r"(alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|iowa|kansas|"
    r"kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|"
    r"new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|"
    r"south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming)\b", re.I)
# A standing talent pool, not a named opening. It stays on the page as a resource.
TALENT_POOL = re.compile(r"evergreen|expressions? of interest|register(ing)? your interest|not for a specific|future openings|talent (pool|guild|network)", re.I)
PAY_TO_SIT = re.compile(r"(personal|required|minimum|capital) investment (is |of |to )|invest(ing)? (a minimum|at least)|"
                        r"(membership|placement|onboarding|participation) fee", re.I)

_NONPROFIT = re.compile(r"\bnon-?profit\b|\bnot-for-profit\b|501\s?\(?c\)?|\bcharit(y|able)\b", re.I)
# "Volunteer" has to describe the seat: many paid postings mention managing or thanking volunteers.
_VOLUNTEER = re.compile(r"\bvolunteer[- ](board|role|position|seat|basis|opportunity|commitment|leadership)|\b(is|are) (a )?volunteers?\b|"
                        r"volunteer role:|"
                        r"\bunpaid\b|\buncompensated\b|\bpro bono\b|without compensation|not (a )?(compensated|paid)", re.I)
# Equity as pay, not equity as a nonprofit's mission.
_EQUITY = re.compile(r"\bequity[- ](based|stake|compensation|participation|grants?|options?|awards?|package|position|share)|\bequity\]|\[equity|"
                     r"\b(in|for|with|offer(s|ing)?|receive) equity\b(?! (and|in) )|\bstock options?\b|\bvesting\b", re.I)
_ADVISORY = re.compile(r"\badvisory\b|\badvis[oe]rs?\b", re.I)
_STARTUP = re.compile(r"\bstart-?up\b|\bseed\b|\bseries [a-d]\b|\bpre-?revenue\b|\bfounders?\b", re.I)
_COMMITTEE = re.compile(r"\b(standards|program|review|public|government|federal|state) (committee|council|commission)\b", re.I)
_CORPORATE = re.compile(r"\b(non-?executive|independent) director\b|\bpublic company\b|\bpublicly traded\b|\bnasdaq\b|\bnyse\b", re.I)

_GIVING = re.compile(r"give[ /-]*(or|and)?[ /-]*get\b|board giving|(annual|personal|financial) (gift|giving|contribution|donation)|"
                     r"personally (meaningful|significant)|make a (financial )?(gift|donation|contribution)|"
                     r"(donate|contribute|raise) (at least |a minimum of )?\$", re.I)
_ELIGIBLE = re.compile(r"\bmust (have|live|reside|hold|maintain|include)\b|"
                       r"\bmust be (an? )?(current|active|registered|licensed|certified|resident|member|citizen|aged|over|at least|based|located|legally|us|u\.s\.)\b|"
                       r"\brequire[sd]?\b.{0,60}\b(member|membership|certif|resid|citizen|voter|years)|"
                       r"\bmembers? in good standing\b|\bopen to (current )?members\b", re.I)
_SENT = re.compile(r"(?<=[.!?;])\s+|\n+|\s•\s")


def is_seat(title: str, text: str = "", company: str = "") -> bool:
    """True for a posting that offers a seat, not a staff job around a board."""
    t = title or ""
    if not SEAT_TITLE.search(t) or STAFF_LEAD.search(t):
        return False
    if NOT_A_SEAT.search(t) and not CLEAR_SEAT.search(t):
        return False
    blob = f"{t} {company} {text or ''}"
    return not (FAITH_BODY.search(f"{t} {company}") or FAITH_REQUIRED.search(blob) or PAY_TO_SIT.search(blob) or OTHER_STATE.search(blob))


def listing(title: str, text: str) -> str:
    return "resource" if TALENT_POOL.search(f"{title} {text or ''}") else "seat"


def board_type(title: str, company: str, text: str) -> str:
    """One of the four kinds, or "" when the posting does not say."""
    blob = f"{title} {company} {text}"
    if _COMMITTEE.search(title):
        return "committee"
    if _NONPROFIT.search(blob):
        return "nonprofit"
    if _CORPORATE.search(blob):
        return "corporate"
    if _ADVISORY.search(title) or _STARTUP.search(blob):
        return "startup"
    return ""


def compensation(pay: str, text: str, title: str = "") -> str:
    if re.search(r"\bvolunteer\b", title, re.I) or _VOLUNTEER.search(text or ""):
        return "volunteer"
    if pay:
        return "paid"
    return "equity" if _EQUITY.search(f"{title} {text or ''}") else ""


def _pick(rx: re.Pattern, text: str, limit: int = 2) -> str:
    """Up to `limit` matching sentences; a long one is cut to the part around the match."""
    out = []
    for s in _SENT.split(text or ""):
        s = s.strip(" -•*")
        m = rx.search(s)
        if not m or s.endswith(":"):
            continue
        if len(s) > 260:
            a = max(0, m.start() - 110)
            a = s.find(" ", a) + 1 if a else 0
            s = ("… " if a else "") + s[a:a + 240].rsplit(" ", 1)[0] + " …"
        out.append(s)
        if len(out) == limit:
            break
    return " ".join(out)


def giving(text: str) -> str:
    """The posting's own words on donations or fundraising expected of members."""
    return _pick(_GIVING, text)


def eligibility(text: str) -> str:
    """The posting's own words on membership, residency, certification and experience."""
    return _pick(_ELIGIBLE, text)


def seat_key(host: str, title: str) -> str:
    """Identity of a seat: the organization and the role. "WeVote: board member" hosted by
    WeVote and "Board Member" posted by WeVote are one seat; the same role at two hosts is two."""
    h, role = norm_key(host), norm_key(title)
    if h and role.startswith(h + " "):
        role = role[len(h) + 1:]
    return f"board|{h}|{role}"
