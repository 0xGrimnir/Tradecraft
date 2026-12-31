"""Bake the day's data into one self-contained page.

    python site/build.py data _site

Jobs, the opportunity desk, the doctoral watch, the adjunct watch, the roadmap plan, run status
and history are inlined as JSON at build time. The per-job roadmaps to hire are
the one exception: they are written beside the page as roadmaps.json and fetched
the first time a roadmap is opened, which keeps the page itself light.
"""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
JOB_KEEP = ("id", "source", "title", "company", "url", "apply_url", "location", "work_mode", "employment", "seniority",
            "salary_min", "salary_max", "salary_period", "salary_estimated", "posted_at", "closes_at", "lanes",
            "clearance", "ai_x_security", "staffing_agency", "fit", "fit_reasons", "flags", "also_on", "first_seen",
            "attribution", "gaps", "credentials_held")


def load(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def main(data_dir="data", out_dir="_site"):
    data, out = Path(data_dir), Path(out_dir)
    jobs, roadmaps = [], {}
    for j in load(data / "jobs.json", []):
        s = {k: j.get(k) for k in JOB_KEEP}
        s["description"] = " ".join((j.get("description") or "")[:400].split())[:320]
        rm = j.get("roadmap") or {}
        if rm:
            s["verdict"], s["ready"] = rm["verdict"], rm["ready"]
            s["family"] = rm["position"]["family_id"]
            s["req"] = [rm["required_met"], rm["required_total"]]
            roadmaps[j["id"]] = rm
        jobs.append(s)
    hist_path = data / "history.jsonl"
    history = [json.loads(l) for l in hist_path.read_text().splitlines() if l.strip()] if hist_path.exists() else []
    payload = {"jobs": jobs, "ops": load(data / "ops.json", []), "doctoral": load(data / "doctoral.json", {}),
               "adjunct": load(data / "adjunct.json", {}), "boards": {"brief": load(data / "boards_brief.json", {})},
               "market": load(data / "market.json", {}), "run": load(data / "run.json", {}), "history": history[-120:],
               "roadmap": load(data / "roadmap.json", {})}
    blob = json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c")
    page = (HERE / "index.html").read_text().replace(
        "<!--TRADECRAFT_DATA-->", f'<script type="application/json" id="tc-data">{blob}</script>')
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page)
    (out / "roadmaps.json").write_text(json.dumps(roadmaps, separators=(",", ":")))
    if (HERE / "fonts").exists():
        shutil.copytree(HERE / "fonts", out / "fonts", dirs_exist_ok=True)
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    (out / ".nojekyll").write_text("")
    print(f"{out / 'index.html'}: {len(jobs)} jobs, {len(payload['ops'])} opportunities, {len(page) // 1024} KB; "
          f"roadmaps.json {len(json.dumps(roadmaps)) // 1024} KB")


if __name__ == "__main__":
    main(*sys.argv[1:])
