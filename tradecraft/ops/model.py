"""One shape for everything on the opportunity desk: calls for papers and talks,
grants and fellowships, bounties, competitions, contributions that carry your
name, public comment, press requests, bylines, boards, teaching and paid expert
work. Each item gets a Standing score: what it does for your name.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

# kind -> (section, label). Sections are the desk's main tabs.
KINDS: dict[str, tuple[str, str]] = {
    "call": ("stage", "Calls for papers & talks"),
    "journal": ("stage", "Journals & rolling publication"),
    "grant": ("funding", "Grants"),
    "program": ("funding", "Fellowships & research programs"),
    "bounty": ("findings", "Bug bounties & disclosure programs"),
    "competition": ("findings", "Competitions & challenges"),
    "lead": ("findings", "Research leads"),
    "contribute": ("credit", "Named-credit contributions"),
    "comment": ("credit", "Public comment & policy"),
    "press": ("press", "Journalist requests"),
    "byline": ("press", "Bylines & contributed articles"),
    "media": ("press", "Source networks & expert directories"),
    "board": ("boards", "Boards & committees"),
    "help": ("nonprofits", "Hands-on nonprofit help"),
    "teach": ("side", "Teaching, reviewing & mentoring"),
    "paid": ("side", "Paid expert work"),
    "credential": ("side", "Credentials & milestones"),
}
SECTIONS = {
    "stage": "The stage", "funding": "Funding & fellowships", "findings": "Findings & bounties",
    "credit": "Named credit & policy", "press": "Press", "boards": "Boards & committees", "nonprofits": "Nonprofits", "side": "Side work & growth",
}
BOARD_TYPES = {"startup": "Startup advisory", "nonprofit": "Nonprofit", "corporate": "Corporate (paid)",
               "committee": "Standards & program committees"}

# What you walk away with, and how much it counts on a CV, a bio or a board slate.
CREDIT_PTS = {"title": 20, "paper": 20, "doi": 20, "talk": 18, "cve": 18, "byline": 16, "fellowship": 18,
              "grant": 16, "named credit": 14, "prize": 14, "quote": 12, "public record": 10, "ranking": 8,
              "certificate": 8, "network": 6, "pay": 6, "none": 3}
TIER_PTS = {1: 30, 2: 20, 3: 10}
REACH_PTS = {1: 4, 2: 9, 3: 15}
EFFORT_PTS = {"hours": 10, "days": 7, "weeks": 4, "months": 2, "ongoing": 3}


@dataclass
class Opportunity:
    kind: str
    title: str
    host: str
    url: str
    source: str
    location: str = ""
    mode: str = ""              # "remote" | "in person" | "hybrid" | ""
    opens: str = ""             # ISO date a window opens (for calls not yet open)
    deadline: str = ""          # ISO date, or "" when rolling / not stated
    deadline_note: str = ""
    starts: str = ""
    ends: str = ""
    cost: str = ""
    pay: str = ""               # what it pays, if anything
    eligibility: str = ""
    summary: str = ""
    action: str = ""            # the next concrete step
    attribution: str = ""
    checked: str = ""           # date a hand-checked entry was verified
    board_type: str = ""        # boards only: startup | nonprofit | corporate | committee
    listing: str = ""           # boards: seat (a named opening) | resource (a route to seats)
                                # help: open (a named role or project) | program (a standing way in) | lead | founding
    compensation: str = ""      # boards only: paid | equity | volunteer | "" when not stated
    giving: str = ""            # boards only: donation or fundraising expected of members
    # Nonprofit work (kind "help", and nonprofit board seats)
    help: list = field(default_factory=list)   # keys of helping.HELP
    cause: str = ""
    time: str = ""              # what the organization asks for, in its own terms
    commitment: str = ""        # short (a day or less) | project (weeks) | ongoing
    need: int = 2               # 1 well resourced · 2 typical small nonprofit · 3 high risk or very thinly resourced
    # Standing inputs
    tier: int = 3               # 1 flagship · 2 strong · 3 community
    credit: str = "none"        # key of CREDIT_PTS
    reach: int = 2              # 1 niche · 2 field · 3 broad public
    effort: str = "days"        # key of EFFORT_PTS
    tags: list = field(default_factory=list)   # ai, security, dfir, policy, local, governance, paid
    # Filled by the desk
    id: str = ""
    standing: int = 0
    standing_parts: dict = field(default_factory=dict)
    why: list = field(default_factory=list)
    flags: list = field(default_factory=list)
    first_seen: str = ""
    match: int = 0              # nonprofit work only: see helping.match
    match_parts: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["section"] = KINDS.get(self.kind, ("other", ""))[0]
        return d


def standing(o: Opportunity) -> None:
    """0–100: prestige + credit + reach + fit + ease. Parts kept for the page."""
    tags = set(o.tags)
    prestige = TIER_PTS.get(o.tier, 10)
    credit = CREDIT_PTS.get(o.credit, 3)
    reach = REACH_PTS.get(o.reach, 9)
    fit = 0
    if {"ai", "security"} <= tags:
        fit += 14
    elif tags & {"ai", "security"}:
        fit += 8
    fit += 5 if "dfir" in tags else 0
    fit += 3 if tags & {"policy", "governance"} else 0
    fit += 4 if "local" in tags else 0
    fit = min(fit, 20)
    ease = EFFORT_PTS.get(o.effort, 5)
    if o.mode == "remote" or (o.location or "").lower() in ("online", "remote"):
        ease += 2
    if o.cost and not o.cost.lower().startswith(("free", "no cost", "none", "$0")):
        ease -= 3
    total = prestige + credit + reach + fit + ease
    o.standing = max(0, min(100, round(total)))
    o.standing_parts = {"prestige": prestige, "credit": credit, "reach": reach, "fit": fit, "ease": ease}
    why = []
    if o.tier == 1:
        why.append("flagship venue")
    if o.credit not in ("none", "network"):
        why.append(f"credit: {o.credit}")
    if {"ai", "security"} <= tags:
        why.append("AI × security")
    if "dfir" in tags:
        why.append("DFIR")
    if "local" in tags:
        why.append("Indianapolis")
    if o.pay:
        why.append("paid")
    o.why = why[:4]
