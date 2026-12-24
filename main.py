"""CLI. Examples:
  python main.py --mock --serve     run the whole pipeline with no API key
  python main.py --serve            real run with Groq, then open the site
  python main.py --resume           continue a run that was interrupted
"""
import argparse
import sys
import webbrowser

from coding_agent.config import Settings
from coding_agent.runner import run_agent, serve
from coding_agent.site_spec import DEFAULT_REQUEST
from coding_agent.trace import describe


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--task", default=DEFAULT_REQUEST, help="what to build")
    p.add_argument("--mock", action="store_true", help="replay saved replies, no API key needed")
    p.add_argument("--resume", action="store_true", help="keep files that already pass and finish the rest")
    p.add_argument("--serve", action="store_true", help="open the finished site in the browser")
    a = p.parse_args()

    settings = Settings()
    if a.mock:
        print("MOCK MODE: replaying saved replies, no LLM is called.\n")
    try:
        ok = run_agent(a.task, settings, a.mock, a.resume,
                       lambda e: print(f"[{e['t']:>6}s] {e['event']:<18} {describe(e)}", flush=True))
    except Exception as e:  # noqa: BLE001
        print(f"\nStopped: {e}")
        return 1

    print(f"\n{'Site ready: ' + str(settings.site_dir) if ok else 'Finished with problems, see the trace.'}")
    print(f"Trace: {settings.output_dir / 'trace.md'}")
    if ok and a.serve:
        _, url = serve(settings.site_dir)
        print(f"Open {url}  (press Enter to stop)")
        webbrowser.open(url)
        try:
            input()
        except (EOFError, KeyboardInterrupt):
            pass
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
