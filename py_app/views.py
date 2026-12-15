"""Pure Python dynamic HTML page composer (replaces index.html completely)."""

from __future__ import annotations

from py_app.client_app import CLIENT_APP_JS
from py_app.enterprise_ui import ENTERPRISE_UI_JS
from py_app.fluid_intro import FLUID_INTRO_JS
from py_app.styles import AXITEX_CSS


def render_app_document() -> str:
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Axitex Project Hub — Python Project Management &amp; Estimate Ai Workspace</title>
    <meta
      name="description"
      content="Pure Python project management platform by Axitex Software featuring a fluid logo opening screen, role-based access control, drag-and-drop Kanban boards, interactive Gantt scheduling, timesheets, global team collaboration, and Estimate Ai."
    />
    <meta property="og:title" content="Axitex Project Hub — Python Project Management &amp; Estimate Ai Workspace" />
    <meta
      property="og:description"
      content="Plan projects, track work efficiently with drag-and-drop boards, Gantt timelines, timesheets, global teams, and Estimate Ai — built in Python."
    />
    <meta property="og:type" content="website" />
    <meta name="twitter:card" content="summary_large_image" />
    <link rel="icon" href="/favicon.ico" />
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link
      href="https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,400..700;1,9..40,400..700&family=JetBrains+Mono:wght@400;500;600&family=Plus+Jakarta+Sans:wght@500;600;700;800&display=swap"
      rel="stylesheet"
    />
    <style>{AXITEX_CSS}</style>
  </head>
  <body>
    <div id="axitex-root"></div>
    <script>{FLUID_INTRO_JS}</script>
    <script>{ENTERPRISE_UI_JS}</script>
    <script>{CLIENT_APP_JS}</script>
  </body>
</html>
"""
