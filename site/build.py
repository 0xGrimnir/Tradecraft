"""Bake the day's data into one self-contained page.

    python site/build.py data _site

The page makes no requests for data: jobs, the opportunity desk, the doctoral
watch, run status and history are inlined as JSON at build time.
"""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
JOB_KEEP = ("id", "source", "title", "company", "url", "apply_url", "location", "work_mode", "employment", "seniority",
            "salary_min", "salary_max", "salary_period", "salary_estimated", "posted_at", "closes_at", "lanes",
            "clearance", "ai_x_security", "staffing_agency", "fit", "fit_reasons", "flags", "also_on", "first_seen",
            "attribution")


def load(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def main(data_dir="data", out_dir="_site"):
    data, out = Path(data_dir), Path(out_dir)
    jobs = []
    for j in load(data / "jobs.json", []):
        s = {k: j.get(k) for k in JOB_KEEP}
        s["description"] = (j.get("description") or "")[:320]
        jobs.append(s)
    hist_path = data / "history.jsonl"
    history = [json.loads(l) for l in hist_path.read_text().splitlines() if l.strip()] if hist_path.exists() else []
    payload = {"jobs": jobs, "ops": load(data / "ops.json", []), "doctoral": load(data / "doctoral.json", {}),
               "market": load(data / "market.json", {}), "run": load(data / "run.json", {}), "history": history[-120:]}
    blob = json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c")
    page = (HERE / "index.html").read_text().replace(
        "<!--TRADECRAFT_DATA-->", f'<script type="application/json" id="tc-data">{blob}</script>')
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page)
    if (HERE / "fonts").exists():
        shutil.copytree(HERE / "fonts", out / "fonts", dirs_exist_ok=True)
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    (out / ".nojekyll").write_text("")
    print(f"{out / 'index.html'}: {len(jobs)} jobs, {len(payload['ops'])} opportunities, {len(page) // 1024} KB")


if __name__ == "__main__":
    main(*sys.argv[1:])
