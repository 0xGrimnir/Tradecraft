"""Turn an employer careers URL into a config.toml employers line.

    python -m tradecraft.add https://jobs.lever.co/acme "Acme Health"
"""
import sys

from .sources.ats import detect


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    hit = detect(sys.argv[1])
    if not hit:
        print("Not a supported board (Greenhouse, Lever, Ashby, SmartRecruiters, Workable).")
        return 1
    ats, slug = hit
    name = sys.argv[2] if len(sys.argv) > 2 else slug
    print(f'  {{ ats = "{ats}", slug = "{slug}", name = "{name}" }},')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
