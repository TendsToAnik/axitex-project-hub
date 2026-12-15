#!/usr/bin/env python3
"""Compiles the Python-rendered Axitex Project Hub document for Cloud Run deployment."""

from __future__ import annotations

import json
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from py_app.views import render_app_document


def main() -> None:
    out_path = os.path.join(ROOT_DIR, "py_app", "_compiled_view.json")
    html = render_app_document()
    payload = {
        "compiledBy": f"Python {sys.version.split()[0]}",
        "html": html,
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    print(f"[Axitex Build] Compiled Python view bundle ({len(html)} bytes) -> {out_path}")


if __name__ == "__main__":
    main()
