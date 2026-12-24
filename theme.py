"""Change only the colors of the finished website. No LLM call, layout untouched.

  python theme.py          apply the palette below
  python theme.py --undo   go back to the original colors
"""
import re
import sys

from coding_agent.config import Settings

# Edit these values to try other colors, then run the script again.
PALETTE = {
    "bg": "#f4f7f8",            # page background
    "surface": "#ffffff",       # cards, navbar, tables
    "soft": "#e1eeef",          # hero, badges, table header
    "line": "#cfdcdf",          # borders
    "text": "#22333b",
    "muted": "#52656e",         # secondary text
    "primary": "#1f6f78",       # buttons and links
    "primary-dark": "#17545b",  # button hover
    "error": "#a93a2a",
}

RULES = """
body { background: var(--t-bg) !important; color: var(--t-text) !important; }
main :where(h1, h2, h3, h4, p, li, label, td, th, dt, dd, legend) { color: var(--t-text) !important; }
main a:not(.btn) { color: var(--t-primary) !important; }
.navbar { background: var(--t-surface) !important; border-color: var(--t-line) !important; }
.navbar, .navbar a:not(.btn), .nav-links a:not(.btn) { color: var(--t-text) !important; }
.navbar a:not(.btn):hover, .nav-links a.active:not(.btn) { color: var(--t-primary) !important; }
.hero { background: var(--t-soft) !important; color: var(--t-text) !important; }
.hero * { text-shadow: none !important; }
.section { background: transparent !important; }
.card, .stat, .auth-card, .table-wrap, .table, dialog { background: var(--t-surface) !important; color: var(--t-text) !important; border-color: var(--t-line) !important; }
.table th { background: var(--t-soft) !important; }
.table td, .table th { border-color: var(--t-line) !important; }
.table tr:hover td, .table tr:nth-child(n) td { background: transparent !important; }
.muted, main .muted { color: var(--t-muted) !important; }
.badge { background: var(--t-soft) !important; color: var(--t-primary-dark) !important; }
.btn, .btn-primary { background: var(--t-primary) !important; border-color: var(--t-primary) !important; color: #fff !important; }
.btn:hover, .btn-primary:hover { background: var(--t-primary-dark) !important; color: #fff !important; }
.btn-outline { background: transparent !important; color: var(--t-primary) !important; }
.btn-outline:hover { background: var(--t-soft) !important; color: var(--t-primary-dark) !important; }
input, select, textarea { background: #fff !important; color: var(--t-text) !important; border-color: #8fa5ac !important; }
input::placeholder, textarea::placeholder { color: var(--t-muted) !important; }
:focus-visible { outline: 3px solid var(--t-primary) !important; outline-offset: 2px; }
.form-error, main .form-error { color: var(--t-error) !important; }
.progress { background: var(--t-soft) !important; }
.progress-bar { background: var(--t-primary) !important; }
.footer, .footer * { background: var(--t-text) !important; color: #e6eef0 !important; }
.toast { background: var(--t-text) !important; color: #fff !important; }
"""

START, END = "/* theme.py start */", "/* theme.py end */"


def apply(css: str, undo: bool = False) -> str:
    """Remove the old color block, then add the new one at the end."""
    css = re.sub(rf"\s*{re.escape(START)}.*?{re.escape(END)}\s*", "\n", css, flags=re.S)
    if undo:
        return css
    variables = " ".join(f"--t-{name}: {value};" for name, value in PALETTE.items())
    return f"{css.rstrip()}\n\n{START}\n:root {{ {variables} }}{RULES}{END}\n"


def main() -> int:
    s = Settings()
    files = [f for d in (s.site_dir, s.workspace_dir) if (f := d / "styles.css").is_file()]
    if not files:
        print(f"No website found in {s.output_dir}. Run this from the folder that has your output.")
        return 1
    for f in files:
        f.write_text(apply(f.read_text(encoding="utf-8"), "--undo" in sys.argv), encoding="utf-8")
        print("Updated", f)
    print("Refresh the site with Ctrl+F5.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
