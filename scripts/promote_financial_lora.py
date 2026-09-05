"""Promote a tenant adapter only after governed evaluation and explicit approval."""

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Promote a validated Nivara tenant financial LoRA adapter.")
    parser.add_argument("--metrics", type=Path, required=True)
    parser.add_argument("--approval-reference", required=True, help="Change-control or model-risk approval identifier.")
    parser.add_argument("--approved-by", required=True)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--rollback-target", required=True, help="Previously approved adapter version or 'deterministic'.")
    parser.add_argument("--minimum-exact-match", type=float, default=0.95)
    parser.add_argument("--registry", type=Path)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    metrics = json.loads(args.metrics.read_text(encoding="utf-8"))
    if metrics.get("tenant_id") != args.tenant_id:
        raise SystemExit("Promotion blocked: metrics belong to a different tenant.")
    if metrics.get("split_strategy") != "vendor_holdout_all_time_periods":
        raise SystemExit("Promotion blocked: unseen-vendor, time-aware evaluation is required.")
    if metrics.get("schema_enforced") is not True:
        raise SystemExit("Promotion blocked: JSON-schema constrained evaluation is required.")
    if not re.fullmatch(r"[0-9a-f]{64}", str(metrics.get("dataset_sha256", ""))):
        raise SystemExit("Promotion blocked: evaluation report lacks a valid dataset SHA-256.")
    required = {
        "exact_match_accuracy": args.minimum_exact_match,
        "category_accuracy": args.minimum_exact_match,
        "gl_code_accuracy": args.minimum_exact_match,
        "valid_json_rate": 1.0,
        "taxonomy_valid_rate": 1.0,
        "unknown_vendor_accuracy": 0.90,
        "time_period_accuracy": 0.90,
        "adversarial_exact_match_accuracy": 0.90,
    }
    failures = [name for name, threshold in required.items() if float(metrics.get(name, 0.0)) < threshold]
    if int(metrics.get("examples", 0)) < 20:
        failures.append("examples (minimum 20 unseen-vendor holdout cases)")
    if int(metrics.get("adversarial_examples", 0)) < 5:
        failures.append("adversarial_examples (minimum 5 cases)")
    if int(metrics.get("time_period_examples", 0)) < 20:
        failures.append("time_period_examples (minimum 20 later-period cases)")
    if failures:
        raise SystemExit(f"Promotion blocked; failed gates: {', '.join(failures)}")

    adapter_path = Path(metrics["adapter_path"]).resolve()
    data_root = Path("data").resolve()
    try:
        adapter_path.relative_to(data_root)
    except ValueError as exc:
        raise SystemExit("Adapter must live under the repository data directory.") from exc
    if not adapter_path.exists():
        raise SystemExit("Adapter path does not exist.")

    registry_path = args.registry or data_root / "models" / "financial_classifier" / "tenants" / args.tenant_id / "current.json"
    registry = {
        "status": "approved",
        "model_version": f"lora-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        "tenant_id": args.tenant_id,
        "base_model": metrics["base_model"],
        "adapter_path": str(adapter_path),
        "dataset_sha256": metrics["dataset_sha256"],
        "evaluation_report": str(args.metrics.resolve()),
        "metrics": {key: metrics[key] for key in required} | {"examples": metrics["examples"], "adversarial_examples": metrics["adversarial_examples"], "time_period_examples": metrics["time_period_examples"]},
        "schema_enforced": True,
        "approval_reference": args.approval_reference,
        "approval_id": args.approval_reference,
        "approved_by": args.approved_by,
        "approved_at": datetime.now(timezone.utc).isoformat(),
        "rollback_target": args.rollback_target,
    }
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(json.dumps(registry, indent=2), encoding="utf-8")
    print(f"Promoted {registry['model_version']} to {registry_path}")


if __name__ == "__main__":
    main()
