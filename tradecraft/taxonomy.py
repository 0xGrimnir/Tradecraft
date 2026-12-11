"""Job taxonomy: which postings belong on Tradecraft, and in which lane.

Plain data so it can be read and argued with. A job is kept only if it lands in
at least one lane from its title (or a matching federal series) and trips no
exclusion. Description-only hits add lanes but never admit a job.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Lane:
    id: str
    label: str
    family: str                        # "security" | "ai"
    weight: float                      # how close the lane sits to Tyler's work
    title: re.Pattern
    body: re.Pattern | None = None
    usajobs_series: tuple[str, ...] = field(default_factory=tuple)


def _rx(*parts: str) -> re.Pattern:
    return re.compile("|".join(parts), re.I)


LANES: tuple[Lane, ...] = (
    Lane("ai-security", "AI security", "ai", 1.0,
         _rx(r"\bai security\b", r"\bml security\b", r"\bllm security\b", r"security of ai", r"ai red[- ]?team",
             r"adversarial (ml|machine learning|ai)", r"\bai safety\b", r"model security", r"\bai (threat|risk) (research|analyst|engineer)",
             r"agent(ic)? security", r"prompt injection", r"\bgenai security\b", r"\bai (trust|integrity)\b",
             r"security.{0,30}\b(ai|ml|llm|genai|agents?)\b", r"\b(ai|ml|llm|genai|agentic)\b.{0,30}security"),
         _rx(r"\bllm\b", r"prompt injection", r"jailbreak", r"model (weights|evaluation)", r"\bred[- ]?team(ing)? (ai|models)",
             r"\bai (agents?|systems?) security", r"owasp (top 10 for llm|genai)", r"mitre atlas")),
    Lane("dfir", "DFIR & incident response", "security", 1.0,
         _rx(r"\bdfir\b", r"incident respon", r"\bforensic", r"\bir (lead|manager|consultant|analyst|engineer)\b",
             r"breach respon", r"compromise assessment", r"threat hunt", r"\bcsirt\b", r"\bcert\b.{0,20}(lead|manager)",
             r"\bmalware (analyst|researcher|reverse)", r"reverse engineer"),
         _rx(r"incident response", r"digital forensics", r"\bdfir\b", r"memory forensics", r"\bvelociraptor\b",
             r"business email compromise", r"ransomware (response|negotiation)"),
         ),
    Lane("detection", "Detection & security operations", "security", 0.9,
         _rx(r"detection (engineer|engineering|and response|& response)", r"\bsoc\b", r"security operations",
             r"\bmdr\b", r"\bedr\b", r"\bxdr\b", r"\bsiem\b", r"\bsoar\b", r"security (monitoring|automation)",
             r"cyber defen[cs]e", r"blue team", r"purple team", r"sentinelone", r"crowdstrike", r"\bsecops\b"),
         _rx(r"sentinelone", r"crowdstrike", r"\bsiem\b", r"detection engineering", r"\bmssp\b", r"\bmdr\b")),
    Lane("intel", "Threat intelligence & research", "security", 0.9,
         _rx(r"threat (intel|intelligence|research|researcher|analyst)", r"\bcti\b", r"intelligence analyst",
             r"security research(er)?", r"vulnerability research", r"adversary (research|emulation)", r"\bosint\b",
             r"cyber (intelligence|threat)"),
         _rx(r"threat intelligence", r"\bcti\b", r"threat actor", r"\bmitre att&ck\b"),
         usajobs_series=("0132",)),
    Lane("ai-governance", "AI governance, risk & policy", "ai", 0.9,
         _rx(r"ai governance", r"responsible ai", r"\bai (risk|policy|ethics|assurance|compliance|audit|trust)\b",
             r"\btrustworthy ai\b", r"\bai (standards|regulation|regulatory)\b", r"model risk", r"chief ai officer",
             r"\bcaio\b", r"\bai (strategy|transformation|enablement|adoption) (lead|director|head|manager)"),
         _rx(r"nist ai rmf", r"iso/?iec 42001", r"eu ai act", r"ai governance", r"responsible ai")),
    Lane("offensive", "Offensive security", "security", 0.75,
         _rx(r"red team", r"penetration test", r"\bpentest", r"offensive security", r"ethical hack",
             r"exploit (dev|developer|development)", r"\bappsec\b.{0,15}(pentest|red)"),
         _rx(r"red team(ing)?", r"penetration testing", r"\boscp\b")),
    Lane("leadership", "Security leadership & architecture", "security", 0.8,
         _rx(r"\bciso\b", r"\bvciso\b", r"chief (information )?security officer", r"head of (security|cyber)",
             r"(security|cyber(security)?) (director|manager|lead|architect|program manager|strategist|advisor|consultant|engineer)",
             r"director,? (of )?(security|cyber|information security)", r"information security", r"cyber ?security",
             r"security (engineering|architecture|program)", r"(cloud|product|application) security", r"\bgrc\b",
             r"security risk", r"\bsecurity\b.{0,10}\b(principal|staff)\b"),
         _rx(r"\bnist csf\b", r"\biso 27001\b", r"\bsoc 2\b", r"security program"),
         usajobs_series=("2210", "0080")),
    Lane("applied-ai", "Applied AI & AI engineering", "ai", 0.65,
         _rx(r"\bai (engineer|architect|lead|strategist|solutions|specialist|consultant|advisor|evangelist|researcher|scientist)\b",
             r"generative ai", r"\bgenai\b", r"\bllm (engineer|ops|applications?)\b", r"\bagent(ic)? (engineer|systems|ai)\b",
             r"applied (ai|ml)", r"machine learning engineer", r"\bmlops\b", r"\bai\b.{0,12}\b(enablement|automation|platform)\b",
             r"forward deployed engineer.{0,20}\bai\b", r"\bai\b.{0,20}forward deployed"),
         _rx(r"\blarge language models?\b", r"\bllms?\b", r"\bagents?\b.{0,30}\b(build|design|deploy)", r"\brag\b"),
         usajobs_series=("1550",)),
)

LANE_BY_ID = {lane.id: lane for lane in LANES}

# What the site shows as the codebook: a three-letter code, a definition, and
# inclusion/exclusion rules written to match the patterns above.
CODEBOOK = {
    "ai-security": ("AIS", "Securing AI systems and using security craft on models, agents and the pipelines around them.",
                    "Title names AI, ML, LLM or GenAI security, AI red teaming, adversarial ML, model or agent security, or prompt injection.",
                    "Generic security roles that only mention AI tooling in the description."),
    "dfir": ("IR", "Incident response, digital forensics, threat hunting and malware analysis.",
             "Title names DFIR, incident response, forensics, threat hunting, CSIRT, compromise assessment, malware analysis or reverse engineering.",
             "Physical security and fraud-only investigations."),
    "detection": ("DET", "Detection engineering and the security operations that run on it.",
                  "Title names detection engineering, SOC, security operations, MDR, EDR, XDR, SIEM, SOAR, blue or purple team.",
                  "Tier 1 and 2 SOC seats (filtered by level)."),
    "intel": ("CTI", "Threat intelligence and security research.",
              "Title names threat intelligence or research, CTI, security or vulnerability research, adversary research or OSINT.",
              "Business and market intelligence."),
    "ai-governance": ("GOV", "Governing AI: risk, policy, assurance, compliance and the executive seats that own it.",
                      "Title names AI governance, responsible AI, AI risk, policy, ethics, assurance, compliance or audit, model risk, or a Chief AI Officer.",
                      "Data governance roles with no AI remit."),
    "offensive": ("OFF", "Red teaming and penetration testing.",
                  "Title names red team, penetration testing, offensive security, ethical hacking or exploit development.",
                  "Nothing beyond the global exclusions."),
    "leadership": ("LDR", "Security leadership, architecture, engineering and program roles.",
                   "Title names a CISO or vCISO, head or director of security, a security architect, engineer, manager or program role, or information or cyber security.",
                   "Physical and loss-prevention security; security guards and officers."),
    "applied-ai": ("AIE", "Building with AI: AI engineering, agents, GenAI and applied ML.",
                   "Title names an AI engineer, architect, strategist or researcher, generative AI, LLM engineering, agentic systems, applied AI or ML engineering.",
                   "AI sales, annotation and data-labelling gigs (those live under Paid expert work)."),
}


def codebook() -> list[dict]:
    return [{"id": lane.id, "code": CODEBOOK[lane.id][0], "label": lane.label, "family": lane.family,
             "weight": lane.weight, "definition": CODEBOOK[lane.id][1], "include": CODEBOOK[lane.id][2],
             "exclude": CODEBOOK[lane.id][3], "series": list(lane.usajobs_series)} for lane in LANES]


# Titles outside the brief even when a lane keyword hits.
EXCLUDE_TITLE = _rx(
    r"\b(security (officer|guard)|guard|loss prevention|armed|unarmed|patrol|bodyguard|executive protection)\b",
    r"\b(sales|account executive|account manager|business development|bdr|sdr|partner manager|channel|"
    r"customer success|recruiter|recruiting|talent|marketing|copywriter|content writer|social media)\b",
    r"\b(data (annotator|labell?er)|ai trainer|ai tutor|annotation|rater|evaluator)\b",
    r"\b(teacher|instructor|professor|lecturer|tutor)\b",
    r"\b(product manager|product marketing|product designer|ux designer|graphic designer)\b",
    r"\b(nurse|physician|pharmac|therap|clinic)\w*\b",
    r"\b(intern|internship|apprentice|co-?op)\b",
    r"\bcommission only\b",
)

# Staffing intermediaries. Kept, flagged, the toggle decides.
STAFFING_FIRMS = _rx(
    r"robert half", r"insight global", r"teksystems", r"kforce", r"aerotek", r"actalent", r"randstad",
    r"adecco", r"kelly (services)?", r"manpower", r"experis", r"apex systems", r"vaco", r"beacon hill",
    r"\bhays\b", r"cynet", r"tandym", r"cybercoders", r"collabera", r"judge group", r"\byoh\b", r"lancesoft",
    r"pyramid consulting", r"mindlance", r"diverse lynx", r"system one", r"akkodis", r"russell tobin",
    r"bcforward", r"sunrise systems", r"genuine talent", r"aston carter", r"rose international",
    r"spectraforce", r"net2source", r"jobot", r"lifelancer", r"motion recruitment", r"dice", r"crossover", r"turing",
)
# Marketplaces that hire practitioners to write and grade AI training data. Their
# postings are side work, not a next job: they go to the desk as paid expert work.
AI_GIG_FIRMS = _rx(r"\bmercor\b", r"alignerr", r"outlier", r"xperteez", r"data ?annotation", r"\binvisible technologies\b",
                   r"\bsurge ?ai\b", r"\bmicro1\b", r"\bturing\b", r"\bhandshake ai\b", r"\bsnorkel\b", r"\bscale ai.*(contributor|remotasks)")
COUNTRY_IN_TITLE = re.compile(r"\b(Brazil|Mexico|India|Canada|UK|United Kingdom|Germany|France|Poland|Ireland|Japan|Singapore|"
                              r"Australia|Israel|Spain|Netherlands|LATAM|EMEA|APAC|Philippines|Argentina|Colombia)\b")
STAFFING_PHRASES = _rx(r"on behalf of (our|a) client", r"our client,? a", r"\bw2 contract\b",
                       r"contract[- ]to[- ]hire", r"\bc2h\b")

# What Tyler brings. Hits raise fit, never gate.
PROFILE_TERMS = _rx(
    r"sentinelone", r"\bmssp\b", r"\bmdr\b", r"incident response", r"digital forensics", r"\bdfir\b",
    r"threat intelligence", r"threat hunting", r"\bedr\b", r"business email compromise", r"\bbec\b",
    r"microsoft 365", r"\bm365\b", r"entra", r"\bpython\b", r"powershell", r"\bllms?\b", r"prompt injection",
    r"\bagents?\b", r"\bmcp\b", r"ai governance", r"nist ai rmf", r"mentor", r"\bph\.?d\b", r"physics",
    r"post[- ]quantum", r"\bpqc\b", r"policy", r"board", r"executive", r"research",
)

# Words that mark AI work and security work; a job hitting one of each in the
# title gets the AI x Security mark even if only one lane matched.
AI_WORDS = re.compile(r"\b(ai|ml|llm|genai|machine learning|artificial intelligence|agentic|agents?|model)\b", re.I)
SEC_WORDS = re.compile(r"\b(security|secure|cyber|threat|red team|forensic|incident|detection|adversar|vulnerab|soc)\w*", re.I)

INDY_METRO = {
    "indianapolis", "carmel", "fishers", "noblesville", "westfield", "zionsville", "greenwood", "plainfield",
    "avon", "brownsburg", "lawrence", "speedway", "beech grove", "franklin", "greenfield", "mccordsville",
    "mooresville", "lebanon", "whitestown", "anderson", "shelbyville", "martinsville", "danville", "new palestine",
}

ALL_USAJOBS_SERIES = sorted({s for lane in LANES for s in lane.usajobs_series})


def classify(title: str, body: str = "", usajobs_series: str | None = None) -> dict[str, float]:
    """{lane_id: strength}. Title hit 1.0, matching federal series 1.0, body-only 0.5.

    Empty dict means out of scope. A body-only hit alone never admits a job.
    """
    title = title or ""
    body = (body or "")[:5000]
    if EXCLUDE_TITLE.search(title):
        return {}
    hits: dict[str, float] = {}
    for lane in LANES:
        strength = 0.0
        if usajobs_series and usajobs_series in lane.usajobs_series:
            strength = 1.0
        elif lane.title.search(title):
            strength = 1.0
        elif lane.body is not None and lane.body.search(body):
            strength = 0.5
        if strength:
            hits[lane.id] = strength
    if hits and max(hits.values()) < 1.0:
        return {}
    # The broad leadership pattern ("information security", "security engineer") must
    # not swallow a title that already landed in a sharper security lane.
    sharper = {"dfir", "detection", "intel", "offensive", "ai-security"}
    if hits.get("leadership") == 1.0 and any(hits.get(l) == 1.0 for l in sharper) \
            and not re.search(r"\b(ciso|vciso|chief|head of|director|architect|manager)\b", title, re.I):
        hits["leadership"] = 0.5
    return hits


def is_ai_x_security(title: str, lanes: dict[str, float]) -> bool:
    fams = {LANE_BY_ID[l].family for l, s in lanes.items() if s >= 1.0}
    if "ai-security" in lanes and lanes["ai-security"] >= 1.0:
        return True
    if {"ai", "security"} <= fams:
        return True
    return bool(AI_WORDS.search(title) and SEC_WORDS.search(title))
