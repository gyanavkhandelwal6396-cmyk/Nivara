"""Train a tenant-scoped candidate LoRA adapter from reviewed corrections.

This is an offline ML-only operation. It does not promote an adapter or make
it available to the API. Cross-tenant inputs are intentionally unsupported.
"""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

from src.model_schema import FinancialModelResponse


MIN_REVIEWED_CORRECTIONS = 500
MIN_PER_OBSERVED_CATEGORY = 20


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train a candidate tenant-scoped Nivara financial LoRA adapter.")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--base-model", required=True)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--learning-rate", type=float, default=2e-4)
    parser.add_argument("--max-length", type=int, default=1024)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def target_from_messages(messages: List[Dict[str, str]]) -> FinancialModelResponse:
    return FinancialModelResponse.model_validate_json(messages[-1]["content"])


def load_examples(path: Path, tenant_id: str) -> List[Dict[str, Any]]:
    examples: List[Dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        item = json.loads(line)
        messages = item.get("messages")
        metadata = item.get("split_metadata")
        if not isinstance(messages, list) or len(messages) < 3 or not isinstance(metadata, dict):
            raise ValueError(f"Invalid training example at line {line_number}: reviewed messages and split metadata are required.")
        if item.get("source") != "human_override":
            raise ValueError(f"Line {line_number} is not a human override and cannot be used for training.")
        if item.get("tenant_id") != tenant_id:
            raise ValueError(f"Line {line_number} belongs to a different tenant.")
        target_from_messages(messages)
        vendor_key = str(metadata.get("vendor_key", ""))
        if len(vendor_key) < 8:
            raise ValueError(f"Line {line_number} lacks a privacy-safe vendor split key.")
        examples.append({"messages": messages, "split_metadata": metadata})
    if len(examples) < MIN_REVIEWED_CORRECTIONS:
        raise ValueError(f"At least {MIN_REVIEWED_CORRECTIONS} human-reviewed corrections are required before fine-tuning.")
    counts = Counter(target_from_messages(example["messages"]).category for example in examples)
    underrepresented = [f"{category} ({count})" for category, count in counts.items() if count < MIN_PER_OBSERVED_CATEGORY]
    if underrepresented:
        raise ValueError("Observed categories need at least " + str(MIN_PER_OBSERVED_CATEGORY) + " reviewed corrections: " + ", ".join(underrepresented))
    if max(counts.values()) / len(examples) > 0.55:
        raise ValueError("Dataset is too imbalanced: no category may exceed 55% of reviewed corrections.")
    return examples


def vendor_holdout_split(examples: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Hold out whole vendors, including every time period for those vendors."""
    evaluation, training = [], []
    for example in examples:
        vendor_key = example["split_metadata"]["vendor_key"]
        hold_out = hashlib.sha256(vendor_key.encode("utf-8")).digest()[0] < 51
        (evaluation if hold_out else training).append(example)
    if len(evaluation) < 20 or not training:
        raise ValueError("Vendor holdout must produce training data and at least 20 unseen-vendor evaluation examples.")
    return training, evaluation


def format_messages(tokenizer: Any, messages: List[Dict[str, str]]) -> str:
    if getattr(tokenizer, "chat_template", None):
        return tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=False)
    return "\n".join(f"{message['role'].upper()}: {message['content']}" for message in messages)


def main() -> None:
    args = parse_args()
    try:
        import torch
        from peft import LoraConfig, TaskType, get_peft_model
        from torch.utils.data import Dataset
        from transformers import AutoModelForCausalLM, AutoTokenizer, DataCollatorForLanguageModeling, Trainer, TrainingArguments
    except ImportError as exc:
        raise SystemExit("Install requirements-ml.txt in an isolated ML environment before training.") from exc

    raw_bytes = args.dataset.read_bytes()
    examples = load_examples(args.dataset, args.tenant_id)
    train, evaluation = vendor_holdout_split(examples)
    tokenizer = AutoTokenizer.from_pretrained(args.base_model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(args.base_model, torch_dtype="auto")
    model.config.use_cache = False
    model = get_peft_model(model, LoraConfig(
        task_type=TaskType.CAUSAL_LM, inference_mode=False, r=16, lora_alpha=32,
        lora_dropout=0.05, target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
    ))

    class ConversationDataset(Dataset):
        def __init__(self, values: List[Dict[str, Any]]):
            self.values = values

        def __len__(self) -> int:
            return len(self.values)

        def __getitem__(self, index: int) -> Dict[str, Any]:
            return tokenizer(format_messages(tokenizer, self.values[index]["messages"]), truncation=True, max_length=args.max_length)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    trainer = Trainer(
        model=model,
        args=TrainingArguments(
            output_dir=str(args.output_dir), num_train_epochs=args.epochs,
            per_device_train_batch_size=args.batch_size, per_device_eval_batch_size=args.batch_size,
            learning_rate=args.learning_rate, eval_strategy="epoch", save_strategy="epoch",
            logging_strategy="steps", logging_steps=10, load_best_model_at_end=True,
            report_to="none", seed=args.seed,
        ),
        train_dataset=ConversationDataset(train), eval_dataset=ConversationDataset(evaluation),
        data_collator=DataCollatorForLanguageModeling(tokenizer=tokenizer, mlm=False),
    )
    trainer.train()
    trainer.save_model(str(args.output_dir))
    tokenizer.save_pretrained(str(args.output_dir))
    (args.output_dir / "training_manifest.json").write_text(json.dumps({
        "status": "candidate", "tenant_id": args.tenant_id, "base_model": args.base_model,
        "dataset_sha256": hashlib.sha256(raw_bytes).hexdigest(), "train_examples": len(train),
        "evaluation_examples": len(evaluation), "split_strategy": "vendor_holdout_all_time_periods",
        "target_schema": FinancialModelResponse.model_json_schema(), "human_override_only": True,
        "next_step": "Run scripts/evaluate_financial_lora.py before any promotion.",
    }, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
