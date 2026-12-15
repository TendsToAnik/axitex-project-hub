"""Re-exports the top-level axitex_ai.py module for internal py_app compatibility."""

from __future__ import annotations

from axitex_ai import (
    AxitexAIClient,
    ask_axitex_ai,
    get_ai_status,
)

__all__ = [
    "AxitexAIClient",
    "ask_axitex_ai",
    "get_ai_status",
]
