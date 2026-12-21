#!/usr/bin/env python3
"""Command line for the isolated training pipeline.

    python -m posture_ai.lab.training.cli audit --manifest data/train/manifest.json
    python -m posture_ai.lab.training.cli run   --manifest … --out runs/2026-12-01

Exit codes: 0 the run finished (whatever the verdict), 2 bad arguments, 4 the
dataset was refused. A refusal is a result, not a crash: the report explains it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .dataset import DatasetError, audit, load_manifest
from .evaluation import GateSpec
from .models import available_backends
from .pipeline import TrainingConfig, render_report_fa, run_training


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Posture AI lab — training pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    audit_parser = sub.add_parser("audit", help="audit a dataset manifest, train nothing")
    audit_parser.add_argument("--manifest", required=True)

    run_parser = sub.add_parser("run", help="audit, train, evaluate, gate, write a card")
    run_parser.add_argument("--manifest", required=True)
    run_parser.add_argument("--out", required=True, help="run directory (report, metrics, artifact)")
    run_parser.add_argument("--registry", default="models", help="model registry root (default: models)")
    run_parser.add_argument("--backend", default="logit", choices=available_backends())
    run_parser.add_argument("--seed", type=int, default=0)
    run_parser.add_argument("--signoff", default="", help="name of the human reviewer; required to promote")
    run_parser.add_argument("--min-subjects", type=int, default=GateSpec().min_subjects)
    run_parser.add_argument("--min-test-samples", type=int, default=GateSpec().min_test_samples)
    run_parser.add_argument("--min-macro-f1", type=float, default=GateSpec().min_macro_f1)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    manifest = Path(args.manifest).expanduser()

    if args.command == "audit":
        try:
            dataset = audit(load_manifest(manifest))
        except DatasetError as exc:
            print(f"{exc.code}: {exc.message_fa}", file=sys.stderr)
            return 2
        print(
            json.dumps(
                {
                    "dataset_id": dataset.dataset_id,
                    "version": dataset.version,
                    "license": dataset.license,
                    "approved": dataset.approved,
                    "subjects": len(dataset.subjects),
                    "samples": len(dataset.samples),
                    "trainable": dataset.trainable,
                    "errors": [{"code": item.code, "message_fa": item.message_fa} for item in dataset.errors],
                    "warnings": [{"code": item.code, "message_fa": item.message_fa} for item in dataset.warnings],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    spec = GateSpec(
        min_subjects=args.min_subjects,
        min_test_samples=args.min_test_samples,
        min_macro_f1=args.min_macro_f1,
    )
    config = TrainingConfig(seed=args.seed, backend=args.backend, spec=spec, signoff=args.signoff)
    result = run_training(
        manifest,
        out_dir=Path(args.out).expanduser(),
        registry_dir=Path(args.registry).expanduser(),
        config=config,
    )
    print(render_report_fa(result))
    print(f"[status] {result['status']}")
    return 4 if result["status"] == "refused" else 0


if __name__ == "__main__":
    raise SystemExit(main())
