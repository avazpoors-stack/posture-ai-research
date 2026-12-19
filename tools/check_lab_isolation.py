#!/usr/bin/env python3
"""Prove the posture lab is the only shipped path and stays self-contained.

The repository was trimmed to a single Python product line: the posture lab in
``src/posture_ai/lab``. This gate keeps that shape honest:

1. the lab imports nothing from ``posture_ai`` outside ``posture_ai.lab``, so no
   second pipeline can quietly re-enter the analysis path;
2. ``src/posture_ai`` holds no package other than ``lab``;
3. no measurement feature is enabled in the research registry;
4. the lab's documented safety artefacts, modules, tools and tests exist.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = ROOT / "src" / "posture_ai"
LAB_PACKAGE = PACKAGE_ROOT / "lab"
ALLOWED_PACKAGES = {"lab"}

REQUIRED_LAB_DOCS = (
    "docs/LAB_MVP_FA.md",
    "docs/LAB_CLOTHING_OCCLUSION_FA.md",
    "docs/LAB_QWEN_LOCAL_FA.md",
    "docs/MULTIVIEW_ARCHITECTURE_FA.md",
    "docs/MULTIVIEW_AUDIT_FA.md",
    "docs/MULTIVIEW_V2_ARCHITECTURE_FA.md",
    "docs/IMAGE_QUALITY_GUIDE_FA.md",
    "docs/SCIENTIFIC_INTEGRITY_FA.md",
    "docs/DEMO_ANIMATION_FA.md",
    "docs/UPGRADE_CHANGELOG_FA.md",
    "docs/DOSSIER_AND_PROGRAM_FA.md",
)

REQUIRED_LAB_MODULES = (
    "image_service",
    "pose_engine",
    "geometry_engine",
    "silhouette_engine",
    "qwen_service",
    "synthetic",
    "assessment_engine",
    "report_generator",
    "web_ui",
    "api",
    "capture_set",
    "view_assignment",
    "dossier",
)

REQUIRED_LAB_TOOLS = (
    "tools/run_lab_mvp.py",
    "tools/run_multiview.py",
    "tools/compare_landmark_geometry.py",
    "tools/compare_segmentation_protocol.py",
    "tools/verify_qwen.py",
    "tools/prepare_qwen_local.py",
    "tools/generate_synthetic_data.py",
    "tools/make_demo_animation.py",
    "tools/run_pipeline.py",
)

REQUIRED_LAB_TESTS = (
    "tests/test_lab_views.py",
    "tests/test_lab_geometry.py",
    "tests/test_lab_web.py",
    "tests/test_lab_security.py",
    "tests/test_multiview_engine.py",
    "tests/test_multiview_fusion.py",
    "tests/test_multiview_aggregator.py",
    "tests/test_multiview_v2_end_to_end.py",
    "tests/test_run_multiview.py",
    "tests/test_posture_api.py",
    "tests/test_capture_set_n_photos.py",
    "tests/test_view_assignment.py",
    "tests/test_dossier_contract.py",
    "tests/test_program_from_dossier.py",
    "tests/test_dossier_storage.py",
    "tests/test_one_path_pipeline.py",
    "tests/test_program_corrective.py",
    "tests/test_program_dedicated.py",
    "tests/test_program_generator.py",
    "tests/test_program_posture.py",
    "tests/test_program_safety.py",
    "tests/test_program_bridge.py",
)


def check_single_package() -> list[str]:
    """Only ``lab`` may live under ``src/posture_ai`` besides ``__init__.py``."""
    problems: list[str] = []
    for entry in sorted(PACKAGE_ROOT.iterdir()):
        if entry.name == "__init__.py" or entry.name == "__pycache__":
            continue
        if entry.is_dir() and entry.name in ALLOWED_PACKAGES:
            continue
        problems.append(f"unexpected package beside the lab: src/posture_ai/{entry.name}")
    return problems


def check_lab_imports() -> list[str]:
    """Every ``posture_ai`` import inside the lab must stay inside the lab."""
    problems: list[str] = []
    for path in sorted(LAB_PACKAGE.rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            problems.append(f"syntax error in {path.relative_to(ROOT)}: {exc}")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "posture_ai" or alias.name.startswith("posture_ai."):
                        if not (alias.name == "posture_ai.lab" or alias.name.startswith("posture_ai.lab.")):
                            problems.append(f"{path.relative_to(ROOT)} imports {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if node.level:
                    continue  # relative imports resolve inside the lab
                if module == "posture_ai" or module.startswith("posture_ai."):
                    if not (module == "posture_ai.lab" or module.startswith("posture_ai.lab.")):
                        problems.append(f"{path.relative_to(ROOT)} imports {module}")
    return problems


def check_registry() -> list[str]:
    """The research registry must keep every measurement feature disabled."""
    registry_path = ROOT / "configs" / "feature_registry.yaml"
    try:
        registry = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - the gate reports, it never crashes
        return [f"feature registry unreadable: {exc}"]
    features = (registry or {}).get("features") or []
    return [
        f"feature enabled during lab work: {item.get('feature_id')}"
        for item in features
        if item.get("enabled")
    ]


def check_artifacts() -> list[str]:
    problems = [f"missing lab documentation: {name}" for name in REQUIRED_LAB_DOCS if not (ROOT / name).is_file()]
    if not LAB_PACKAGE.is_dir():
        problems.append("missing lab package: src/posture_ai/lab")
    for module in REQUIRED_LAB_MODULES:
        if not (LAB_PACKAGE / f"{module}.py").is_file():
            problems.append(f"missing lab module: {module}.py")
    for tool in REQUIRED_LAB_TOOLS:
        if not (ROOT / tool).is_file():
            problems.append(f"missing lab tool: {tool}")
    for test in REQUIRED_LAB_TESTS:
        if not (ROOT / test).is_file():
            problems.append(f"missing lab test: {test}")
    return problems


def main() -> int:
    problems: list[str] = []
    problems.extend(check_single_package())
    problems.extend(check_lab_imports())
    problems.extend(check_registry())
    problems.extend(check_artifacts())
    if problems:
        print("Lab isolation gate failed:")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("Lab isolation gate passed: one self-contained posture path, no feature enabled.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
