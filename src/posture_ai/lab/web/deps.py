"""Injectable seams for the web layer.

These are the only three collaborators a test — or an operator with a different
pose runtime — needs to replace. Routing them through one module gives that
replacement a single, honest target: replacing ``deps.create_pose_engine`` changes
every route that builds an engine, and nothing else.
"""
from __future__ import annotations

from posture_ai.lab.capture_set import load_capture_policy
from posture_ai.lab.pose_engine import create_pose_engine
from posture_ai.lab.qwen_local import create_vision_client

__all__ = ["create_pose_engine", "create_vision_client", "load_capture_policy"]
