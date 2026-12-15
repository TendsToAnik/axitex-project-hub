"""Help, Privacy, Support and Legal pages for Axitex Project Hub (pure Python, stdlib only).

Routes (wired in app.py):
    GET  /help      /privacy      /support      /legal
    POST /support   -> saves a support request into the SQLite database

Public API used by the rest of the project:
    INFO_ROUTES                      set of URL paths served by this module
    render_info_page(path, **ctx)    -> full HTML document (str)
    save_support_request(conn, form) -> (ok: bool, message: str)
    FOOTER_LINKS                     (label, href) pairs, shared with the login screen
"""

from __future__ import annotations

import re
from datetime import datetime
from html import escape

COMPANY = "Axitex"
SUPPORT_EMAIL = "support@axitex.example"  # TODO: replace with your real support address
SUPPORT_PHONE = "+00 000 000 0000"  # TODO: replace
SUPPORT_HOURS = "Mon-Fri, 9:00-18:00"
LAST_UPDATED = "December 9, 2026"

FOOTER_LINKS = [
    ("Help", "/help"),
    ("Privacy", "/privacy"),
    ("Support", "/support"),
    ("Legal", "/legal"),
]
INFO_ROUTES = {href for _, href in FOOTER_LINKS}

TOPICS = ["Sign-in problem", "Password reset", "Account request", "Project access", "Other"]

# --------------------------------------------------------------------------- #
# Page bodies (plain Python data -> HTML)
# --------------------------------------------------------------------------- #

HELP_FAQ = [
    (
        "What is my Login ID?",
        "Your Login ID is the username created for you by the Technology Lead (Admin), for example "
        "<code>firstname.lastname</code>. It is not always your email address. If you do not remember it, "
        'contact your administrator or <a href="/support">Support</a>.',
    ),
    (
        "I forgot my password. What do I do?",
        "Passwords are set and reset by the Technology Lead (Admin) from the team management screen. "
        'Ask them to set a new password, or send a request through <a href="/support#reset">Support</a>.',
    ),
    (
        "Why can't I sign in?",
        "Check that Caps Lock is off, that your Login ID is spelled correctly and that you are using your latest "
        "password. Use <b>Show password</b> to confirm what you typed. If it still fails, contact Support.",
    ),
    (
        "What does &ldquo;This account does not have a password set yet&rdquo; mean?",
        "Your account exists but no password has been configured. Ask the Technology Lead (Admin) to set one.",
    ),
    (
        "Which projects can I see after signing in?",
        "Employees see only the projects assigned to them. The Technology Lead (Admin) can see the full portfolio, "
        "approve timesheets and manage credentials.",
    ),
    (
        "Which browsers are supported?",
        "The latest versions of Chrome, Edge, Firefox and Safari.",
    ),
]

PRIVACY_SECTIONS = [
    (
        "1. Information we collect",
        "<p>We collect the information needed to run your workspace: your name, Login ID, role, project "
        "assignments, timesheets and discussion posts, plus technical data such as sign-in times and session "
        "tokens.</p>",
    ),
    (
        "2. How we use it",
        "<ul><li>To authenticate you and keep your account secure</li>"
        "<li>To provide project boards, Gantt plans, timesheets and capacity views</li>"
        "<li>To power Axitex AI answers about your accessible projects</li>"
        "<li>To respond to support requests and meet legal obligations</li></ul>",
    ),
    (
        "3. Passwords and security",
        "<p>Passwords are stored only as salted scrypt hashes and are never visible to staff. Sessions use random "
        "tokens that expire after 24 hours and are removed when you sign out. No system is perfectly secure, so "
        "please use a strong, unique password.</p>",
    ),
    (
        "4. Axitex AI",
        "<p>When you use Axitex AI, relevant project context you are permitted to see may be sent to the AI "
        "provider configured by your organisation to generate a reply. Do not enter information you are not "
        "allowed to share.</p>",
    ),
    (
        "5. Sharing",
        "<p>We do not sell personal information. Data is shared only with service providers acting on our behalf, "
        "or where the law requires it.</p>",
    ),
    (
        "6. Retention",
        "<p>Data is kept while your account is active and for as long as needed for legal or operational "
        "requirements.</p>",
    ),
    (
        "7. Your rights",
        '<p>You may request access to, correction of, or deletion of your personal data through '
        '<a href="/support">Support</a>.</p>',
    ),
    (
        "8. Changes",
        "<p>We may update this policy; the date at the top shows the latest revision.</p>",
    ),
]

LEGAL_SECTIONS = [
    (
        "Terms of Use",
        "<p>By signing in you agree to these terms. If you do not agree, do not use the service.</p>"
        "<ul><li><b>Account responsibility:</b> keep your Login ID and password confidential; you are responsible "
        "for activity under your account.</li>"
        "<li><b>Acceptable use:</b> do not attempt unauthorised access, interfere with the service, or use it for "
        "unlawful purposes.</li>"
        "<li><b>Suspension:</b> accounts that breach these terms or pose a security risk may be suspended.</li></ul>",
    ),
    (
        "Intellectual property",
        f"<p>The service, including its design, software and branding, is owned by {COMPANY} or its licensors and "
        "protected by applicable law. Content you add to projects remains yours or your organisation's.</p>",
    ),
    (
        "Disclaimer",
        "<p>The service is provided &ldquo;as is&rdquo; and &ldquo;as available&rdquo; without warranties of any "
        "kind, to the extent permitted by law. Axitex AI output may be inaccurate; review it before relying on it.</p>",
    ),
    (
        "Limitation of liability",
        f"<p>To the maximum extent permitted by law, {COMPANY} is not liable for indirect, incidental or "
        "consequential damages arising from use of the service.</p>",
    ),
    (
        "Governing law",
        "<p>These terms are governed by the laws of the jurisdiction stated in your service agreement.</p>",
    ),
    (
        "Related documents",
        '<p>See our <a href="/privacy">Privacy Policy</a>. Questions? Visit <a href="/support">Support</a>.</p>',
    ),
]

# --------------------------------------------------------------------------- #
# Styling (matches the Axitex login screen: dark backdrop, white card, maroon)
# --------------------------------------------------------------------------- #

INFO_CSS = """
:root{--maroon:#8B1E20;--maroon-d:#6D1517;--ink:#1F1D1B;--muted:#57534E;--line:#E6E2DE;--bg:#0b0908}
*{box-sizing:border-box}
html,body{margin:0;min-height:100%}
body{font-family:"DM Sans",system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink);
 min-height:100vh;display:flex;flex-direction:column;-webkit-font-smoothing:antialiased;
 background-image:radial-gradient(500px 360px at 70% 10%,rgba(224,160,60,.5),transparent 70%),
 radial-gradient(700px 400px at 85% 35%,rgba(140,40,30,.25),transparent 70%)}
a{color:var(--maroon)}
main{flex:1;display:flex;justify-content:center;padding:40px 16px}
.doc{background:#fff;border-radius:22px;max-width:820px;width:100%;padding:44px 50px;align-self:flex-start;
 box-shadow:0 20px 60px rgba(0,0,0,.5)}
.back{display:inline-block;margin-bottom:18px;font-size:15px;text-decoration:none;font-weight:600}
h1{font-family:"Plus Jakarta Sans",system-ui,sans-serif;font-size:28px;margin:0 0 6px;letter-spacing:-.3px}
h2{font-family:"Plus Jakarta Sans",system-ui,sans-serif;font-size:19px;margin:28px 0 8px}
.sub{color:#78716C;font-size:14px;margin:0 0 24px}
p,li{line-height:1.65;color:#3b3631}
code{background:#F3F0ED;padding:1px 6px;border-radius:5px;font-size:.92em}
details{border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:10px}
summary{cursor:pointer;font-weight:600}
details p{margin:10px 0 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px;margin:18px 0}
.tile{border:1px solid var(--line);border-radius:12px;padding:16px;background:#FAF9F8}
.tile b{display:block;margin-bottom:4px}
label{display:block;font-size:15px;margin:0 0 8px}
.field{margin-bottom:18px}
input,select,textarea{width:100%;padding:13px 14px;border:1px solid var(--line);border-radius:10px;background:#FAF9F8;
 font:inherit;font-size:16px;color:var(--ink)}
input:focus,select:focus,textarea:focus{outline:0;border-color:var(--maroon);background:#fff;box-shadow:0 0 0 3px rgba(139,30,32,.12)}
.btn{display:block;width:100%;border:0;border-radius:10px;background:var(--maroon);color:#fff;font:inherit;
 font-weight:700;font-size:17px;padding:15px;cursor:pointer}
.btn:hover{background:var(--maroon-d)}
.ok,.err{border-radius:10px;padding:12px 14px;margin:0 0 18px;font-size:15px}
.ok{background:#ECFDF3;color:#166534;border:1px solid #BBF7D0}
.err{background:#FEF2F2;color:#B91C1C;border:1px solid #FECACA}
.hp{position:absolute;left:-9999px;opacity:0;height:0;width:0}
footer{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;padding:22px 7%;
 color:#cfc9c4;font-size:15px}
footer strong{color:#fff}
footer nav{display:flex;gap:26px;flex-wrap:wrap}
footer nav a{color:#cfc9c4;text-decoration:none}
footer nav a:hover,footer nav a[aria-current="page"]{color:#fff;text-decoration:underline;text-underline-offset:4px}
@media(max-width:560px){.doc{padding:28px 20px}footer{padding:18px 20px}footer nav{gap:16px}}
"""

_FONTS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;700&'
    'family=Plus+Jakarta+Sans:wght@600;700;800&display=swap" rel="stylesheet">'
)


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #

def _footer(current: str) -> str:
    cur = ' aria-current="page"'
    links = "".join(
        f'<a href="{href}"{cur if href == current else ""}>{label}</a>' for label, href in FOOTER_LINKS
    )
    return f'<footer><strong>Powered by {COMPANY}</strong><nav aria-label="Footer">{links}</nav></footer>'


def _document(title: str, path: str, inner: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} | {COMPANY} Project Hub</title>
<link rel="icon" href="/favicon.ico">
{_FONTS}
<style>{INFO_CSS}</style>
</head>
<body>
<main><article class="doc">
<a class="back" href="/">&larr; Back to Sign In</a>
{inner}
</article></main>
{_footer(path)}
</body>
</html>
"""


def _help() -> str:
    items = "".join(
        f"<details{' open' if i == 0 else ''}><summary>{q}</summary><p>{a}</p></details>"
        for i, (q, a) in enumerate(HELP_FAQ)
    )
    return (
        "<h1>Help Center</h1><p class='sub'>Quick answers about signing in and using the workspace.</p>"
        + items
        + '<h2>Still need help?</h2><p>Visit <a href="/support">Support</a> to reach our team.</p>'
    )


def _sections(title: str, sections: list[tuple[str, str]], note: str) -> str:
    body = "".join(f"<h2>{h}</h2>{html}" for h, html in sections)
    return f"<h1>{title}</h1><p class='sub'>Last updated: {LAST_UPDATED} &middot; {note}</p>{body}"


def _support(status: str | None = None, message: str = "", values: dict | None = None) -> str:
    v = values or {}
    banner = ""
    if status == "ok":
        banner = f'<div class="ok" role="status">{escape(message)}</div>'
    elif status == "error":
        banner = f'<div class="err" role="alert">{escape(message)}</div>'
    options = "".join(
        f'<option{" selected" if v.get("topic") == t else ""}>{escape(t)}</option>' for t in TOPICS
    )
    return f"""
<h1>Support</h1>
<p class="sub">We are here to help with access, accounts and technical issues.</p>
<div class="grid">
  <div class="tile"><b>Email</b><a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a></div>
  <div class="tile"><b>Phone</b>{SUPPORT_PHONE}</div>
  <div class="tile"><b>Hours</b>{SUPPORT_HOURS}</div>
</div>
<h2 id="reset">Resetting your password</h2>
<ol>
  <li>Contact the Technology Lead (Admin), or send a request using the form below.</li>
  <li>The Admin sets a new password for your Login ID from the team management screen.</li>
  <li>Sign in with the new password.</li>
</ol>
<h2 id="contact">Contact us</h2>
{banner}
<form method="post" action="/support#contact">
  <div class="field"><label for="name">Your name</label>
    <input id="name" name="name" required maxlength="120" value="{escape(v.get('name', ''))}"></div>
  <div class="field"><label for="email">Email</label>
    <input id="email" name="email" type="email" required maxlength="200" value="{escape(v.get('email', ''))}"></div>
  <div class="field"><label for="login_id">Login ID (optional)</label>
    <input id="login_id" name="login_id" maxlength="120" value="{escape(v.get('login_id', ''))}"></div>
  <div class="field"><label for="topic">Topic</label><select id="topic" name="topic">{options}</select></div>
  <div class="field"><label for="message">How can we help?</label>
    <textarea id="message" name="message" rows="5" required maxlength="4000">{escape(v.get('message', ''))}</textarea></div>
  <input class="hp" type="text" name="website" tabindex="-1" autocomplete="off" aria-hidden="true">
  <button class="btn" type="submit">Send request</button>
</form>
"""


def render_info_page(path: str, **ctx) -> str:
    """Return the full HTML for one of INFO_ROUTES. Extra ctx is used by the Support form."""
    path = path.rstrip("/") or "/"
    if path == "/help":
        return _document("Help", path, _help())
    if path == "/privacy":
        return _document(
            "Privacy", path, _sections("Privacy Policy", PRIVACY_SECTIONS, "Template text, review before publishing.")
        )
    if path == "/legal":
        return _document(
            "Legal",
            path,
            _sections("Legal", LEGAL_SECTIONS, "Template text, review with legal counsel before publishing.")
            + f"<p>&copy; {datetime.utcnow().year} {COMPANY}. All rights reserved.</p>",
        )
    if path == "/support":
        return _document(
            "Support", path, _support(ctx.get("status"), ctx.get("message", ""), ctx.get("values"))
        )
    raise KeyError(path)


# --------------------------------------------------------------------------- #
# Support form storage
# --------------------------------------------------------------------------- #

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def save_support_request(conn, form: dict) -> tuple[bool, str]:
    """Validate and store a support request. `form` maps field -> str. Returns (ok, message)."""
    if form.get("website"):  # honeypot field: real users never fill it in
        return True, "Thanks, your request has been sent."
    name = (form.get("name") or "").strip()[:120]
    email = (form.get("email") or "").strip()[:200]
    login_id = (form.get("login_id") or "").strip()[:120]
    topic = (form.get("topic") or "Other").strip()
    message = (form.get("message") or "").strip()[:4000]
    if topic not in TOPICS:
        topic = "Other"
    if not name or not email or not message:
        return False, "Please fill in your name, email and message."
    if not _EMAIL_RE.match(email):
        return False, "Please enter a valid email address."
    conn.execute(
        """CREATE TABLE IF NOT EXISTS support_requests (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               name TEXT NOT NULL, email TEXT NOT NULL, login_id TEXT,
               topic TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL)"""
    )
    conn.execute(
        "INSERT INTO support_requests (name, email, login_id, topic, message, created_at) VALUES (?,?,?,?,?,?)",
        (name, email, login_id, topic, message, datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")),
    )
    conn.commit()
    return True, "Thanks, your request has been sent. Our team will reply by email."
