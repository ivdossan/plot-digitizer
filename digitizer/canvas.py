"""Python wrapper for the interactive digitizing canvas.

The canvas is a Streamlit *custom component*: ``frontend/index.html`` (with
``frontend/style.css``) runs in the browser, draws the image and markers,
and sends the user's clicks back to Python.  See ``frontend/index.html`` for
the browser side of the protocol.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit.components.v1 as components

_FRONTEND_DIR = Path(__file__).resolve().parent / "frontend"
_component = components.declare_component("plot_digitizer_canvas", path=str(_FRONTEND_DIR))


def digitizer_canvas(*, key: str, **args: Any) -> Any:
    """Render the canvas and return its latest value.

    The value is ``{"actions": [...], "sent": <ms timestamp>}`` - a batch of
    user actions that have not yet been acknowledged - or ``None``.  Each
    action carries a unique ``id``; Python acknowledges processed ids through
    the ``acked`` argument on the next render.
    """
    return _component(key=key, default=None, **args)
