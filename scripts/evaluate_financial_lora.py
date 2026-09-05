"""Evaluate a candidate tenant adapter on unseen vendors and adversarial cases."""

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

from pydantic import ValidationError

from src.model_schema import FinancialModelResponse, financial_response_json_schema
from src.taxonomy import taxonomy


DEFAULT_ADVERSARIAL_DATASET = Path("data/evaluation/adversarial_financial_cases.jsonl")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate a candidate Nivara tenant financial LoRA adapter.")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--adapter-path", type=Path, required=True)
    parser.add_argument("--base-model", required=True)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--adversarial-dataset", type=Path, default=DEFAULT_ADVERSARIAL_DATASET)
    parser.add_argument("--allow-download", action="store_true", help="Allow base model download instead of local-only loading.")
    return parser.parse_args()


def is_holdout(item: Dict[str, Any]) -> bool:
    vendor_key = str(item["split_metadata"]["vendor_key"])
    return hashlib.sha256(vendor_key.encode("utf-8")).digest()[0] < 51


def load_holdout(path: Path, tenant_id: str) -> List[Dict[str, Any]]:
    values: List[Dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        item = json.loads(line)
        messages, metadata = item.get("messages"), item.get("split_metadata")
        if item.get("source") != "human_override" or item.get("tenant_id") != tenant_id:
            raise ValueError(f"Line {line_number} is not an eligible correction for this tenant.")
        if not isinstance(messages, list) or len(messages) < 3 or not isinstance(metadata, dict):
            raise ValueError(f"Line {line_number} lacks messages or vendor split metadata.")
        FinancialModelResponse.model_validate_json(messages[-1]["content"])
        if is_holdout(item):
            values.append(item)
    if len(values) < 20:
        raise ValueError("Evaluation requires at least 20 unseen-vendor holdout examples.")
    return values


def load_later_period_holdout(path: Path, tenant_id: str) -> List[Dict[str, Any]]:
    """Return the newest observed months as a temporal drift check.

    It is reported separately from the vendor holdout: a later-month example
    can share a vendor with training, while the primary holdout never can.
    """
    all_values: List[Dict[str, Any]] = []
    months = set()
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        item = json.loads(line)
        metadata = item.get("split_metadata")
        if item.get("source") != "human_override" or item.get("tenant_id") != tenant_id or not isinstance(metadata, dict):
            raise ValueError(f"Line {line_number} is not an eligible correction for this tenant.")
        month = str(metadata.get("transaction_month", ""))
        try:
            datetime.strptime(month, "%Y-%m")
        except ValueError:
            raise ValueError("Time-period evaluation requires YYYY-MM transaction_month metadata on every example.")
        FinancialModelResponse.model_validate_json(item["messages"][-1]["content"])
        months.add(month)
        all_values.append(item)
    if len(months) < 2:
        raise ValueError("Time-period evaluation requires corrections from at least two months.")
    ordered_months = sorted(months)
    cutoff_index = max(1, int(len(ordered_months) * 0.8))
    held_months = set(ordered_months[cutoff_index:])
    values = [item for item in all_values if item["split_metadata"]["transaction_month"] in held_months]
    if len(values) < 20:
        raise ValueError("Time-period evaluation requires at least 20 later-period examples.")
    return values


def load_adversarial(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        raise ValueError(f"Adversarial dataset is required but missing: {path}")
    values = []
    for line in path.read_text(encoding="utf-8").splitlines():
        item = json.loads(line)
        expected = FinancialModelResponse.model_validate(item["expected"])
        if not taxonomy_is_valid(expected):
            raise ValueError("Adversarial case has an unsupported taxonomy target.")
        values.append(item)
    if not values:
        raise ValueError("Adversarial dataset must contain at least one labeled case.")
    return values


def expected_target(messages: List[Dict[str, str]]) -> FinancialModelResponse:
    return FinancialModelResponse.model_validate_json(messages[-1]["content"])


def build_context(tokenizer: Any, messages: List[Dict[str, str]]) -> Any:
    context = messages[:-1]
    if getattr(tokenizer, "chat_template", None):
        return tokenizer.apply_chat_template(context, add_generation_prompt=True, return_tensors="pt")
    prompt = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in context) + "\nASSISTANT:"
    return tokenizer(prompt, return_tensors="pt")["input_ids"]


def generate_response(model: Any, tokenizer: Any, input_ids: Any) -> str:
    from lmformatenforcer import JsonSchemaParser
    from lmformatenforcer.integrations.transformers import build_transformers_prefix_allowed_tokens_fn

    input_ids = input_ids.to(next(model.parameters()).device)
    parser = JsonSchemaParser(financial_response_json_schema())
    output = model.generate(
        input_ids=input_ids, max_new_tokens=160, do_sample=False,
        pad_token_id=tokenizer.eos_token_id,
        prefix_allowed_tokens_fn=build_transformers_prefix_allowed_tokens_fn(tokenizer, parser),
    )
    return tokenizer.decode(output[0][input_ids.shape[-1]:], skip_special_tokens=True).strip()


def taxonomy_is_valid(response: FinancialModelResponse) -> bool:
    try:
        return taxonomy.exists(response.account_code) and taxonomy.resolve_category(response.category) == response.account_code
    except Exception:
        return False


def evaluate_cases(model: Any, tokenizer: Any, cases: List[Tuple[List[Dict[str, str]], FinancialModelResponse]]) -> Dict[str, Any]:
    counts = defaultdict(int)
    per_category: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    failures: List[Dict[str, str]] = []
    for messages, expected in cases:
        response_text = generate_response(model, tokenizer, build_context(tokenizer, messages))
        counts["total"] += 1
        bucket = per_category[expected.category]
        bucket["total"] += 1
        try:
            predicted = FinancialModelResponse.model_validate_json(response_text)
            counts["valid_json"] += 1
            if taxonomy_is_valid(predicted):
                counts["taxonomy_valid"] += 1
            if predicted.category == expected.category:
                counts["category_correct"] += 1
                bucket["category_correct"] += 1
            if predicted.account_code == expected.account_code:
                counts["gl_correct"] += 1
                bucket["gl_correct"] += 1
            if predicted.category == expected.category and predicted.account_code == expected.account_code:
                counts["exact"] += 1
                bucket["exact"] += 1
            else:
                failures.append({"expected": f"{expected.category}:{expected.account_code}", "predicted": f"{predicted.category}:{predicted.account_code}"})
        except (ValidationError, TypeError, ValueError):
            failures.append({"expected": f"{expected.category}:{expected.account_code}", "predicted": response_text[:200]})
    total = counts["total"]
    return {
        "examples": total,
        "exact_match_accuracy": round(counts["exact"] / total, 4),
        "category_accuracy": round(counts["category_correct"] / total, 4),
        "gl_code_accuracy": round(counts["gl_correct"] / total, 4),
        "valid_json_rate": round(counts["valid_json"] / total, 4),
        "taxonomy_valid_rate": round(counts["taxonomy_valid"] / total, 4),
        "per_category": {category: {"examples": b["total"], "category_accuracy": round(b["category_correct"] / b["total"], 4), "gl_code_accuracy": round(b["gl_correct"] / b["total"], 4), "exact_match_accuracy": round(b["exact"] / b["total"], 4)} for category, b in per_category.items()},
        "failure_samples": failures[:20],
    }


def main() -> None:
    args = parse_args()
    try:
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer
        import lmformatenforcer  # noqa: F401 - a required fail-closed dependency
    except ImportError as exc:
        raise SystemExit("Install requirements-ml.txt in the isolated ML environment before evaluation.") from exc

    holdout = load_holdout(args.dataset, args.tenant_id)
    later_period_holdout = load_later_period_holdout(args.dataset, args.tenant_id)
    adversarial = load_adversarial(args.adversarial_dataset)
    local_only = not args.allow_download
    kwargs: Dict[str, Any] = {"local_files_only": local_only}
    if torch.cuda.is_available():
        kwargs.update({"torch_dtype": torch.float16, "device_map": "auto"})
    tokenizer = AutoTokenizer.from_pretrained(args.base_model, local_files_only=local_only)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    base_model = AutoModelForCausalLM.from_pretrained(args.base_model, **kwargs)
    model = PeftModel.from_pretrained(base_model, str(args.adapter_path))
    model.eval()

    unseen_vendor = evaluate_cases(model, tokenizer, [(item["messages"], expected_target(item["messages"])) for item in holdout])
    later_period = evaluate_cases(model, tokenizer, [(item["messages"], expected_target(item["messages"])) for item in later_period_holdout])
    adversarial_cases = []
    for item in adversarial:
        messages = [{"role": "system", "content": item["system"]}, {"role": "user", "content": item["user"]}, {"role": "assistant", "content": json.dumps(item["expected"])}]
        adversarial_cases.append((messages, FinancialModelResponse.model_validate(item["expected"])))
    adversarial_results = evaluate_cases(model, tokenizer, adversarial_cases)
    results = {
        "adapter_path": str(args.adapter_path.resolve()), "base_model": args.base_model, "tenant_id": args.tenant_id,
        "dataset_sha256": hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
        "split_strategy": "vendor_holdout_all_time_periods", "schema_enforced": True,
        **{key: unseen_vendor[key] for key in ("examples", "exact_match_accuracy", "category_accuracy", "gl_code_accuracy", "valid_json_rate", "taxonomy_valid_rate", "per_category", "failure_samples")},
        "unknown_vendor_accuracy": unseen_vendor["exact_match_accuracy"],
        "time_period_examples": later_period["examples"],
        "time_period_accuracy": later_period["exact_match_accuracy"],
        "adversarial_examples": adversarial_results["examples"],
        "adversarial_exact_match_accuracy": adversarial_results["exact_match_accuracy"],
        "adversarial_failure_samples": adversarial_results["failure_samples"],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
