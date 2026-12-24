"""Automatic checks. Used by the run_tests tool and by the verify + merge step."""
import re
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path

from .site_spec import PAGES, REQUIRED_API, REQUIRED_CLASSES, SHARED_FILES

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
OPTIONAL_END = {"p", "li", "tr", "td", "th", "thead", "tbody", "tfoot", "option", "dt", "dd", "colgroup"}
SITE_FILES = {*SHARED_FILES, *PAGES}


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.errors, self.ids, self.classes = [], [], [], set()
        self.links, self.sources, self.scripts, self.styles, self.tags = [], [], [], [], set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.add(tag)
        if a.get("id"):
            self.ids.append(a["id"])
        self.classes.update((a.get("class") or "").split())
        if a.get("href"):
            (self.sources if tag == "link" else self.links).append(a["href"])
        if a.get("src"):
            self.sources.append(a["src"])
        if tag not in VOID:
            self.stack.append(tag)
        if tag == "script" and not a.get("src"):
            self.scripts.append("")
        if tag == "style":
            self.styles.append("")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.stack.pop()

    def handle_endtag(self, tag):
        while self.stack and self.stack[-1] != tag and self.stack[-1] in OPTIONAL_END:
            self.stack.pop()
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()
        elif tag not in OPTIONAL_END and tag not in VOID:
            self.errors.append(f"unexpected </{tag}> near line {self.getpos()[0]}")

    def handle_data(self, data):
        if self.stack and self.stack[-1] == "script" and self.scripts:
            self.scripts[-1] += data
        if self.stack and self.stack[-1] == "style" and self.styles:
            self.styles[-1] += data


def css_classes(css: str) -> set[str]:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    selectors = " ".join(re.findall(r"([^{}]+)\{", css))
    return set(re.findall(r"\.([A-Za-z_][\w-]*)", selectors))


def js_syntax_error(code: str) -> str | None:
    """Syntax check with Node when it is installed; skipped otherwise."""
    node = shutil.which("node")
    if not node:
        return None
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "code.js"
        f.write_text(code, encoding="utf-8")
        r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True, encoding="utf-8", timeout=20)
    if r.returncode == 0:
        return None
    lines = [x for x in r.stderr.splitlines() if x.strip() and "node:" not in x and not x.startswith("Node.js")]
    return " | ".join(lines[1:4]) or "syntax error"


def _check_css(text: str) -> list[str]:
    out = []
    if text.count("{") != text.count("}"):
        out.append("styles.css: braces are not balanced (file may be cut off)")
    missing = [c for c in REQUIRED_CLASSES if c not in css_classes(text)]
    if missing:
        out.append(f"styles.css: missing classes: {', '.join(missing)}")
    if "@media" not in text:
        out.append("styles.css: no @media rule, the site must be responsive")
    if re.search(r"@import|url\(\s*['\"]?https?:", text):
        out.append("styles.css: remote resources are not allowed")
    return out


def api_names(js: str) -> set[str]:
    return {n for n in REQUIRED_API if re.search(rf"\b{n}\b", js)}


def _check_js(text: str) -> list[str]:
    out = []
    err = js_syntax_error(text)
    if err:
        out.append(f"app.js: JavaScript syntax error: {err}")
    if not re.search(r"(window|globalThis)\.NTI\s*=", text):
        out.append("app.js: must assign window.NTI")
    missing = [n for n in REQUIRED_API if n not in api_names(text)]
    if missing:
        out.append(f"app.js: missing functions: {', '.join(missing)}")
    if "not the official NTI website" not in text:
        out.append("app.js: footer must say it is not the official NTI website")
    return out


def _check_html(root: Path, name: str, text: str) -> list[str]:
    out = []
    if not text.rstrip().lower().endswith("</html>"):
        return [f"{name}: does not end with </html> (file is cut off)"]
    if not text.lstrip().lower().startswith("<!doctype html"):
        out.append(f"{name}: must start with <!DOCTYPE html>")
    p = _Page()
    p.feed(text)
    out += [f"{name}: {e}" for e in p.errors[:3]]
    if p.stack:
        out.append(f"{name}: tags never closed: {', '.join(p.stack[:5])}")
    dup = sorted({i for i in p.ids if p.ids.count(i) > 1})
    if dup:
        out.append(f"{name}: duplicate ids: {', '.join(dup)}")
    for needed in SHARED_FILES:
        if needed not in p.sources:
            out.append(f"{name}: does not load {needed}")
    if "viewport" not in text:
        out.append(f"{name}: missing the viewport meta tag")
    for i in ("navbar", "footer"):
        if i not in p.ids:
            out.append(f'{name}: missing element with id="{i}"')
    remote = [s for s in p.sources if re.match(r"(https?:)?//", s)]
    if remote:
        out.append(f"{name}: remote resources are not allowed: {remote[0]}")

    code = "\n".join(p.scripts)
    targets = p.links + re.findall(r"location(?:\.href)?\s*=\s*['\"]([^'\"]+)", code)
    for link in targets:
        target = re.split(r"[?#]", link)[0]
        if target.endswith((".html", ".js", ".css")) and target.removeprefix("./") not in SITE_FILES:
            out.append(f"{name}: broken link to {link}")
    for script in p.scripts:
        err = js_syntax_error(script)
        if err:
            out.append(f"{name}: inline script syntax error: {err}")
    if "renderLayout" not in code:
        out.append(f'{name}: must call NTI.renderLayout("{name}")')
    # Ids may also be created by the page's own script, so look in the whole file.
    wanted = set(re.findall(r"getElementById\(\s*['\"]([\w-]+)['\"]", code))
    ghost = sorted(i for i in wanted if not re.search(rf"id\s*=\s*\\?['\"]{re.escape(i)}\\?['\"]", text))
    if ghost:
        out.append(f"{name}: script uses ids that do not exist: {', '.join(ghost)}")
    unknown = sorted(set(re.findall(r"\bNTI\.(\w+)", code)) - set(REQUIRED_API))
    if unknown:
        out.append(f"{name}: NTI has no: {', '.join(unknown)}")

    css = root / "styles.css"
    if css.is_file():
        known = css_classes(css.read_text(encoding="utf-8")) | css_classes("".join(p.styles))
        extra = sorted(c for c in p.classes - known if c not in code)
        if len(extra) > 3:  # a few hook classes are harmless
            out.append(f"{name}: classes not defined in styles.css (use contract classes or a small <style>): {', '.join(extra[:10])}")
    return out


def check_file(root: Path, name: str) -> list[str]:
    """Return a list of problems; an empty list means the file is good."""
    path = Path(root) / name
    if name not in SITE_FILES:
        return [f"{name}: not a site file"]
    if not path.is_file():
        return [f"{name}: file was not created"]
    text = path.read_text(encoding="utf-8")
    if name == "styles.css":
        return _check_css(text)
    if name == "app.js":
        return _check_js(text)
    return _check_html(Path(root), name, text)


def interface_of(root: Path, name: str) -> str:
    """Short summary of a finished file, handed to the tasks that depend on it."""
    text = (Path(root) / name).read_text(encoding="utf-8")
    if name.endswith(".css"):
        variables = sorted(set(re.findall(r"(--[\w-]+)\s*:", text)))
        return f"styles.css classes: {', '.join(sorted(css_classes(text)))}\nvariables: {', '.join(variables)}"
    if name.endswith(".js"):
        tracks = sorted(set(re.findall(r"track:\s*['\"]([^'\"]+)", text)))
        return f"app.js is ready and follows the contract. NTI functions: {', '.join(sorted(api_names(text)))}. Tracks: {', '.join(tracks)}"
    p = _Page()
    p.feed(text)
    return f"{name} is ready, element ids: {', '.join(p.ids)}"
