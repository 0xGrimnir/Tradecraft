"""Offline tests: job taxonomy and gating, parsers against documented response
shapes, every opportunity feed, the hand-checked lists, Standing, and an
end-to-end run with the network stubbed."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tradecraft import doctoral, pipeline
from tradecraft.model import Job, infer_clearance, infer_seniority, parse_salary
from tradecraft.ops import collect, feeds
from tradecraft.ops.model import KINDS, Opportunity, standing
from tradecraft.sources import apis, ats
from tradecraft.taxonomy import classify, is_ai_x_security

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).parent / "fixtures"
CFG = pipeline.load_config(ROOT / "config.toml")
TODAY = "2026-12-11"


def fx(name):
    return json.loads((FIX / name).read_text())


class Taxonomy(unittest.TestCase):
    def test_lanes(self):
        self.assertIn("ai-security", classify("Staff Engineer, AI Security"))
        self.assertIn("ai-security", classify("AI Red Team Lead"))
        self.assertIn("dfir", classify("Senior Incident Response Consultant"))
        self.assertIn("detection", classify("Principal Detection Engineer"))
        self.assertIn("intel", classify("Lead Threat Intelligence Analyst"))
        self.assertIn("ai-governance", classify("Director, Responsible AI"))
        self.assertIn("leadership", classify("CISO"))
        self.assertIn("applied-ai", classify("Senior AI Engineer"))

    def test_exclusions(self):
        self.assertEqual(classify("Security Officer - Night Shift"), {})
        self.assertEqual(classify("Account Executive, Cybersecurity"), {})
        self.assertEqual(classify("AI Trainer - Cybersecurity Expert"), {})
        self.assertEqual(classify("Adjunct Instructor, Cybersecurity"), {})
        self.assertEqual(classify("Office Manager", "we use AI tools and care about security"), {})

    def test_sharper_lane_beats_generic_security(self):
        lanes = classify("Senior Security Engineer, Incident Response")
        self.assertEqual(lanes["dfir"], 1.0)
        self.assertEqual(lanes["leadership"], 0.5)

    def test_ai_x_security(self):
        self.assertTrue(is_ai_x_security("Security Engineer, AI Agents", classify("Security Engineer, AI Agents")))
        self.assertTrue(is_ai_x_security("Detection Engineer (LLM)", classify("Detection Engineer (LLM)")))
        self.assertFalse(is_ai_x_security("Senior Incident Responder", classify("Senior Incident Responder")))


class Inference(unittest.TestCase):
    def test_seniority(self):
        cases = {"Senior Incident Responder": "senior", "Staff Security Engineer": "staff", "Principal Threat Researcher": "principal",
                 "Director, DFIR": "director", "Associate Director, Threat Intel": "director", "Head of AI Security": "executive",
                 "CISO": "executive", "Detection Engineer II": "mid", "Security Analyst I": "junior",
                 "Junior SOC Analyst": "junior", "Tier 3 SOC Analyst": "senior", "Security Architect": "lead"}
        for title, want in cases.items():
            with self.subTest(title=title):
                self.assertEqual(infer_seniority(title), want)

    def test_clearance(self):
        self.assertEqual(infer_clearance("x", "Must hold an active TS/SCI clearance with polygraph"), "required")
        self.assertEqual(infer_clearance("x", "Ability to obtain a security clearance is a plus"), "preferred")
        self.assertEqual(infer_clearance("x", "We value curiosity"), "")
        self.assertEqual(infer_clearance("x", "", "Secret"), "required")
        self.assertEqual(infer_clearance("x", "", "Not Required"), "")

    def test_salary(self):
        self.assertEqual(parse_salary("$165,000 - $210,000 a year"), (165000, 210000, "year"))
        self.assertEqual(parse_salary("$180k-$240k"), (180000, 240000, "year"))


def job(title, **kw):
    base = dict(source="himalayas", source_id=title, title=title, company=kw.pop("company", "Acme Security"),
                url=f"https://example.com/{title}", location="Remote (United States)", country="US", work_mode="remote",
                employment="permanent", description=kw.pop("description", ""))
    base.update(kw)
    return Job(**base)


class Gating(unittest.TestCase):
    def test_senior_plus_remote_only(self):
        keep = pipeline.enrich(job("Senior Detection Engineer"), CFG)
        self.assertIsNotNone(keep)
        self.assertIsNone(pipeline.enrich(job("Detection Engineer II"), CFG))
        self.assertIsNone(pipeline.enrich(job("Junior SOC Analyst"), CFG))
        self.assertIsNone(pipeline.enrich(job("Senior Detection Engineer ", work_mode="onsite", location="Austin, TX"), CFG))
        self.assertIsNone(pipeline.enrich(job("AI Red Team Specialist", company="Mercor"), CFG))
        self.assertIsNone(pipeline.enrich(job("Senior Applied AI Architect (Brazil)"), CFG))
        unstated = pipeline.enrich(job("AI Red Team Engineer"), CFG)
        self.assertEqual(unstated.seniority, "unknown")

    def test_floor_and_clearance_flags(self):
        low = pipeline.enrich(job("Senior Threat Intelligence Analyst", salary_min=90000, salary_max=110000,
                                  salary_period="year"), CFG)
        cleared = pipeline.enrich(job("Principal Incident Responder", description="Active TS/SCI clearance required."), CFG)
        good = pipeline.enrich(job("Staff AI Security Engineer", salary_min=190000, salary_max=240000, salary_period="year"), CFG)
        today = pipeline.now()
        pipeline.apply_history([low, cleared, good], {}, today)
        for j in (low, cleared, good):
            pipeline.score(j, CFG)
        self.assertIn("below-floor", low.flags)
        self.assertIn("clearance-required", cleared.flags)
        self.assertTrue(good.ai_x_security)
        self.assertGreater(good.fit, low.fit)


class JobParsers(unittest.TestCase):
    def test_shapes(self):
        self.assertTrue(apis.parse_usajobs(fx("usajobs.json")))
        self.assertTrue(apis.parse_adzuna(fx("adzuna.json")))
        self.assertTrue(apis.parse_himalayas(fx("himalayas.json")))
        self.assertEqual(len(apis.parse_remoteok(fx("remoteok.json"))), 1)
        self.assertTrue(ats.parse_greenhouse(fx("greenhouse.json"), "Acme", "acme"))
        self.assertTrue(ats.parse_lever(fx("lever.json"), "Acme", "acme"))
        self.assertEqual(len(ats.parse_ashby(fx("ashby.json"), "Acme", "acme")), 1)

    def test_usajobs_clearance_field(self):
        p = fx("usajobs.json")
        p["SearchResult"]["SearchResultItems"][0]["MatchedObjectDescriptor"]["UserArea"]["Details"]["SecurityClearance"] = "Top Secret"
        self.assertEqual(apis.parse_usajobs(p)[0].security_clearance_hint, "Top Secret")


class Feeds(unittest.TestCase):
    def test_sec_deadlines(self):
        rows = [{"name": "CCS", "year": 2027, "description": "ACM Conference on Computer and Communications Security",
                 "link": "https://x", "deadline": ["2027-01-15 23:59", "2027-04-19 23:59"], "place": "Atlanta, GA, USA",
                 "tags": ["SEC", "TOP4"]},
                {"name": "ASE", "year": 2027, "deadline": ["2027-03-10 23:59"], "place": "x", "tags": ["SE", "CONF"]},
                {"name": "Old", "year": 2026, "deadline": ["2026-01-01 23:59"], "place": "x"}]
        got = feeds.parse_sec_deadlines(rows, TODAY)
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0].deadline, got[0].tier, got[0].credit), ("2027-01-15", 1, "paper"))

    def test_ai_deadlines(self):
        rows = [{"title": "AIES", "year": 2027, "full_name": "AI, Ethics, and Society", "link": "https://x",
                 "deadlines": [{"type": "paper", "label": "Paper", "date": "2027-03-01 23:59:59"}], "tags": ["ethics"]},
                {"title": "CVPR", "year": 2027, "full_name": "Computer Vision", "link": "https://y",
                 "deadlines": [{"type": "paper", "date": "2027-03-01 23:59:59"}], "tags": ["computer-vision"]}]
        self.assertEqual([o.title.split()[0] for o in feeds.parse_ai_deadlines(rows, TODAY)], ["AIES"])

    def test_confs_tech(self):
        rows = [{"name": "BSides Indy", "url": "https://u", "startDate": "2027-05-01", "city": "Indianapolis, IN",
                 "country": "U.S.A.", "cfpUrl": "https://cfp", "cfpEndDate": "2027-02-01"},
                {"name": "BSides Prague", "url": "https://u", "city": "Prague", "country": "Czech Republic",
                 "cfpUrl": "https://cfp2", "cfpEndDate": "2027-01-31"},
                {"name": "No CFP", "url": "https://u", "city": "Austin, TX", "country": "U.S.A."}]
        got = feeds.parse_confs_tech(rows, "security", TODAY)
        self.assertEqual([o.host for o in got], ["BSides Indy"])
        self.assertIn("local", got[0].tags)

    def test_dev_events(self):
        rows = [{"link": "https://cfp", "until": "Jan-20-2027", "untilDate": 1800000000000,
                 "conf": {"name": "AI Security Summit", "date": [1810000000000], "hyperlink": "https://c", "location": "Denver (USA)"}},
                {"link": "https://cfp2", "untilDate": 1800000000000, "conf": {"name": "JS Fest", "location": "Austin (USA)"}}]
        self.assertEqual(len(feeds.parse_dev_events(rows, TODAY)), 1)

    def test_ctftime(self):
        rows = [{"title": "Big CTF", "format": "Jeopardy", "onsite": False, "restrictions": "Open", "weight": 60,
                 "start": "2027-01-10T00:00:00+00:00", "finish": "2027-01-12T00:00:00+00:00", "url": "https://c",
                 "ctftime_url": "https://ctftime.org/event/1", "organizers": [{"name": "Team"}]},
                {"title": "Onsite", "onsite": True, "weight": 90, "start": "2027-01-10"},
                {"title": "Tiny", "onsite": False, "weight": 2, "start": "2027-01-10"}]
        got = feeds.parse_ctftime(rows, 20, 10)
        self.assertEqual([o.title for o in got], ["Big CTF (Jeopardy)"])
        self.assertEqual(got[0].tier, 2)

    def test_grants_gov(self):
        o = feeds.parse_grants_gov({"data": {"oppHits": [{"id": 9, "title": "AI Security Research", "agency": "NSF",
                                                          "closeDate": "04/15/2027"}]}})[0]
        self.assertEqual((o.deadline, o.url), ("2027-04-15", "https://www.grants.gov/search-results-detail/9"))

    def test_federal_register(self):
        payload = {"results": [
            {"title": "Request for Information on Securing AI Agent Systems", "abstract": "NIST seeks input.",
             "comments_close_on": "2027-01-20", "html_url": "https://fr/1", "type": "Notice",
             "agencies": [{"name": "National Institute of Standards and Technology"}], "regulations_dot_gov_url": "https://r"},
            {"title": "Fisheries of the Exclusive Economic Zone", "abstract": "Quota.", "comments_close_on": "2027-01-20",
             "html_url": "https://fr/2", "agencies": [{"name": "NOAA"}]},
            {"title": "Cybersecurity Incident Reporting", "comments_close_on": "2026-11-01", "html_url": "https://fr/3"},
            {"title": "Privacy Act of 1974; System of Records", "abstract": "cyber cyber", "comments_close_on": "2027-01-20", "html_url": "https://fr/4"}]}
        got = feeds.parse_federal_register(payload, TODAY)
        self.assertEqual([o.url for o in got], ["https://fr/1"])
        self.assertEqual((got[0].tier, got[0].kind), (1, "comment"))
        self.assertIn("ai", got[0].tags)

    def test_advisories(self):
        rows = [{"ghsa_id": "GHSA-1", "cve_id": "CVE-2026-1", "summary": "SSRF in loader", "severity": "high",
                 "published_at": "2026-12-01T00:00:00Z", "html_url": "https://gh/1"},
                {"ghsa_id": "GHSA-2", "summary": "old", "severity": "high", "published_at": "2025-01-01T00:00:00Z"},
                {"ghsa_id": "GHSA-3", "summary": "low", "severity": "low", "published_at": "2026-12-01T00:00:00Z"}]
        got = feeds.parse_advisories(rows, "langchain", "2026-10-27")
        self.assertEqual([o.url for o in got], ["https://gh/1"])
        self.assertEqual(got[0].credit, "cve")

    def test_issues(self):
        rows = [{"title": "Add probe for X", "html_url": "https://gh/i/1", "created_at": "2026-11-01T00:00:00Z", "body": "b"},
                {"title": "PR", "html_url": "https://gh/p/2", "pull_request": {}}]
        got = feeds.parse_issues(rows, "NVIDIA/garak", "help wanted", {"name": "garak", "tier": 2, "tags": ["ai", "security"]})
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].tier, 2)

    def test_press_filters_and_deadlines(self):
        rows = [{"content": "<p>#journorequest Looking for cybersecurity experts on AI-written phishing. Deadline Dec 14.</p>",
                 "created_at": "2026-12-10T15:00:00Z", "url": "https://journa.host/@a/1",
                 "account": {"display_name": "A Reporter", "acct": "a@journa.host"}},
                {"content": "<p>#journorequest Seeking gardeners for a piece on tomatoes</p>",
                 "created_at": "2026-12-10T15:00:00Z", "url": "https://journa.host/@b/2", "account": {"acct": "b"}},
                {"content": "<p>#journorequest AI scams, old post</p>", "created_at": "2026-11-01T15:00:00Z",
                 "url": "https://journa.host/@c/3", "account": {"acct": "c"}}]
        got = feeds.parse_mastodon(rows, "journa.host", TODAY)
        self.assertEqual([o.url for o in got], ["https://journa.host/@a/1"])
        self.assertEqual(got[0].deadline, "2026-12-14")
        self.assertEqual(feeds.press_deadline("no date here", "2026-12-10T00:00:00Z")[0], "2026-12-15")
        self.assertEqual(feeds.press_deadline("deadline Jan 3", "2026-12-30T00:00:00Z")[0], "2027-01-03")

    def test_bluesky(self):
        payload = {"posts": [{"uri": "at://did:plc:x/app.bsky.feed.post/3abc", "author": {"handle": "rep.bsky.social"},
                              "record": {"text": "#journorequest need a ransomware incident responder to explain", "createdAt": "2026-12-10T10:00:00Z"}}]}
        got = feeds.parse_bluesky(payload, TODAY)
        self.assertEqual(got[0].url, "https://bsky.app/profile/rep.bsky.social/post/3abc")
        self.assertIn("dfir", got[0].tags)


class ConfigWiring(unittest.TestCase):
    """Every fetcher runs against the real config.toml with the network stubbed."""

    def test_every_source_reads_its_config(self):
        env = {"USAJOBS_API_KEY": "k", "USAJOBS_EMAIL": "e@x", "ADZUNA_APP_ID": "i", "ADZUNA_APP_KEY": "k",
               "JOOBLE_API_KEY": "k", "BSKY_HANDLE": "h", "BSKY_APP_PASSWORD": "p"}

        def fake_json(url, params=None, headers=None, body=None, timeout=25.0, as_text=False):
            if "createSession" in url:
                return {"accessJwt": "t"}
            if "contents" in url:
                return []
            if any(k in url for k in ("remoteok", "api.lever.co", "advisories", "/issues", "ctftime", "timelines", "tech-conferences", "all-cfps")):
                return []
            return {"jobs": [], "results": [], "content": [], "page_count": 0, "data": {"oppHits": []}, "posts": []}

        with mock.patch.dict("os.environ", env), mock.patch.object(apis, "get_json", fake_json), \
                mock.patch.object(ats, "get_json", fake_json), mock.patch.object(feeds, "get_json", fake_json), \
                mock.patch.object(feeds, "get_text", lambda *a, **k: "[]"):
            for name, fetch in pipeline.SOURCES.items():
                with self.subTest(source=name):
                    self.assertIsInstance(fetch(CFG), list)
            for entry in CFG["employers"]:
                with self.subTest(employer=entry["slug"]):
                    self.assertIsInstance(ats.fetch_employer(entry), list)
            for name in CFG["ops"]["enabled"] + CFG["press"]["enabled"]:
                with self.subTest(feed=name):
                    self.assertIsInstance(feeds.SOURCES[name](CFG), list)


class Curated(unittest.TestCase):
    def test_all_curated_files_load_cleanly(self):
        items, problems = collect.load_curated(ROOT / CFG["ops"]["curated_dir"])
        self.assertEqual(problems, [])
        self.assertGreater(len(items), 60)
        for o in items:
            with self.subTest(item=o.title):
                self.assertTrue(o.url.startswith("https://"))
                self.assertIn(o.kind, KINDS)
                self.assertTrue(o.checked)
                if o.kind == "board":
                    self.assertIn(o.board_type, ("startup", "nonprofit", "corporate", "committee"))
        types = {o.board_type for o in items if o.kind == "board"}
        self.assertEqual(types, {"startup", "nonprofit", "corporate", "committee"})

    def test_doctoral_list(self):
        progs = doctoral.load_programs(ROOT / CFG["doctoral"]["file"])
        self.assertTrue(progs)
        self.assertTrue(all(p["url"].startswith("https://") for p in progs))
        self.assertEqual({p["track"] for p in progs}, {"ai", "cyber", "dba"})

    def test_changed_sentences(self):
        old = "The deadline is March 31, 2027 for all applicants. Classes meet online."
        new = "The deadline is April 15, 2027 for all applicants. Classes meet online."
        self.assertEqual(doctoral.changed_sentences(old, new), ["The deadline is April 15, 2027 for all applicants."])


class Desk(unittest.TestCase):
    def test_standing_orders_by_reputation(self):
        flagship = Opportunity(kind="call", title="Flagship", host="h", url="https://a", source="t", tier=1, credit="talk",
                               reach=3, effort="weeks", tags=["ai", "security"])
        meetup = Opportunity(kind="call", title="Meetup", host="h", url="https://b", source="t", tier=3, credit="talk",
                             reach=1, effort="days", tags=["security"])
        standing(flagship)
        standing(meetup)
        self.assertGreater(flagship.standing, meetup.standing)
        self.assertLessEqual(flagship.standing, 100)
        self.assertIn("AI × security", flagship.why)

    def test_screen(self):
        past = Opportunity(kind="call", title="Past", host="", url="https://p", source="t", deadline="2026-01-01")
        self.assertIsNone(collect.screen(past, TODAY))
        soon = collect.screen(Opportunity(kind="grant", title="Soon", host="", url="https://s", source="t", deadline="2026-12-15"), TODAY)
        self.assertIn("closing-soon", soon.flags)
        later = collect.screen(Opportunity(kind="program", title="L", host="", url="https://l", source="t", opens="2026-12-16",
                                           deadline="2027-01-13"), TODAY)
        self.assertIn("not-open-yet", later.flags)
        abroad3 = Opportunity(kind="call", title="Meetup", host="", url="https://m", source="t", location="Prague, Czech Republic", tier=3)
        self.assertIsNone(collect.screen(abroad3, TODAY))

    def test_side_work_from_jobs(self):
        got = collect.from_jobs([{"title": "Adjunct Faculty, Cybersecurity", "company": "Purdue Global", "url": "https://u",
                                  "source": "himalayas", "work_mode": "remote", "pay": "$2,000 a course"},
                                 {"title": "Advisory Board Member, AI Security Startup", "company": "X", "url": "https://v",
                                  "source": "remotive", "work_mode": "remote"}])
        self.assertEqual([(o.kind, o.board_type) for o in got], [("teach", ""), ("board", "startup")])


class EndToEnd(unittest.TestCase):
    def test_offline_run(self):
        jobs = [job("Staff AI Security Engineer", salary_min=200000, salary_max=250000, salary_period="year"),
                job("Senior Incident Response Consultant", description="SentinelOne and M365 BEC investigations"),
                job("Junior SOC Analyst"),
                job("Adjunct Instructor, Cybersecurity")]
        feed_items = [Opportunity(kind="call", title="Test CFP", host="h", url="https://t", source="t", deadline="2099-01-01",
                                  tier=2, credit="talk", tags=["security"])]
        cfg = {**CFG, "sources": {"enabled": ["himalayas"]}, "employers": [],
               "ops": {**CFG["ops"], "enabled": ["sec-deadlines"]}, "press": {**CFG["press"], "enabled": []}}
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(pipeline.SOURCES, {"himalayas": lambda c: [Job(**{**j.__dict__}) for j in jobs]}), \
                mock.patch.dict(feeds.SOURCES, {"sec-deadlines": lambda c: list(feed_items)}), \
                mock.patch.object(doctoral, "get_text", lambda url: "<p>Deadline March 31, 2027 for all applicants.</p>"):
            info = pipeline.run(cfg, Path(d))
            out = Path(d)
            jl = json.loads((out / "jobs.json").read_text())
            ops = json.loads((out / "ops.json").read_text())
            doc = json.loads((out / "doctoral.json").read_text())
            self.assertEqual(sorted(j["title"] for j in jl), ["Senior Incident Response Consultant", "Staff AI Security Engineer"])
            self.assertEqual(jl[0]["title"], "Staff AI Security Engineer")
            kinds = {o["kind"] for o in ops}
            self.assertTrue({"call", "board", "byline", "media", "teach", "grant", "bounty", "contribute", "comment"} <= kinds)
            self.assertTrue(any(o["title"] == "Adjunct Instructor, Cybersecurity" for o in ops))
            self.assertTrue(doc["programs"])
            self.assertEqual(info["ops"]["sources"]["sec-deadlines"], "ok 1")
            self.assertFalse((out / "_side.json").exists())
            # second run keeps first_seen and the history file has one line per day
            first = {o["id"]: o["first_seen"] for o in ops}
            pipeline.run(cfg, out)
            again = json.loads((out / "ops.json").read_text())
            self.assertTrue(all(first.get(o["id"], o["first_seen"]) == o["first_seen"] for o in again))
            self.assertEqual(len((out / "history.jsonl").read_text().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
