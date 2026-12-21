"""The local web layer, split by responsibility.

``server`` owns routing and the guard rails; the ``*_routes`` modules own the
payload functions; ``state`` owns the process-wide stores; ``assets`` owns the
page. ``posture_ai.lab.web_ui`` remains as a compatibility facade so that existing
imports and the documented entry point keep working.
"""
from __future__ import annotations

__all__ = ["assets", "deps", "errors", "server", "state"]
