"""Roadmap to hire: for every posting, what you have, what you're missing, and
what to do about it.

The engine reads each posting's own requirement lists. It finds the
qualification and preference sections, splits them into single requirements,
and checks each one against your record in `roadmap.toml` and `profile.toml`.
Every requirement comes out as met, partly met (it needs framing or a small
step), being sat (a credential you are scheduled to sit), missing, or a blocker
(something you can't get on your own, such as an active clearance). Each gap
carries a concrete action with an honest effort estimate.

From those it writes, per job:
- a verdict: apply now, apply and close a gap in parallel, build toward it, or
  not your road, with how long until you're ready;
- the ordered moves that close the gaps;
- positioning: a headline, three résumé lines and two interview stories chosen
  for what this posting asks, and the posting's own words you can honestly mirror;
- logistics worth knowing (travel, on-call, location, citizenship, clearance);
- any required lines the engine couldn't map, so you read those yourself.

Across all postings it writes the plan: which gaps block the most jobs, which
single moves would open the most, and where the next titles are. Everything
specific to you lives in the two TOML files; this module holds no facts about you.
"""
from __future__ import annotations

import re
import statistics
import tomllib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .model import Job, annualize

EFFORT_ORDER = ["reframe", "quick", "medium", "long", "blocker"]
EFFORT_LABEL = {"reframe": "Today, on the application", "quick": "Up to about a month",
                "medium": "One to six months", "long": "Six months or more", "blocker": "Needs something you can't get yourself"}
VERDICTS = {
    "apply-now": "Apply now",
    "apply-and-close": "Apply now, close a gap in parallel",
    "build-toward": "Build toward it",
    "not-your-road": "Not your road",
    "unclear": "Read the posting",
}
VERDICT_RANK = {"apply-now": 0, "apply-and-close": 1, "unclear": 1, "build-toward": 2, "not-your-road": 3}
LEVEL_WORD = {"executive": "executive", "director": "director", "principal": "principal", "staff": "staff",
              "manager": "manager", "lead": "lead", "senior": "senior", "unknown": ""}

# ------------------------------------------------------------------ posting structure

_REQ_HEAD = (r"(?:required|minimum|basic|essential|job|key|position)?\s*(?:qualifications|requirements)"
             r"(?:\s*\((?:must haves?|required)\))?|required (?:skills|experience|education)|"
             r"(?:here(?:'|’)s )?what you(?:(?:'|’)ll| will)? (?:need|bring)(?: to the (?:role|team))?|who you are|"
             r"you (?:have|bring)|you(?:'|’)ll (?:need|have)|what we(?:'|’)re looking for|what we look for|"
             r"requirements? (?:and|&) qualifications|qualifications (?:and|&) (?:experience|skills)|"
             r"must haves?|knowledge,? skills,? (?:and|&) abilities|skills (?:and|&) (?:experience|qualifications)|"
             r"education(?: (?:and|&) (?:experience|training))?|experience (?:and|&) education|why you\??|"
             r"your background|about you")
_PREF_HEAD = (r"(?:preferred|desired|desirable|additional|bonus|nice[- ]to[- ]have)(?: (?:experience and )?"
              r"(?:qualifications|skills|experience|requirements|attributes))?|it would be a plus|bonus points|pluses")
_DUTY_HEAD = (r"(?:key |primary |essential |core |major )?(?:responsibilities|duties|functions)|"
              r"what you(?:(?:'|’)ll| will) do|the role|about the (?:role|position|job)|your (?:role|impact)|"
              r"your (?:primary |key )?responsibilities(?: (?:may )?include)?|"
              r"day[- ]to[- ]day|position (?:summary|overview)|job (?:summary|description|overview)|in this role")
_STOP_HEAD = (r"about (?:us|the company|our company)|benefits|compensation|pay (?:range|transparency)|"
              r"salary(?: range)?|equal (?:opportunity|employment)|eeo statement|why (?:join|work)|perks|"
              r"what we offer|our (?:commitment|culture|values)|physical (?:demands|requirements)|"
              r"work(?:ing)? (?:environment|conditions)|disclaimer|hiring process|application process|how to apply")
_HEAD = re.compile(rf"(?P<pref>{_PREF_HEAD})|(?P<req>{_REQ_HEAD})|(?P<duty>{_DUTY_HEAD})|(?P<stop>{_STOP_HEAD})", re.I)

_STARTERS = (r"Experience|Ability|Able to|Strong|Proficien\w*|Demonstrated|Knowledge|Bachelor\S*|Master\S*|"
             r"Associate\S*|High school|Graduate|Familiarity|Understanding|Excellent|Advanced|Previous|Prior|"
             r"Certification|Certified|Must|Working knowledge|Comfort\w*|Proven|At least|Minimum|Current|Active|"
             r"Valid|Self-\w+|Detail|Solid|Exceptional|Basic|Intermediate|Expert\w*|Comprehensive|Hands-on|"
             r"Background|Superior|Outstanding|Willing\w*|Licensed|License|Registered|Proficiency|Competen\w*|"
             r"Skilled|Skill in|Successful|Track record|Commitment|Bilingual|Fluency|Exposure|Familiar|"
             r"Preferred|Required|Desired|Effective|Professional|Thorough|Excellent|"
             r"\d{1,2}\+?\s*(?:\(\d+\)\s*)?(?:or more\s*)?(?:-\s*\d+\s*)?\+?\s*years?|"
             r"One|Two|Three|Four|Five|Six|Seven|Eight|Ten")
_SPLIT_STARTER = re.compile(rf"(?<=[a-z0-9\)%’'])\s+(?=(?:{_STARTERS})\b)")
_SPLIT_SENT = re.compile(r"(?<=[.;!?])\s+(?=[A-Z0-9(])")
_SPLIT_BULLET = re.compile(r"\s*(?:[•·▪‣●■◦]|\s-\s(?=[A-Z]))\s*")
_REQ_CUE = re.compile(r"experience|degree|required|requirement|must|ability to|knowledge of|proficien|certif|"
                      r"licen|years|familiar|understanding of|skills? in|background in|preferred", re.I)
_BOILER = re.compile(r"(for more information|please visit|to learn more|if you (require|need)|we are an equal|"
                     r"equal opportunity|e-?verify|this (position|role) (is|will)|the (pay|salary|compensation)|"
                     r"pay range|base pay|benefits include|our company|about us|join us|apply (now|today)|"
                     r"why [\w.&-]+( [\w.&-]+)?\?$)", re.I)
_STRONG_REQ = re.compile(r"\b\d{1,2}\+?\s*(?:\(\d+\)\s*)?years?|degree|required|must have|certif|licen|proficien|"
                         r"knowledge of|experience (?:in|with|working)|familiarity with|understanding of", re.I)
_DUTY_VERB = re.compile(r"(coordinate|contribute|manage|lead|develop|support|serve|partner|own|drive|build|create|"
                        r"ensure|maintain|oversee|monitor|review|prepare|conduct|provide|assist|perform|track|analyze|"
                        r"identify|collaborate|work with|act as|facilitate|respond|process|document|implement)\b", re.I)
_UNREAD_CUE = re.compile(r"experience|degree|required|must|knowledge of|proficien|certif|licen|years|familiar", re.I)
_NOT_REQ = re.compile(r"^(together|we |our |at |the company|this (role|position)|you will|join)|citizen|clearance|"
                      r"compensation|salary|pay range|as required by|posted until|reasonable accommodation|"
                      r"background check|drug (test|screen)|travel|vaccinat|equal opportunity", re.I)
_PREF_WORDS = re.compile(r"\b(preferred|a plus|desired|desirable|nice to have|bonus|ideally|helpful|"
                         r"advantageous|is a plus|not required)\b", re.I)
_WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_YEARS = re.compile(r"(?:\b(\d{1,2})|\b(one|two|three|four|five|six|seven|eight|nine|ten))\s*(?:\(\d+\)\s*)?"
                    r"(?:\+|or more)?\s*(?:-|to)?\s*(?:\d{1,2}\s*)?\+?\s*years?", re.I)


def _is_header(text: str, m: re.Match) -> bool:
    s = m.group(0).strip()
    if not s or not s[0].isupper():
        return False
    before = text[max(0, m.start() - 2): m.start()]
    if re.search(r"[,(/&]\s*$", before):
        return False                                    # an item in a list, like "(HR, Benefits, Finance)"
    after = text[m.end(): m.end() + 3]
    at_line_start = m.start() == 0 or "\n" in before
    if re.match(r"\s*[:\-–—]", after) or at_line_start and (not after or after[0] in "\n:"):
        return True
    if re.match(r"[^.\n:]{0,35}:", text[m.end(): m.end() + 40]) and m.lastgroup != "stop":
        return True                                     # "What we're looking for you to bring:"
    title_case = all(w[0].isupper() for w in re.findall(r"[A-Za-z][\w'’]*", s) if w.lower() not in ("and", "to", "the", "of", "you", "will", "ll"))
    return title_case and bool(re.match(r"\s+[A-Z0-9•]", after)) and (at_line_start or not re.search(r"[a-z,]$", before.strip() or "."))


def sections(text: str) -> list[tuple[str, str]]:
    """Split a posting into (kind, text) sections: required, preferred, duties, stop, intro."""
    heads = [(m.start(), m.end(), m.lastgroup) for m in _HEAD.finditer(text) if _is_header(text, m)]
    if not heads:
        return [("intro", text)]
    out = [("intro", text[: heads[0][0]])] if heads[0][0] > 0 else []
    for i, (s, e, kind) in enumerate(heads):
        end = heads[i + 1][0] if i + 1 < len(heads) else len(text)
        chunk = re.sub(r"^[^.\n:]{0,35}:\s*", "", text[e:end].strip(" :-–—\n"))
        if chunk:
            out.append(({"req": "required", "pref": "preferred", "duty": "duties", "stop": "stop"}[kind], chunk))
    return out


def units(text: str) -> list[str]:
    """Split a section into single requirements or duties."""
    out = []
    for line in text.split("\n"):
        for piece in _SPLIT_BULLET.split(line):
            for sent in _SPLIT_SENT.split(piece):
                parts = _SPLIT_STARTER.split(sent)
                merged = []
                for u in parts:
                    if merged and re.search(r"\b(or|and|with|of|to|than|plus|including|in|a|an|the)$", merged[-1].strip(), re.I):
                        merged[-1] = merged[-1].rstrip() + " " + u
                    else:
                        merged.append(u)
                for u in merged:
                    u = u.strip(" ,;:-–—")
                    if 12 <= len(u):
                        out.append(u[:400])
    return out


# ------------------------------------------------------------------ knowledge

@dataclass
class KB:
    skills: list = field(default_factory=list)
    actions: dict = field(default_factory=dict)
    proofs: list = field(default_factory=list)
    stories: list = field(default_factory=list)
    families: list = field(default_factory=list)
    years: dict = field(default_factory=dict)          # skill id -> years on your record
    field_years: float = 0.0                           # years in your field, for "N years of security experience"
    field_label: str = "your field"
    field_rx: re.Pattern | None = None
    total_years: float = 0.0
    years_rules: list = field(default_factory=list)    # [{rx, skill, area, cap}] checked before anything else
    field_ok: re.Pattern | None = None                 # degree fields your degrees stand in for
    keyword_skip: set = field(default_factory=set)
    plan: list = field(default_factory=list)
    reviewed: bool = True


_BROAD_AREA = re.compile(r"\b(engineering|technical|technology|software|it|consulting|enterprise)\b", re.I)
_ALTERNATIVES = re.compile(r"\b(or|such as|e\.g\.?|for example|one of|any of|similar|equivalent|etc)\b", re.I)
_FIELD_SPECIFIC = re.compile(r"degree in (?!a |an |the )([a-z ,/&-]{4,80})", re.I)


def load_kb(path: Path, profile_path: Path) -> KB:
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)
    with open(profile_path, "rb") as fh:
        prof = tomllib.load(fh)
    p = prof.get("profile", {})
    ev_years = {e["id"]: float(e.get("years", 0)) for e in prof.get("evidence", [])}
    conf = raw.get("roadmap", {})
    kb = KB(actions={a["id"]: a for a in raw.get("action", [])}, proofs=raw.get("proof", []),
            stories=raw.get("story", []),
            families=[{**f, "rx": re.compile(f["pattern"], re.I)} for f in raw.get("family", [])],
            field_years=float(p.get("field_years", 0)), field_label=p.get("field_label", "your field"),
            field_rx=re.compile(p["field_pattern"], re.I) if p.get("field_pattern") else None,
            total_years=float(p.get("total_professional_years", 0)),
            field_ok=re.compile(conf["degree_field_ok"], re.I) if conf.get("degree_field_ok") else None,
            keyword_skip=set(conf.get("keyword_skip", [])), plan=raw.get("plan", []))
    kb.skills = [{**s, "rx": re.compile(s["pattern"], re.I)} for s in raw.get("skill", [])]
    # [years_from] maps a skill to the evidence strand whose years count for it, or to a number of years.
    kb.years = {sid: float(src) if isinstance(src, (int, float)) else ev_years.get(src, 0.0)
                for sid, src in raw.get("years_from", {}).items()}
    kb.reviewed = bool(p.get("reviewed", True))
    kb.years_rules = [{**r, "rx": re.compile(r["pattern"], re.I)} for r in raw.get("years_rule", [])]
    for r in kb.years_rules:
        kb.years.setdefault(r["skill"], ev_years.get(r.get("evidence", r["skill"]), 0.0))
    return kb


# ------------------------------------------------------------------ one posting

def _years_item(unit: str, kb: KB, required: bool) -> dict | None:
    nums = []
    for m in _YEARS.finditer(unit):
        if re.search(r"\d-years?\b", m.group(0)):
            continue                                    # "a 4-year degree" describes a degree, not experience
        n = int(m.group(1)) if m.group(1) else _WORDNUM[m.group(2).lower()]
        if 1 <= n <= 20:
            nums.append(n)
    if not nums:
        return None
    asks = min(nums) if re.search(r"\bor\b", unit, re.I) and len(nums) > 1 else nums[0]
    area, has, sid = None, None, None
    rule = next((r for r in kb.years_rules if r["rx"].search(unit)), None)
    if rule:
        sid, area, has = rule["skill"], rule["area"], kb.years.get(rule["skill"], 0.0)
    else:
        # the area is whatever the posting names first after the number of years
        after = unit[_YEARS.search(unit).end():]
        window = after[:70]
        found = []
        for s in kb.skills:
            if s["kind"] in ("domain", "leadership", "tool") and s["id"] in kb.years:
                m = s["rx"].search(window)
                if m:
                    found.append((m.start(), kb.years[s["id"]], s["id"], s["label"].lower()))
        if found and _ALTERNATIVES.search(window) or len(found) > 1 and "," in window:
            # "8+ years in engineering, security architecture or applied ML" asks for any of them
            if kb.field_rx and kb.field_rx.search(window):
                found.append((99, kb.field_years, "field", kb.field_label))
            if _BROAD_AREA.search(window):
                found.append((99, kb.total_years, "general", "professional work"))
            _, has, sid, area = max(found, key=lambda f: f[1])
        elif found:
            _, has, sid, area = min(found)
        else:
            pm = re.search(r"experience\s+(?:in|with|as|of|working (?:in|with))?\s*(?:an? |the )?([^,.;()]{3,60})", after) \
                or re.match(r"\s*(?:of\s+)?(?:in\s+|with\s+)?([a-z][^,.;()]{3,60})", after)
            phrase = pm.group(1).strip() if pm else ""
            if kb.field_rx and kb.field_rx.search(phrase[:40]):
                phrase = phrase[:40]                    # "Information Security" is your field, capitals and all
            else:
                phrase = re.split(r"\s+(?=[A-Z])", phrase)[0]                   # stop at the next run-on heading
            phrase = phrase if len(phrase) <= 45 else phrase[:45].rsplit(" ", 1)[0]
            phrase = re.sub(r"^(?:or|and/or|and|of)\s+", "", phrase, flags=re.I)
            if re.match(r"(with|a|an|the|of|in)?\s*(bs|ba|b\.?s|b\.?a|hs|high school|degree|diploma|bachelor|master|associate)", phrase, re.I) \
                    or len(phrase) < 5:
                phrase = ""                             # "2 years with a BS/BA": years of work alongside a degree
            elif re.match(r"(commensurate|equivalent|relevant|related|professional|progressive|progressively|work|"
                          r"demonstrated|combination|similar|comparable|prior|previous|full[- ]time|industry|hands-on|experience|"
                          r"required|any|overall|total|post|of service)\b", phrase, re.I):
                phrase = ""                             # generic years: count all of your professional work
                if kb.field_rx and kb.field_rx.search(after[:60]):
                    area, has, sid = kb.field_label, kb.field_years, "field"
                else:
                    area, has, sid = "professional work", kb.total_years, "general"
            if phrase and not (kb.field_rx and kb.field_rx.search(phrase)):
                return {"skill": "years-unmapped", "label": f"{asks}+ years of {phrase}", "status": "partial",
                        "evidence": f"The roadmap can't match \u201c{phrase}\u201d to your record. Judge this one yourself.",
                        "required": required, "action": "", "effort": "reframe", "unit": unit[:200]}
    if area is None:
        if kb.field_rx and kb.field_rx.search(unit):
            sid, area, has = "field", kb.field_label, kb.field_years
        else:
            sid, area, has = "general", "professional work", kb.total_years
    short = asks - has
    if short <= 0.5:
        status, effort = "have", None
    elif short <= 1.5:
        status, effort = "partial", "reframe"
    elif short <= 3:
        status, effort = "missing", "medium"
    else:
        status, effort = "missing", "long"
    action = "years-short"
    if rule and status != "have":
        action = rule.get("action", "years-short")
        if rule.get("soft"):                            # leadership years: framing, not a wall
            status = "partial" if short <= rule.get("soft", 3) else "missing"
            effort = "reframe" if status == "partial" else kb.actions.get(rule.get("action_missing", ""), {}).get("effort", "long")
            if status == "missing":
                action = rule.get("action_missing", action)
    return {"skill": f"years-{sid}", "label": f"{asks}+ years of {area}", "status": status,
            "evidence": f"Your record shows about {has:g} years of {area}", "required": required,
            "action": action if status != "have" else "",
            "effort": effort, "unit": unit[:200]}


def _match_unit(unit: str, kb: KB, required: bool) -> list[dict]:
    items = []
    matched = {s["id"] for s in kb.skills if s["rx"].search(unit)}
    has_alternatives = bool(re.search(r"\bor\b", unit, re.I))
    for s in kb.skills:
        if s["id"] not in matched:
            continue
        status = s["status"]
        if s.get("or_ok") and has_alternatives and len(matched) > 1:
            continue                                    # one acceptable path among several the posting lists
        if matched & set(s.get("superseded_by", [])):
            continue                                    # a more specific skill already covers this line
        if s["kind"] == "degree" and status == "have":
            fm = _FIELD_SPECIFIC.search(unit)
            if fm and not (kb.field_ok and kb.field_ok.search(unit)):
                items.append({"skill": s["id"], "label": f"{s['label']} in {fm.group(1).strip()[:60]}",
                              "status": "partial", "evidence": s.get("evidence", ""), "required": required,
                              "action": "degree-field", "effort": "reframe", "unit": unit[:200]})
                continue
        if not required and s.get("status_if_preferred"):
            status = s["status_if_preferred"]
        action = s.get("action", "") if status in ("partial", "missing", "blocker", "sitting") else ""
        effort = kb.actions.get(action, {}).get("effort") if action else None
        if status == "blocker":
            effort = "blocker"
        items.append({"skill": s["id"], "label": s["label"], "status": status,
                      "evidence": s.get("evidence", ""), "required": required, "action": action,
                      "effort": effort, "unit": unit[:200], "kind": s["kind"]})
    # A list of tools or certifications joined by "or", "such as" or "e.g." asks for one of
    # them, not all. If you have one, the rest aren't gaps; if you have none, keep the cheapest.
    if _ALTERNATIVES.search(unit):
        pick = [i for i in items if i["kind"] in ("tool", "cert")]
        if len(pick) > 1:
            met = [i for i in pick if i["status"] in ("have", "sitting")]
            if met:
                drop = [i for i in pick if i not in met]
            else:
                best = min(pick, key=lambda i: (["partial", "missing", "blocker"].index(i["status"])
                                                if i["status"] in ("partial", "missing", "blocker") else 0,
                                                EFFORT_ORDER.index(i["effort"] or "reframe")))
                drop = [i for i in pick if i is not best]
            items = [i for i in items if i not in drop]
    return items


def _verdict(reqs: list[dict]) -> tuple[str, str]:
    n = sum(i["required"] for i in reqs)
    if not n:
        return "unclear", "No requirements list to check against"
    if n < 3 and not any(i["required"] and i["status"] == "blocker" for i in reqs):
        return "unclear", f"Only {n} requirement{'s' if n > 1 else ''} the roadmap could read"
    gaps = [i for i in reqs if i["required"] and i["status"] != "have"]
    if not gaps:
        return "apply-now", "Ready now"
    worst = max((EFFORT_ORDER.index(i["effort"] or "reframe") for i in gaps), default=0)
    eff = EFFORT_ORDER[worst]
    if eff == "blocker":
        return "not-your-road", EFFORT_LABEL["blocker"]
    if eff == "long":
        return "build-toward", "Six months or more"
    if eff == "medium":
        return "build-toward", "One to six months"
    if eff == "quick":
        return "apply-and-close", "Ready within about a month"
    return "apply-now", "Ready now, with framing"


def analyze(job: Job, kb: KB, step_up_levels: list) -> dict:
    text = (job.description or "").replace("’", "'").replace("‘", "'").replace("–", "-")
    secs = sections(text)
    req_units, duty_units = [], []
    found_req = any(k in ("required", "preferred") for k, _ in secs)
    for kind, chunk in secs:
        if kind == "stop":
            continue
        for u in units(chunk):
            if kind == "preferred":
                req_units.append((u, False))
            elif kind == "required":
                req_units.append((u, not _PREF_WORDS.search(u)))
            elif kind in ("duties", "intro"):
                if not found_req and _STRONG_REQ.search(u) and not _DUTY_VERB.match(u):
                    req_units.append((u, not _PREF_WORDS.search(u)))
                else:
                    duty_units.append(u)

    items: dict[str, dict] = {}
    unread = []
    req_units = [(u, r) for u, r in req_units if not _BOILER.match(u)]
    for u, required in req_units:
        found = _match_unit(u, kb, required)
        y = _years_item(u, kb, required)
        if y:
            ysid = y["skill"].removeprefix("years-")
            found = [f for f in found if f["skill"] != ysid] + [y]
        if not found and required and _UNREAD_CUE.search(u) and not _NOT_REQ.search(u) and len(u) < 240 \
                and len(unread) < 4:
            unread.append(u[:220])
        for it in found:
            k = it["skill"]
            prev = items.get(k)
            # keep the stricter reading: required over preferred, worse status over better
            rank = lambda x: (x["required"], ["have", "sitting", "partial", "missing", "blocker"].index(x["status"]))
            if prev is None or rank(it) > rank(prev):
                items[k] = it
    reqs = list(items.values())
    verdict, ready = _verdict(reqs)

    have = [i for i in reqs if i["status"] == "have"]
    gaps = [i for i in reqs if i["status"] != "have"]
    gaps.sort(key=lambda i: (not i["required"], -EFFORT_ORDER.index(i["effort"] or "reframe")))
    req_total = sum(i["required"] for i in reqs)
    req_met = sum(i["required"] and i["status"] == "have" for i in reqs)

    # Moves: one per action, required gaps first, cheapest first within them.
    moves, seen = [], set()
    for i in sorted(gaps, key=lambda i: (not i["required"], EFFORT_ORDER.index(i["effort"] or "reframe"))):
        a = kb.actions.get(i["action"])
        if not a or a["id"] in seen:
            if a:
                next(m for m in moves if m["id"] == a["id"])["covers"].append(i["label"])
            continue
        if not i["required"] and a["effort"] in ("long", "blocker"):
            continue
        seen.add(a["id"])
        moves.append({"id": a["id"], "covers": [i["label"]], "required": i["required"]})

    # Positioning: what this posting leans on, and your lines that answer it.
    weight = Counter()
    for i in reqs:
        weight[i["skill"]] += 2 if i["required"] else 1
    for u in duty_units:
        for s in kb.skills:
            if s["kind"] in ("domain", "leadership") and s["rx"].search(u):
                weight[s["id"]] += 1
    step_up = job.seniority in step_up_levels
    def pscore(p):
        return sum(weight[t] for t in p["tags"]) + (2 if step_up and p["level"] == "step-up" else 0)
    proofs = [n for n, p in sorted(enumerate(kb.proofs), key=lambda x: -pscore(x[1])) if pscore(p) > 0][:3]
    sscore = lambda s: sum(weight[t] for t in s["tags"])
    stories = [n for n, s in sorted(enumerate(kb.stories), key=lambda x: -sscore(x[1])) if sscore(s) > 0][:2]
    family = next((f for f in kb.families if f["rx"].search(job.title)), kb.families[-1] if kb.families else None)
    keywords = []
    for i in sorted(have + [g for g in gaps if g["status"] in ("partial", "sitting")], key=lambda i: -weight[i["skill"]]):
        s = next((s for s in kb.skills if s["id"] == i["skill"]), None)
        if not s or s["kind"] not in ("domain", "tool", "cert") or s["id"] in kb.keyword_skip:
            continue
        m = s["rx"].search(i["unit"])
        if m:
            word = (m.group(0) + re.match(r"[\w&+/-]*", i["unit"][m.end():]).group(0)).strip(" -/")
            if len(word) > 2 and word.lower() not in (k.lower() for k in keywords):
                keywords.append(word)
    logistics = []
    tm = re.search(r"(\d{1,2})\s*%\s*(?:of (?:the )?time\s*)?travel|travel (?:up to |approximately |about )?(\d{1,2})\s*%", text, re.I)
    if tm:
        logistics.append(f"Travel about {tm.group(1) or tm.group(2)}%")
    elif re.search(r"\btravel (is )?required|overnight travel|willing(ness)? to travel", text, re.I):
        logistics.append("Some travel")
    hm = re.search(r"(west coast|pacific|mountain) (hours|time)|on[- ]call|24x7|24/7|\bweekends?\b|\bevenings?\b|\bshift\b", text, re.I)
    if hm:
        logistics.append(f"Hours: mentions {hm.group(0).lower()}")
    if re.search(r"u\.?s\.? citizen(ship)?", text, re.I):
        logistics.append("U.S. citizenship required")
    cm = re.search(r"ts\s*/\s*sci|top secret|secret clearance|public trust|polygraph|security clearance", text, re.I)
    if cm:
        logistics.append(f"Clearance: mentions {cm.group(0).lower()}")
    if job.work_mode in ("onsite", "hybrid") and not job.near_home:
        logistics.append(f"{'On-site' if job.work_mode == 'onsite' else 'Hybrid'} in {job.location or 'an unstated location'}")

    labels = {s["id"]: s["label"] for s in kb.skills}
    def slim(i, unit_len):
        d = {"skill": i["skill"], "status": i["status"], "required": i["required"], "unit": i["unit"][:unit_len]}
        if i["skill"].startswith("years-") or labels.get(i["skill"]) != i["label"]:
            d["label"], d["evidence"] = i["label"], i["evidence"]
        return d
    return {
        "verdict": verdict, "ready": ready,
        "required_met": req_met, "required_total": req_total,
        "have": [slim(i, 110) for i in sorted(have, key=lambda i: (not i["required"], -weight[i["skill"]]))[:8]],
        "gaps": [slim(i, 160) | {"effort": i["effort"]} for i in gaps[:8]],
        "moves": moves[:6],
        "position": {"family_id": family["id"] if family else "", "level": job.seniority,
                     "proofs": proofs, "stories": stories, "keywords": keywords[:8]},
        "logistics": logistics,
        "unread": unread,
        "parsed": found_req,
        "_gap_actions": sorted({(i["action"], i["effort"] or "reframe") for i in gaps if i["required"] and i["action"]}),
    }


# ------------------------------------------------------------------ across all postings

def aggregate(jobs: list[Job], kb: KB, step_up_levels: list, focus_lanes: list | None = None) -> dict:
    focus = set(focus_lanes or [])
    rows = [j for j in jobs if getattr(j, "roadmap", None)]
    verdicts = Counter(j.roadmap["verdict"] for j in rows)
    step = [j for j in rows if j.seniority in step_up_levels]
    step_verdicts = Counter(j.roadmap["verdict"] for j in step)

    # Leverage: which single action, if done, moves the most postings to apply-now or apply-and-close.
    lever = defaultdict(lambda: {"jobs": 0, "step_up": 0, "unlocks": 0, "unlocks_step_up": 0, "value": 0.0,
                                 "focus_value": 0.0, "unlocks_outside": 0})
    for j in rows:
        acts = j.roadmap["_gap_actions"]
        if not acts:
            continue
        cur = VERDICT_RANK[j.roadmap["verdict"]]
        for a, eff in set(acts):
            rest = [e for (b, e) in acts if b != a]
            worst = max((EFFORT_ORDER.index(e) for e in rest), default=0)
            new = 0 if worst <= EFFORT_ORDER.index("reframe") else 1 if worst == 1 else 3 if worst == 4 else 2
            L = lever[a]
            L["jobs"] += 1
            L["step_up"] += j.seniority in step_up_levels
            if cur >= 2 and new <= 1:
                L["unlocks"] += 1
                L["unlocks_step_up"] += j.seniority in step_up_levels
                primary = {l for l, s in j.lanes.items() if s >= 1.0} or set(j.lanes)
                in_focus = not focus or bool(focus & primary)
                w = 1.5 if j.seniority in step_up_levels else 1.0
                L["value"] += (1.0 if in_focus else 0.35) * w
                L["focus_value"] += w if in_focus else 0.0
                L["unlocks_outside"] += not in_focus
    leverage = []
    for a, L in lever.items():
        act = kb.actions.get(a)
        if not act or act["effort"] == "blocker" or a == "years-short":
            continue
        leverage.append({"id": a, "title": act["title"], "effort": act["effort"], "time": act["time"],
                         "steps": act["steps"], **L})
    leverage.sort(key=lambda x: (-x["value"], EFFORT_ORDER.index(x["effort"]), -x["jobs"]))
    for x in leverage:
        x["value"], x["focus_value"] = round(x["value"], 1), round(x["focus_value"], 1)

    # Next titles: step-up postings grouped by family.
    fam = defaultdict(list)
    for j in step:
        fam[j.roadmap["position"]["family_id"]].append(j)
    families = []
    labels = {f["id"]: f for f in kb.families}
    for fid, js in fam.items():
        pays = [annualize(j.salary_max or j.salary_min, j.salary_period) for j in js if j.salary_min is not None]
        pays = [p for p in pays if p]
        families.append({
            "id": fid, "label": labels.get(fid, {}).get("label", fid), "headline": labels.get(fid, {}).get("headline", ""),
            "count": len(js), "apply_now": sum(j.roadmap["verdict"] == "apply-now" for j in js),
            "apply_and_close": sum(j.roadmap["verdict"] == "apply-and-close" for j in js),
            "median_pay": round(statistics.median(pays)) if pays else None,
            "employers": [c for c, _ in Counter(j.company for j in js).most_common(4)],
            "titles": [t for t, _ in Counter(j.title for j in sorted(js, key=lambda j: -j.fit)).most_common(4)],
        })
    families.sort(key=lambda f: (-(f["apply_now"] + f["apply_and_close"]), -f["count"]))

    # Most common gaps among step-ups, any effort.
    labels = {s["id"]: s["label"] for s in kb.skills}
    glabel = lambda g: g.get("label") or labels.get(g["skill"], g["skill"])
    gap_counts, frame_counts = Counter(), Counter()
    for j in step:
        for g in j.roadmap["gaps"]:
            if not g["required"] or g["status"] == "blocker":
                continue
            (frame_counts if g.get("effort") == "reframe" else gap_counts)[glabel(g)] += 1
    top_gaps = [{"label": k, "jobs": n} for k, n in gap_counts.most_common(10)]
    framing = [{"label": k, "jobs": n} for k, n in frame_counts.most_common(8)]

    plan = _plan(leverage, step, kb)
    ref = {"skills": {s["id"]: {"label": s["label"], "evidence": s.get("evidence", "")} for s in kb.skills},
           "actions": {a["id"]: {k: a.get(k, "") for k in ("title", "effort", "time", "steps")} for a in kb.actions.values()},
           "proofs": [p["text"] for p in kb.proofs], "stories": [{"title": s["title"], "seed": s["seed"]} for s in kb.stories],
           "families": {f["id"]: {"label": f["label"], "headline": f["headline"]} for f in kb.families},
           "step_up_levels": list(step_up_levels)}
    return {"ref": ref, "total": len(rows), "verdicts": dict(verdicts), "step_up_total": len(step),
            "step_up_verdicts": dict(step_verdicts), "families": families, "leverage": leverage[:10],
            "top_gaps": top_gaps, "framing": framing, "plan": plan, "parsed": sum(j.roadmap["parsed"] for j in rows)}


def _plan(leverage: list, step: list, kb: KB) -> list[dict]:
    """A dated plan. Fixed items come from roadmap.toml [[plan]]; the leverage
    items (the cheapest moves that open the most postings) are computed."""
    def gap_jobs(rx):
        r = re.compile(rx, re.I)
        return sum(any(r.search(g.get("label") or g["skill"]) for g in j.roadmap["gaps"]) for j in step)
    cols: dict[str, list] = {}
    order: list[str] = []
    def put(when, item):
        if when not in cols:
            cols[when] = []
            order.append(when)
        cols[when].append(item)
    for item in kb.plan:
        if item.get("unless_reviewed") and kb.reviewed:
            continue
        if item.get("if_gap") and gap_jobs(item["if_gap"]) < item.get("min_jobs", 3):
            continue
        if item.get("slot") == "quick":
            for l in [l for l in leverage if l["effort"] == "quick"][:item.get("count", 2)]:
                put(item["when"], {"title": l["title"], "why": _lever_why(l), "steps": l["steps"]})
            continue
        if item.get("slot") == "medium":
            in_focus = sorted((l for l in leverage if l["effort"] == "medium" and l["focus_value"] > 0),
                              key=lambda l: -l["focus_value"])[:item.get("count", 1)]
            for l in in_focus:
                put(item["when"], {"title": l["title"], "why": _lever_why(l), "steps": l["steps"]})
            outside = [l for l in leverage if l["unlocks_outside"] >= 5 and l not in in_focus]
            if outside:
                o = outside[0]
                put(item["when"], {"title": f"Outside your focus lanes: {o['title'][0].lower() + o['title'][1:]}",
                                   "why": f"It would open {o['unlocks_outside']} more postings, mostly outside the lanes you "
                                          f"weight highest. Worth it only if that work appeals to you.", "steps": o["steps"]})
            continue
        put(item["when"], {k: item[k] for k in ("title", "why", "steps") if k in item})
    return [{"when": w, "items": cols[w]} for w in order]


def _lever_why(l: dict) -> str:
    if l["unlocks_step_up"]:
        return (f"Closing it moves {l['unlocks_step_up']} step-up posting{'s' if l['unlocks_step_up'] != 1 else ''} "
                f"(and {l['unlocks']} in all) from 'build toward' to apply-ready, and it is a gap in {l['jobs']} today.")
    if l["unlocks"]:
        return f"Closing it moves {l['unlocks']} postings from 'build toward' to apply-ready."
    return f"It comes up as a required gap in {l['jobs']} of today's postings."
