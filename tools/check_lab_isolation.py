#!/usr/bin/env python3
"""Prove the single-image lab stays isolated from the P1 research protocol.

Three properties are checked:

1. no registry feature is enabled (the lab never flips ``enabled``);
2. no P0/P1 package imports the lab, so the research pipeline cannot depend on
   an experimental path;
3. the lab's documented safety artefacts exist.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.features.registry import FeatureRegistryError, load_registry  # noqa: E402

CORE_PACKAGES = ("domain", "features", "screening", "storage", "ui", "pilot")
REQUIRED_LAB_DOCS = (
    "docs/LAB_MVP_FA.md",
    "docs/LAB_DATASETS_FA.md",
    "docs/LAB_DATASETS_AUDIT_FA.md",
    "docs/LAB_DATASET_IMPORT_FA.md",
    "docs/LAB_DATA_ACQUISITION_FA.md",
    "docs/LAB_GEOMETRY_AGREEMENT_FA.md",
    "docs/LAB_COCO_IMPORT_FA.md",
    "docs/LAB_GEOMETRY_UNCERTAINTY_FA.md",
    "docs/LAB_EXPERT_PROTOCOL_FA.md",
    "docs/LAB_TRAINING_READINESS_FA.md",
    "docs/LAB_CLOTHING_OCCLUSION_FA.md",
    "docs/DEMO_ANIMATION_FA.md",
    "docs/MULTIVIEW_AUDIT_FA.md",
    "docs/MULTIVIEW_ARCHITECTURE_FA.md",
    "docs/INTEGRATION_AUDIT_FA.md",
    "docs/MULTIVIEW_V2_ARCHITECTURE_FA.md",
    "docs/IMAGE_QUALITY_GUIDE_FA.md",
    "docs/SCIENTIFIC_INTEGRITY_FA.md",
    "docs/UPGRADE_CHANGELOG_FA.md",
)
LAB_PACKAGE = ROOT / "src" / "posture_ai" / "lab"


def check_registry() -> list[str]:
    try:
        registry = load_registry(ROOT / "configs" / "feature_registry.yaml")
    except FeatureRegistryError as exc:
        return [f"feature registry invalid: {exc}"]
    enabled = [item["feature_id"] for item in registry["features"] if item.get("enabled")]
    return [f"feature enabled during lab work: {feature_id}" for feature_id in enabled]


def check_core_imports() -> list[str]:
    problems: list[str] = []
    for package in CORE_PACKAGES:
        for path in (ROOT / "src" / "posture_ai" / package).rglob("*.py"):
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except SyntaxError as exc:
                problems.append(f"syntax error in {path.relative_to(ROOT)}: {exc}")
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.startswith("posture_ai.lab"):
                            problems.append(f"{path.relative_to(ROOT)} imports {alias.name}")
                elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("posture_ai.lab"):
                    problems.append(f"{path.relative_to(ROOT)} imports {node.module}")
    return problems


def check_artifacts() -> list[str]:
    problems = [f"missing lab documentation: {name}" for name in REQUIRED_LAB_DOCS if not (ROOT / name).is_file()]
    if not LAB_PACKAGE.is_dir():
        problems.append("missing lab package: src/posture_ai/lab")
    for module in (
        "image_service", "pose_engine", "geometry_engine", "silhouette_engine", "qwen_service",
        "synthetic", "assessment_engine", "report_generator", "web_ui",
    ):
        if not (LAB_PACKAGE / f"{module}.py").is_file():
            problems.append(f"missing lab module: {module}.py")
    for tool in (
        "tools/benchmark_segmentation.py",
        "tools/compare_segmentation_protocol.py",
        "tools/verify_qwen.py",
        "tools/audit_datasets.py",
        "tools/import_dataset.py",
        "tools/check_dataset_files.py",
        "tools/init_expert_dataset.py",
        "tools/compare_landmark_geometry.py",
        "tools/import_coco.py",
        "tools/geometry_uncertainty.py",
        "tools/check_expert_protocol.py",
        "tools/prepare_training_export.py",
        "tools/make_demo_animation.py",
        "tools/run_multiview.py",
    ):
        if not (ROOT / tool).is_file():
            problems.append(f"missing lab tool: {tool}")
    for test in (
        "tests/test_lab_views.py",
        "tests/test_dataset_audit.py",
        "tests/test_import_dataset.py",
        "tests/test_data_plan.py",
        "tests/test_compare_landmark_geometry.py",
        "tests/test_import_coco.py",
        "tests/test_geometry_uncertainty.py",
        "tests/test_expert_protocol.py",
        "tests/test_prepare_training_export.py",
        "tests/test_clothing_occlusion.py",
        "tests/test_demo_animation.py",
        "tests/test_multiview_model.py",
        "tests/test_multiview_engine.py",
        "tests/test_multiview_aggregator.py",
        "tests/test_run_multiview.py",
    ):
        if not (ROOT / test).is_file():
            problems.append(f"missing lab test: {test}")
    for artefact in ("multiview/__init__.py", "multiview/views.py", "multiview/catalog.py"):
        if not (LAB_PACKAGE / artefact).is_file():
            problems.append(f"missing lab multiview artefact: {artefact}")
    for artefact in ("database/schema.sql", "database/repository.py", "database/migrations.py"):
        if not (LAB_PACKAGE / artefact).is_file():
            problems.append(f"missing lab database artefact: {artefact}")
    return problems


def check_no_dataset_payload() -> list[str]:
    """Raw dataset files and generated lab artefacts must never be committed."""
    dataset_root = ROOT / "datasets"
    if not dataset_root.is_dir():
        return ["missing datasets/ directory"]
    forbidden = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".mp4", ".zip", ".tar", ".gz"}
    problems: list[str] = []
    for path in dataset_root.rglob("*"):
        if path.is_file() and path.suffix.lower() in forbidden:
            problems.append(f"raw dataset payload committed: {path.relative_to(ROOT)}")
    if not (dataset_root / "manifest.json").is_file():
        problems.append("missing datasets/manifest.json")
    for required in ("acquisition_plan.json", "expert/schema.json"):
        if not (dataset_root / required).is_file():
            problems.append(f"missing datasets/{required}")
    return problems


def check_audit_consistency() -> list[str]:
    """The committed audit report must describe exactly the audited candidates."""
    import json

    candidates_path = ROOT / "datasets" / "candidates.json"
    report_path = ROOT / "datasets" / "audit_report.json"
    if not candidates_path.is_file() or not report_path.is_file():
        return ["missing datasets/candidates.json or datasets/audit_report.json"]
    try:
        candidates = json.loads(candidates_path.read_text(encoding="utf-8"))
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"dataset audit JSON invalid: {exc}"]
    problems: list[str] = []
    candidate_ids = [item.get("id") for item in candidates.get("candidates", [])]
    report_ids = [item.get("id") for item in report.get("candidates", [])]
    if candidate_ids != report_ids:
        problems.append("dataset audit report is stale: ids differ from candidates.json")
    if not report.get("generated_at"):
        problems.append("dataset audit report has no generated_at")
    for item in report.get("candidates", []):
        if not (item.get("audit") or {}).get("decision"):
            problems.append(f"dataset audit missing decision for {item.get('id')}")
    return problems


def main() -> int:
    problems = (
        check_registry()
        + check_core_imports()
        + check_artifacts()
        + check_no_dataset_payload()
        + check_audit_consistency()
    )
    if problems:
        print("Lab isolation check failed:", *problems, sep="\n- ")
        return 1
    print(
        "Lab isolation check passed: no feature enabled, no core module imports the lab, "
        "artefacts present, no raw dataset payload committed, dataset audit consistent."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
