"""Live feeds for the opportunity desk. Each has a pure parse_* function (tested
against fixtures) and a fetch_* that does the network work. Every feed here is a
published API, open data file or public timeline; terms are in SOURCES.md.
"""
from __future__ import annotations

import os
import re
import urllib.parse
from datetime import date, datetime, timedelta, timezone

from ..model import plain
from ..net import FetchError, get_json, get_text
from .model import Opportunity

# Security or AI, broadly. Used to keep generic tech feeds on topic.
SEC_AI = re.compile(r"secur|cyber|hack|infosec|bsides|owasp|privacy|forensic|threat|malware|crypto(graph)?|"
                    r"def ?con|\bai\b|artificial intelligence|machine learning|\bml\b|\bllm|genai|agentic|"
                    r"appsec|devsecops|red ?team|incident|\bsoc\b|identity|zero trust|fraud", re.I)
AI_RX = re.compile(r"\bai\b|artificial intelligence|machine learning|\bml\b|\bllms?\b|genai|agentic|agents?\b|"
                   r"neural|deep learning|language model|chatgpt|claude|gemini|copilot|deepfake", re.I)
SEC_RX = re.compile(r"secur|cyber|hack|privacy|forensic|threat|malware|breach|ransomware|phish|scam|fraud|"
                    r"vulnerab|exploit|red ?team|incident|surveillance|crypt", re.I)
DFIR_RX = re.compile(r"forensic|incident response|\bdfir\b|ransomware|breach", re.I)
POLICY_RX = re.compile(r"policy|governance|regulat|law|ethic|accountab|standard", re.I)
US_STATES = (r"Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|"
             r"Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|"
             r"Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|"
             r"North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|"
             r"Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|District of Columbia")
US_MARK = re.compile(rf"\b(USA|U\.S\.A?\.?|United States|US|{US_STATES})\b|,\s*(A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|"
                     r"M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])\b")
ONLINE = re.compile(r"\b(online|virtual|remote|zoom|hybrid)\b", re.I)


def tags_for(text: str) -> list[str]:
    t = []
    if AI_RX.search(text):
        t.append("ai")
    if SEC_RX.search(text):
        t.append("security")
    if DFIR_RX.search(text):
        t.append("dfir")
    if POLICY_RX.search(text):
        t.append("policy")
    if re.search(r"indianapolis|indiana\b|\bindy\b", text, re.I):
        t.append("local")
    return t


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _iso_date(s) -> str:
    s = str(s or "").strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def place_ok(location: str, online: bool = False) -> bool:
    """US, Canada (a drive or short hop) or online."""
    loc = location or ""
    return online or bool(ONLINE.search(loc) or US_MARK.search(loc) or re.search(r"\bCanada\b", loc))


# ------------------------------------------------------------------ sec-deadlines (academic security)
# https://github.com/sec-deadlines/sec-deadlines.github.io  _data/conferences.yml

def parse_sec_deadlines(rows: list, today: str) -> list[Opportunity]:
    out = []
    for c in rows or []:
        dls = c.get("deadline") or []
        if isinstance(dls, str):
            dls = [dls]
        future = sorted(d for d in (_iso_date(x) for x in dls) if d and d >= today)
        if not future:
            continue
        tags_raw = [str(t) for t in (c.get("tags") or [])]
        if not {"SEC", "PRIV", "CRYPTO"} & set(tags_raw):
            continue                                 # software-engineering and other venues in the same file
        tier = 1 if "TOP4" in tags_raw else (2 if {"ASTAR", "CORE-A"} & set(tags_raw) else 3)
        name = f"{c.get('name', '')} {c.get('year', '')}".strip()
        text = f"{c.get('name', '')} {c.get('description', '')}"
        t = sorted(set(["security"] + tags_for(text)))
        out.append(Opportunity(
            kind="call", title=f"{name}: {c.get('description', '')}".strip(": "), host=c.get("description", ""),
            url=c.get("link", ""), source="sec-deadlines", location=c.get("place", ""),
            deadline=future[0], deadline_note=("Paper deadline (AoE)" + (f"; {c['comment']}" if c.get("comment") else "")),
            starts="", summary=f"Academic security venue. Event: {c.get('date', '')}, {c.get('place', '')}.",
            action="Submit a full paper; abstract registration usually closes a week earlier.",
            attribution="sec-deadlines.github.io", tier=tier, credit="paper", reach=2, effort="months", tags=t))
    return out


def fetch_sec_deadlines(cfg: dict) -> list[Opportunity]:
    import yaml
    text = get_text("https://raw.githubusercontent.com/sec-deadlines/sec-deadlines.github.io/master/_data/conferences.yml")
    return parse_sec_deadlines(yaml.safe_load(text.replace("\t", " ")), _today())


# ------------------------------------------------------------------ ai-deadlines (Hugging Face)

AI_VENUES = re.compile(r"^(AAAI|IJCAI|NeurIPS|ICML|ICLR|ACL|EMNLP|NAACL|COLM|FAccT|AIES|SaTML|CHI|CSCW|KDD|HICSS|WWW)\b", re.I)
AI_TOP = re.compile(r"^(NeurIPS|ICML|ICLR|ACL|AAAI|FAccT|AIES|CHI|KDD)\b", re.I)


def parse_ai_deadlines(rows: list, today: str) -> list[Opportunity]:
    out = []
    for c in rows or []:
        title = c.get("title", "")
        text = f"{title} {c.get('full_name', '')} {' '.join(c.get('tags') or [])}"
        if not (AI_VENUES.search(title) or re.search(r"secur|safety|trust|privacy|ethic|fair|govern", text, re.I)):
            continue
        dls = [d for d in (c.get("deadlines") or []) if d.get("type") in ("abstract", "paper", "submission")]
        future = sorted((_iso_date(d.get("date")), d.get("label", "")) for d in dls if _iso_date(d.get("date")) >= today)
        if not future:
            continue
        place = ", ".join(x for x in (c.get("city"), c.get("country")) if x)
        out.append(Opportunity(
            kind="call", title=f"{title} {c.get('year', '')}: {c.get('full_name', '')}".strip(), host=c.get("full_name", ""),
            url=c.get("link", ""), source="ai-deadlines", location=place, deadline=future[0][0],
            deadline_note=f"{future[0][1]} (AoE)", starts=_iso_date(c.get("start")), ends=_iso_date(c.get("end")),
            summary=plain(c.get("note") or "", 300), action="Submit a paper or position paper; check the workshop list too.",
            attribution="huggingface/ai-deadlines", tier=1 if AI_TOP.search(title) else 2, credit="paper", reach=2,
            effort="months", tags=sorted(set(["ai"] + tags_for(text)))))
    return out


def fetch_ai_deadlines(cfg: dict) -> list[Opportunity]:
    import yaml
    listing = get_json("https://api.github.com/repos/huggingface/ai-deadlines/contents/src/data/conferences")
    rows = []
    wanted = re.compile(r"^(aaai|ijcai|neurips|icml|iclr|acl|emnlp|naacl|colm|facct|aies|satml|chi|cscw|kdd|hicss|www)\.yml$")
    for f in listing:
        if wanted.match(f.get("name", "")):
            rows += yaml.safe_load(get_text(f["download_url"])) or []
    return parse_ai_deadlines(rows, _today())


# ------------------------------------------------------------------ confs.tech (tech-conferences/conference-data)

def parse_confs_tech(rows: list, topic: str, today: str) -> list[Opportunity]:
    out = []
    for c in rows or []:
        end = _iso_date(c.get("cfpEndDate"))
        if not end or end < today or not c.get("cfpUrl"):
            continue
        name = c.get("name", "")
        if topic != "security" and not SEC_AI.search(name):
            continue
        loc = ", ".join(x for x in (c.get("city"), c.get("country")) if x) or ("Online" if c.get("online") else "")
        if not place_ok(loc, bool(c.get("online"))):
            continue
        t = tags_for(name) or (["security"] if topic == "security" else [])
        if topic == "security" and "security" not in t:
            t.append("security")
        local = bool(re.search(r"indianapolis|indiana|bloomington|fort wayne|cincinnati|louisville|chicago|columbus|dayton", loc, re.I))
        if local:
            t.append("local")
        out.append(Opportunity(
            kind="call", title=f"{name}: call for speakers", host=name, url=c["cfpUrl"], source="confs.tech",
            location=loc, mode="remote" if c.get("online") else "in person", deadline=end, deadline_note="CFP closes",
            starts=_iso_date(c.get("startDate")), ends=_iso_date(c.get("endDate")),
            summary=f"Conference {c.get('startDate', '')} in {loc}. Site: {c.get('url', '')}",
            action="Submit a talk abstract.", attribution="confs.tech", tier=2 if re.search(r"owasp|appsec|sans|isc2|rsa|first", name, re.I) else 3,
            credit="talk", reach=2, effort="days", tags=sorted(set(t))))
    return out


def fetch_confs_tech(cfg: dict) -> list[Opportunity]:
    out = []
    y = datetime.now(timezone.utc).year
    for year in (y, y + 1):
        for topic in ("security", "data", "general", "devops"):
            try:
                rows = get_json(f"https://raw.githubusercontent.com/tech-conferences/conference-data/main/conferences/{year}/{topic}.json")
            except FetchError:
                continue
            out += parse_confs_tech(rows, topic, _today())
    return out


# ------------------------------------------------------------------ developers.events (scraly/developers-conferences-agenda)

def parse_dev_events(rows: list, today: str) -> list[Opportunity]:
    out = []
    t0 = datetime.fromisoformat(today).replace(tzinfo=timezone.utc).timestamp() * 1000
    for r in rows or []:
        conf = r.get("conf") or {}
        name = conf.get("name", "")
        if not SEC_AI.search(name) or not r.get("untilDate") or r["untilDate"] < t0:
            continue
        loc = conf.get("location", "")
        if not place_ok(loc):
            continue
        dates = conf.get("date") or []
        start = datetime.fromtimestamp(dates[0] / 1000, tz=timezone.utc).date().isoformat() if dates else ""
        t = tags_for(name)
        if re.search(r"indianapolis|indiana|bloomington", loc, re.I):
            t.append("local")
        out.append(Opportunity(
            kind="call", title=f"{name}: call for papers", host=name, url=r.get("link") or conf.get("hyperlink", ""),
            source="developers.events", location=loc, mode="in person",
            deadline=datetime.fromtimestamp(r["untilDate"] / 1000, tz=timezone.utc).date().isoformat(),
            deadline_note="CFP closes", starts=start, summary=f"Event site: {conf.get('hyperlink', '')}",
            action="Submit a talk abstract.", attribution="developers.events", tier=3, credit="talk", reach=2,
            effort="days", tags=sorted(set(t))))
    return out


def fetch_dev_events(cfg: dict) -> list[Opportunity]:
    return parse_dev_events(get_json("https://developers.events/all-cfps.json"), _today())


# ------------------------------------------------------------------ CTFtime (competitions)
# Terms: for data analysis and apps, not CTFtime clones. We show a short, filtered list.

def parse_ctftime(rows: list, min_weight: float, limit: int) -> list[Opportunity]:
    out = []
    for e in sorted(rows or [], key=lambda e: -float(e.get("weight") or 0)):
        if e.get("onsite") or (e.get("restrictions") or "Open") != "Open":
            continue
        if float(e.get("weight") or 0) < min_weight:
            continue
        start = _iso_date(e.get("start"))
        out.append(Opportunity(
            kind="competition", title=f"{e.get('title', '')} ({e.get('format', 'CTF')})",
            host=", ".join(o.get("name", "") for o in e.get("organizers") or []) or "CTFtime",
            url=e.get("url") or e.get("ctftime_url", ""), source="ctftime", location="Online", mode="remote",
            deadline=start, deadline_note="Starts (register before)", starts=start, ends=_iso_date(e.get("finish")),
            summary=f"CTFtime weight {e.get('weight')}. {plain(e.get('description') or '', 220)}",
            action="Enter solo or with a team; publish a write-up afterwards.",
            attribution=f"CTFtime ({e.get('ctftime_url', '')})", tier=2 if float(e.get("weight") or 0) >= 50 else 3,
            credit="ranking", reach=1, effort="days", tags=["security"]))
    return out[:limit]


def fetch_ctftime(cfg: dict) -> list[Opportunity]:
    now = int(datetime.now(timezone.utc).timestamp())
    rows = get_json("https://ctftime.org/api/v1/events/", {"limit": 100, "start": now, "finish": now + 60 * 86400})
    c = cfg["ops"]
    return parse_ctftime(rows, c.get("ctftime_min_weight", 20), c.get("ctftime_limit", 15))


# ------------------------------------------------------------------ Grants.gov (individuals)

def parse_grants_gov(payload: dict) -> list[Opportunity]:
    out = []
    data = payload.get("data") or payload
    for r in data.get("oppHits") or []:
        close = r.get("closeDate") or ""
        try:
            close = datetime.strptime(close, "%m/%d/%Y").date().isoformat() if close else ""
        except ValueError:
            close = ""
        title = plain(r.get("title"))
        out.append(Opportunity(
            kind="grant", title=title, host=r.get("agency") or r.get("agencyName") or r.get("agencyCode", ""),
            url=f"https://www.grants.gov/search-results-detail/{r.get('id')}", source="grantsgov",
            location="United States", mode="remote", deadline=close,
            deadline_note="Application closes" if close else "Forecast; closing date not set",
            eligibility="Open to individuals", summary=f"Federal opportunity {r.get('number', '')}".strip(),
            action="Read the notice of funding opportunity; register in SAM.gov and Grants.gov early.",
            attribution="Grants.gov", tier=2, credit="grant", reach=1, effort="weeks", tags=tags_for(title)))
    return out


def fetch_grants_gov(cfg: dict) -> list[Opportunity]:
    out: list[Opportunity] = []
    for term in cfg["ops"]["grant_terms"]:
        payload = get_json("https://api.grants.gov/v1/api/search2",
                           body={"keyword": term, "oppStatuses": "forecasted|posted", "eligibilities": "21", "rows": 50})
        out += [o for o in parse_grants_gov(payload) if SEC_AI.search(o.title)]
    return out


# ------------------------------------------------------------------ Federal Register (open comment periods)

FR_TOPIC = re.compile(r"artificial intelligence|\bAI\b|machine learning|cyber|information security|cryptograph|"
                      r"post-quantum|critical infrastructure|incident report|privacy|data broker|algorithm", re.I)


FR_NOISE = re.compile(r"information collection|paperwork reduction|privacy act of 1974|system of records|matching program|"
                      r"sunshine act|meeting notice|charter renewal", re.I)


def parse_federal_register(payload: dict, today: str) -> list[Opportunity]:
    out = []
    for d in payload.get("results") or []:
        close = _iso_date(d.get("comments_close_on"))
        if not close or close < today:
            continue
        text = f"{d.get('title', '')} {d.get('abstract') or ''}"
        if FR_NOISE.search(d.get("title", "")):
            continue
        if not FR_TOPIC.search(d.get("title", "")) and len(FR_TOPIC.findall(d.get("abstract") or "")) < 2:
            continue
        agencies = ", ".join(a.get("name", "") for a in d.get("agencies") or [] if a.get("name"))
        big = re.search(r"Commerce|National Institute of Standards|Homeland Security|Cybersecurity and Infrastructure|"
                        r"Securities and Exchange|Federal Trade|Management and Budget|Defense|Health and Human", agencies)
        out.append(Opportunity(
            kind="comment", title=plain(d.get("title")), host=agencies, url=d.get("html_url", ""),
            source="federalregister", location="United States", mode="remote", deadline=close,
            deadline_note=f"Comments close ({d.get('type', '')})",
            summary=plain(d.get("abstract") or "", 420),
            action=("File a comment on Regulations.gov" if d.get("regulations_dot_gov_url") else "File a comment as the notice directs")
                   + "; signed comments are public and citable.",
            attribution="FederalRegister.gov", tier=1 if big else 2, credit="public record", reach=2, effort="days",
            tags=sorted(set(tags_for(text) + ["policy"]))))
    return out


def fetch_federal_register(cfg: dict) -> list[Opportunity]:
    out: list[Opportunity] = []
    fields = ["title", "abstract", "comments_close_on", "html_url", "agencies", "type", "regulations_dot_gov_url",
              "document_number"]
    seen = set()
    for term in cfg["ops"]["comment_terms"]:
        params = [("conditions[term]", term), ("conditions[comment_date][gte]", _today()), ("per_page", 100),
                  ("order", "newest")] + [("fields[]", f) for f in fields]
        payload = get_json("https://www.federalregister.gov/api/v1/documents.json?" + urllib.parse.urlencode(params))
        for o in parse_federal_register(payload, _today()):
            if o.url not in seen:
                seen.add(o.url)
                out.append(o)
    return out


# ------------------------------------------------------------------ GitHub advisories in the AI stack (research leads)

def parse_advisories(rows: list, package: str, since: str) -> list[Opportunity]:
    out = []
    for a in rows or []:
        pub = _iso_date(a.get("published_at"))
        if not pub or pub < since or a.get("withdrawn_at"):
            continue
        sev = (a.get("severity") or "").lower()
        if sev not in ("high", "critical", "medium"):
            continue
        cve = a.get("cve_id") or a.get("ghsa_id")
        out.append(Opportunity(
            kind="lead", title=f"{package}: {plain(a.get('summary'), 160)}", host=f"{package} · {cve} · {sev}",
            url=a.get("html_url", ""), source="github-advisories", location="Online", mode="remote",
            deadline_note=f"Published {pub}", starts=pub,
            summary=plain(a.get("description") or "", 360),
            action="Variant-hunt the same bug class in sibling projects; write up the root cause and the fix.",
            attribution="GitHub Advisory Database (CC BY 4.0)", tier=3, credit="cve", reach=1, effort="days",
            tags=["ai", "security"]))
    return out


def fetch_advisories(cfg: dict) -> list[Opportunity]:
    since = (datetime.now(timezone.utc).date() - timedelta(days=cfg["ops"].get("advisory_days", 45))).isoformat()
    out: list[Opportunity] = []
    for eco, pkg in (tuple(x.split(":", 1)) for x in cfg["ops"]["ai_packages"]):
        rows = get_json("https://api.github.com/advisories",
                        {"ecosystem": eco, "affects": pkg, "type": "reviewed", "per_page": 30, "sort": "published"})
        out += parse_advisories(rows, pkg, since)
    return out


# ------------------------------------------------------------------ help-wanted issues in AI-security and DFIR tools

def parse_issues(rows: list, repo: str, label: str, meta: dict) -> list[Opportunity]:
    out = []
    for i in rows or []:
        if "pull_request" in i:
            continue
        out.append(Opportunity(
            kind="contribute", title=f"{repo}: {plain(i.get('title'), 140)}", host=meta.get("name") or repo,
            url=i.get("html_url", ""), source="github-issues", location="Online", mode="remote",
            deadline_note=f"Open issue · {label}", starts=_iso_date(i.get("created_at")),
            summary=plain(i.get("body") or "", 300),
            action="Comment to claim it, then open a pull request; merged work lists you as a contributor.",
            attribution="GitHub", tier=meta.get("tier", 3), credit="named credit", reach=1, effort="days",
            tags=meta.get("tags", ["security"])))
    return out


def fetch_issues(cfg: dict) -> list[Opportunity]:
    out: list[Opportunity] = []
    seen = set()
    for r in cfg["ops"]["contribute_repos"]:
        for label in ("help wanted", "good first issue"):
            try:
                rows = get_json(f"https://api.github.com/repos/{r['repo']}/issues",
                                {"labels": label, "state": "open", "per_page": 100, "sort": "updated"})
            except FetchError:
                continue
            for o in parse_issues(rows, r["repo"], label, r):
                if o.url not in seen:
                    seen.add(o.url)
                    out.append(o)
    return out


# ------------------------------------------------------------------ journalist requests (public timelines)

PRESS_TOPIC = re.compile(r"cyber|secur|hack|breach|ransomware|scam|fraud|phish|privacy|data|\bai\b|artificial intelligence|"
                         r"chatgpt|claude|gemini|copilot|llm|deepfake|algorithm|surveillance|password|identity theft|"
                         r"tech|software|crypto|online safety|misinformation|bot|robot|automation", re.I)
PRESS_SKIP = re.compile(r"\b(paid|sponsored|guest post|link insertion|backlink|dofollow)\b", re.I)
_MD = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})\b", re.I)


def press_deadline(text: str, posted: str) -> tuple[str, str]:
    """A month-day in the text near 'deadline'/'by'/'due', else posted + 5 days."""
    m = re.search(r"(deadline|due|by|before|until|needed)\W{1,4}([^.\n]{0,40})", text, re.I)
    if m:
        d = _MD.search(m.group(2))
        if d:
            try:
                base = date.fromisoformat(posted[:10])
                cand = datetime.strptime(f"{d.group(1)[:3]} {d.group(2)} {base.year}", "%b %d %Y").date()
                if cand < base - timedelta(days=2):
                    cand = cand.replace(year=base.year + 1)
                return cand.isoformat(), f"Deadline in post: {d.group(0)}"
            except ValueError:
                pass
        if re.search(r"\b(asap|today|tonight|urgent)\b", m.group(0), re.I):
            return posted[:10], "ASAP"
    fallback = (date.fromisoformat(posted[:10]) + timedelta(days=5)).isoformat()
    return fallback, "No deadline stated; most requests close within a few days"


def _press(text: str, url: str, who: str, posted: str, source: str, attribution: str, today: str, max_age: int) -> Opportunity | None:
    if not posted or posted[:10] < (date.fromisoformat(today) - timedelta(days=max_age)).isoformat():
        return None
    if not PRESS_TOPIC.search(text) or PRESS_SKIP.search(text):
        return None
    dl, note = press_deadline(text, posted)
    if dl < today:
        return None
    t = tags_for(text)
    return Opportunity(
        kind="press", title=text[:150] + ("…" if len(text) > 150 else ""), host=who, url=url, source=source,
        location="Online", mode="remote", deadline=dl, deadline_note=note, starts=posted[:10], summary=text[:700],
        action="Reply fast with two or three quotable sentences, your title and a link; offer a call.",
        attribution=attribution, tier=2, credit="quote", reach=3, effort="hours", tags=t)


def parse_mastodon(rows: list, instance: str, today: str, max_age: int = 7) -> list[Opportunity]:
    out = []
    for s in rows or []:
        if s.get("reblog"):
            continue
        acct = s.get("account") or {}
        text = plain(s.get("content"), 1200)
        who = f"{acct.get('display_name') or acct.get('username', '')} (@{acct.get('acct', '')})"
        o = _press(text, s.get("url") or s.get("uri", ""), who, s.get("created_at", ""), "mastodon",
                   f"#journorequest on {instance}", today, max_age)
        if o:
            out.append(o)
    return out


def fetch_mastodon(cfg: dict) -> list[Opportunity]:
    out, seen, errors, ok = [], set(), [], 0
    for inst in cfg["press"]["mastodon_instances"]:
        for tag in cfg["press"]["hashtags"]:
            try:
                rows = get_json(f"https://{inst}/api/v1/timelines/tag/{tag}", {"limit": 40})
                ok += 1
            except FetchError as e:
                errors.append(str(e))
                continue
            for o in parse_mastodon(rows, inst, _today()):
                if o.url not in seen:
                    seen.add(o.url)
                    out.append(o)
    if not ok and errors:
        raise FetchError(f"mastodon: every timeline failed ({errors[0]})")
    return out


def parse_bluesky(payload: dict, today: str, max_age: int = 7) -> list[Opportunity]:
    out = []
    for p in payload.get("posts") or []:
        rec = p.get("record") or {}
        author = p.get("author") or {}
        handle = author.get("handle", "")
        rkey = (p.get("uri") or "").rsplit("/", 1)[-1]
        url = f"https://bsky.app/profile/{handle}/post/{rkey}"
        who = f"{author.get('displayName') or handle} (@{handle})"
        o = _press(rec.get("text", ""), url, who, rec.get("createdAt", ""), "bluesky", "#journorequest on Bluesky", today, max_age)
        if o:
            out.append(o)
    return out


def fetch_bluesky(cfg: dict) -> list[Opportunity]:
    handle, pw = os.environ.get("BSKY_HANDLE"), os.environ.get("BSKY_APP_PASSWORD")
    if not (handle and pw):
        raise FetchError("bluesky: set BSKY_HANDLE and BSKY_APP_PASSWORD (an app password, not your login)")
    sess = get_json("https://bsky.social/xrpc/com.atproto.server.createSession", body={"identifier": handle, "password": pw})
    hdr = {"Authorization": f"Bearer {sess['accessJwt']}"}
    since = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out, seen = [], set()
    for tag in cfg["press"]["hashtags"]:
        cursor = None
        for _ in range(10):                           # follow the cursor through the last 7 days
            params = {"q": f"#{tag}", "sort": "latest", "limit": 100, "since": since}
            if cursor:
                params["cursor"] = cursor
            payload = get_json("https://bsky.social/xrpc/app.bsky.feed.searchPosts", params, hdr)
            for o in parse_bluesky(payload, _today()):
                if o.url not in seen:
                    seen.add(o.url)
                    out.append(o)
            cursor = payload.get("cursor")
            if not cursor or not payload.get("posts"):
                break
    return out


SOURCES = {
    "sec-deadlines": fetch_sec_deadlines, "ai-deadlines": fetch_ai_deadlines, "confs.tech": fetch_confs_tech,
    "developers.events": fetch_dev_events, "ctftime": fetch_ctftime, "grantsgov": fetch_grants_gov,
    "federalregister": fetch_federal_register, "github-advisories": fetch_advisories, "github-issues": fetch_issues,
    "mastodon": fetch_mastodon, "bluesky": fetch_bluesky,
}
