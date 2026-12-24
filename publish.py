"""Copy the finished website into the folders that get deployed.

  python publish.py      then commit and push
"""
import shutil

from coding_agent import checks
from coding_agent.config import ROOT, Settings

PUBLISHED_SITE = ROOT / "static" / "site"
PUBLISHED_INFO = ROOT / "published"


def main() -> int:
    s = Settings()
    names = sorted(checks.SITE_FILES)
    problems = [p for n in names for p in checks.check_file(s.site_dir, n)]
    if problems:
        print("Not published, fix these first:\n" + "\n".join(problems))
        return 1
    shutil.rmtree(PUBLISHED_SITE, ignore_errors=True)
    PUBLISHED_SITE.mkdir(parents=True)
    PUBLISHED_INFO.mkdir(exist_ok=True)
    for n in names:
        shutil.copy2(s.site_dir / n, PUBLISHED_SITE / n)
    shutil.copy2(s.output_dir / "plan.json", PUBLISHED_INFO / "plan.json")

    log = s.output_dir / "trace.jsonl"
    if log.is_file() and '"subagent_started"' in log.read_text(encoding="utf-8"):
        shutil.copy2(log, PUBLISHED_INFO / "trace.jsonl")
        shutil.copy2(s.output_dir / "trace.md", PUBLISHED_INFO / "trace.md")
        print("Published the website, the plan and the trace.")
    else:
        print("Published the website and the plan. The last run was only a resume, so its trace was skipped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
