"""WHAT to build. Edit this file to change the website.

This is only the brief and the shared contract. There is no website code here:
every HTML, CSS and JS file is written by the subagents.
"""

DEFAULT_REQUEST = """Build a website for the training programs of NTI
(National Telecommunication Institute, Egypt). It is a student demo project.
Style: friendly, modern, soft rounded cards, calm colors that are easy on the eyes, responsive.
Pages: landing page, courses page, login, student dashboard, admin dashboard."""

SHARED_FILES = {
    "styles.css": "Design system used by every page (CSS variables, components, responsive rules).",
    "app.js": "Shared browser logic: sample data, demo auth, enrollments, navbar and footer.",
}

PAGES = {
    "index.html": "Landing page: hero with call to action, stats, tracks, 3 featured courses, how it works, final call to action.",
    "courses.html": "Course page: search box, track filter, cards for all courses, details in a <dialog>, Enroll button (visitors go to login.html).",
    "login.html": "Login: email + password form, clear error message, demo accounts shown. Students go to student.html, admins to admin.html.",
    "student.html": "Student dashboard (role student): greeting, stats, my courses with progress bars and status, suggested courses with Enroll.",
    "admin.html": "Admin dashboard (role admin): stats, enrollment requests with Approve/Reject, courses table with Delete, form to add a course.",
}

# Names every worker must agree on. This is what lets pages be built in
# parallel and still fit together.
REQUIRED_CLASSES = [
    "container", "navbar", "nav-links", "btn", "btn-primary", "btn-outline", "btn-small",
    "hero", "section", "section-title", "grid", "card", "badge", "muted", "stats", "stat",
    "form-group", "form-error", "table-wrap", "table", "progress", "progress-bar",
    "toolbar", "auth-card", "footer", "toast",
]
REQUIRED_API = [
    "getCourses", "addCourse", "removeCourse", "login", "logout", "currentUser", "requireRole",
    "enroll", "getEnrollments", "setStatus", "renderLayout", "toast", "escape",
]

CONTRACT = f"""SHARED CONTRACT (all files must follow it exactly)
Plain HTML/CSS/JS. No frameworks, CDNs, remote fonts or remote images (emoji and inline SVG are fine).
CSS classes defined in styles.css: {", ".join(REQUIRED_CLASSES)}.
  .progress contains .progress-bar (inline width in %). .toast is fixed at the bottom; it shows when it also has class "show".
app.js defines one global, window.NTI, with localStorage persistence:
  getCourses() -> [{{id, title, track, level, hours, icon, summary}}]   6+ sample courses, id is a string, icon is an emoji
  addCourse({{title, track, level, hours, icon, summary}}) -> course ; removeCourse(id)
  login(email, password) -> user {{name, email, role}} or null ; logout() ; currentUser() -> user or null
  requireRole(role) -> user, or redirects to login.html and returns null
  enroll(courseId) -> {{ok, message}}   for the current student, new status is "pending"
  getEnrollments(email?) -> [{{email, name, courseId, status, progress}}]   status: pending | approved | rejected, progress 0-100
  setStatus(email, courseId, status)
  renderLayout(activeFile) -> fills <header id="navbar"> and <footer id="footer"> ; toast(message) ; escape(text) -> HTML-safe text
Demo accounts: student@nti.demo and admin@nti.demo, password demo123.
Footer text must include: "Demo training project - not the official NTI website".
Files: {", ".join([*SHARED_FILES, *PAGES])}. Links may only point to these files.
Palette, use these colors only (it replaces any other palette in the task): page background #f4f7f8, cards and
navbar #ffffff, hero and badges #e1eeef, borders #cfdcdf, text #22333b, secondary text #52656e, buttons and links
#1f6f78 with white button text, button hover #17545b, errors #a93a2a, footer #22333b with #e6eef0 text.
Never put light text on a light background.
styles.css needs at least one @media rule for small screens.
Every page starts with <!DOCTYPE html> and has <meta charset="utf-8"> and
<meta name="viewport" content="width=device-width, initial-scale=1"> in its <head>.
Every page: <link rel="stylesheet" href="styles.css">, <script src="app.js"></script> before its own inline script,
<header id="navbar"></header>, <main>, <footer id="footer"></footer>, then calls NTI.renderLayout("<this file>").
Pass user data through NTI.escape() before innerHTML. Write honest sample content, no invented statistics presented as real."""
